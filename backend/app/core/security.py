"""API key authentication, rate limiting and security headers."""

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _matches(candidate: str, keys: set[str]) -> bool:
    # Constant-time comparison against every key, so timing does not reveal which (or whether) one matched.
    found = False
    for key in keys:
        found |= hmac.compare_digest(candidate.encode(), key.encode())
    return found


def require_api_key(request: Request, api_key: str | None = Depends(api_key_header)) -> str:
    settings = get_settings()
    keys = settings.api_key_set
    if not keys:
        if settings.environment == "production":
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Server has no API keys configured")
        request.state.principal = "anonymous-dev"
        return "anonymous-dev"
    if not api_key or not _matches(api_key, keys):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing API key")
    principal = "key-" + hashlib.sha256(api_key.encode()).hexdigest()[:10]  # never log the key itself
    request.state.principal = principal
    return principal


def _rate_limit_bucket(request: Request) -> str:
    """Bucket per valid API key and end client; per IP for everything else.

    Only a *valid* key gets its own bucket, so sending random keys cannot be used to escape the IP limit
    (or to brute-force keys). Requests from a trusted key holder such as the web app's server-side proxy
    are further split by the forwarded client address, so one busy user does not throttle the others.
    """
    ip = request.client.host if request.client else "unknown"
    key = request.headers.get("x-api-key")
    keys = get_settings().api_key_set
    if key and keys and _matches(key, keys):
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()[:64]
        return f"k:{hashlib.sha256(key.encode()).hexdigest()[:16]}:{forwarded or ip}"
    return "ip:" + ip


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window limit per client (API key fingerprint or IP). In-memory: one instance per API process;
    put a shared limiter (Redis or the reverse proxy) in front when running several API replicas."""

    def __init__(self, app, per_minute: int):
        super().__init__(app)
        self.per_minute = per_minute
        self.hits: dict[str, deque[float]] = {}
        self.lock = threading.Lock()

    async def dispatch(self, request: Request, call_next):
        if request.url.path in {"/health", "/api/v1/health"} or self.per_minute <= 0:
            return await call_next(request)
        client = _rate_limit_bucket(request)
        now = time.monotonic()
        with self.lock:
            window = self.hits.setdefault(client, deque())
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= self.per_minute:
                retry = int(60 - (now - window[0])) + 1
                return JSONResponse(
                    {"detail": "Rate limit exceeded"}, status_code=429, headers={"Retry-After": str(retry)}
                )
            window.append(now)
            if len(self.hits) > 10_000:  # bound memory
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] > 60]:
                    del self.hits[k]
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.request_id = secrets.token_hex(8)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Request-ID"] = request.state.request_id
        return response


class BodySizeLimitMiddleware:
    """Reject request bodies above a limit, counting streamed bytes as well as Content-Length.

    Runs before the multipart parser spools uploads to disk, so an oversized or endless (chunked) body is
    cut off early instead of filling the temp directory.
    """

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or self.max_bytes <= 0:
            return await self.app(scope, receive, send)
        for name, value in scope.get("headers", []):
            if name == b"content-length" and value.isdigit() and int(value) > self.max_bytes:
                return await _too_large(send)

        received = 0
        response_started = False
        rejected = False

        async def limited_receive():
            nonlocal received, rejected
            if rejected:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # Answer now and tell the app the client went away, so it stops reading the body.
                    rejected = True
                    if not response_started:
                        await _too_large(send)
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message):
            nonlocal response_started
            if rejected:
                return  # the 413 has already been sent
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        await self.app(scope, limited_receive, guarded_send)


async def _too_large(send) -> None:
    body = b'{"detail":"Request body is too large"}'
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})
