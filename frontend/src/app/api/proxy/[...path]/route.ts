import type { NextRequest } from "next/server";

/**
 * Server-side proxy to the DocIntel API.
 *
 * - The API key lives only on the server (BACKEND_API_KEY); the browser never sees it.
 * - Only known API areas can be reached, so the proxy cannot be used to call arbitrary backend paths.
 * - Request and response headers are allow-listed.
 * - State-changing requests must come from this app's own pages (CSRF protection): browsers always send
 *   an Origin header on cross-site POST/PATCH/DELETE, and it must match the host serving the app.
 */

const BACKEND_URL = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
const ALLOWED_ROOTS = new Set(["documents", "invoices", "search", "cross-verifications", "stats", "jobs"]);
const FORWARD_REQUEST_HEADERS = ["content-type", "accept"];
const FORWARD_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "content-security-policy",
  "x-request-id",
  "retry-after",
];
const SEGMENT = /^[A-Za-z0-9._-]+$/;

function isCrossSite(request: NextRequest): boolean {
  // Browsers set Sec-Fetch-Site themselves and pages cannot forge it. Trust it when present, so a
  // reverse proxy that rewrites the Host header (as hosting platforms do) does not break uploads.
  const fetchSite = request.headers.get("sec-fetch-site");
  if (fetchSite) return fetchSite !== "same-origin" && fetchSite !== "none";
  const origin = request.headers.get("origin");
  if (!origin) return false; // non-browser clients (curl, server-side) send no Origin
  try {
    return new URL(origin).host !== request.headers.get("host");
  } catch {
    return true;
  }
}

async function forward(request: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  if (!path.length || !ALLOWED_ROOTS.has(path[0]) || !path.every((s) => SEGMENT.test(s) && s !== ".." && s !== ".")) {
    return Response.json({ detail: "Not found" }, { status: 404 });
  }
  if (!["GET", "HEAD"].includes(request.method) && isCrossSite(request)) {
    return Response.json({ detail: "Cross-site request blocked" }, { status: 403 });
  }
  const apiKey = process.env.BACKEND_API_KEY;
  if (!apiKey && process.env.NODE_ENV === "production") {
    return Response.json({ detail: "Frontend is not configured with an API key" }, { status: 503 });
  }

  const target = `${BACKEND_URL}/api/v1/${path.join("/")}${request.nextUrl.search}`;
  const headers = new Headers();
  for (const name of FORWARD_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (apiKey) headers.set("X-API-Key", apiKey);
  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) headers.set("X-Forwarded-For", forwardedFor);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      // Stream uploads instead of buffering them in memory
      ...(hasBody ? { duplex: "half" } : {}),
      cache: "no-store",
      redirect: "manual",
    } as RequestInit);
  } catch {
    return Response.json({ detail: "The API server is unreachable" }, { status: 502 });
  }

  const out = new Headers({
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "no-referrer",
  });
  for (const name of FORWARD_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) out.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
