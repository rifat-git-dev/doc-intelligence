import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import documents, invoices, search
from app.config import get_settings
from app.core.logging import configure_logging
from app.core.security import BodySizeLimitMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware
from app.db.session import init_db
from app.workers import queue

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    settings = get_settings()
    if not settings.api_key_set:
        logger.warning("API_KEYS is empty: authentication is DISABLED (development only)")
    init_db()
    recovered = queue.recover_unfinished()
    if recovered:
        logger.info("Re-queued %s unfinished document(s)", recovered)
    yield
    queue.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.environment == "production"
    app = FastAPI(
        title="DocIntel API",
        version="1.0.0",
        description="Document intelligence: invoice extraction, validation and search.",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["X-API-Key", "Content-Type"],
        max_age=600,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_mb * 1024 * 1024)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        # Do not echo raw input back to the client
        errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            {"detail": "Internal server error", "request_id": getattr(request.state, "request_id", None)},
            status_code=500,
        )

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok"}

    prefix = "/api/v1"
    app.include_router(documents.router, prefix=prefix)
    app.include_router(documents.jobs_router, prefix=prefix)
    app.include_router(invoices.router, prefix=prefix)
    app.include_router(search.router, prefix=prefix)
    return app


app = create_app()
