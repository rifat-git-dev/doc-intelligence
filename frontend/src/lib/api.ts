"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** All browser calls go through the Next.js server proxy, which attaches the API key server-side. */
export const API_BASE = "/api/proxy";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail?: unknown,
  ) {
    super(message);
  }
}

function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : String(d)))
      .join("; ");
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  return fallback;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = text;
  }
  if (!res.ok) {
    const detail = body && typeof body === "object" && "detail" in body ? (body as { detail: unknown }).detail : body;
    throw new ApiError(res.status, messageFrom(detail, `Request failed (${res.status})`), detail);
  }
  return body as T;
}

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

/**
 * Fetch hook with optional polling. Polling pauses while the tab is hidden and stops when
 * `shouldPoll` returns false, so idle pages do not keep hitting the API.
 */
export function useApi<T>(
  path: string | null,
  options: { interval?: number; shouldPoll?: (data: T | undefined) => boolean } = {},
) {
  const [state, setState] = useState<{ path: string | null; data?: T; error: ApiError | null }>({
    path: null,
    error: null,
  });
  const shouldPollRef = useRef(options.shouldPoll);
  const dataRef = useRef<T | undefined>(undefined);

  useEffect(() => {
    shouldPollRef.current = options.shouldPoll;
  });

  const fetchInto = useCallback(
    (isCancelled: () => boolean = () => false) => {
      if (!path) return Promise.resolve();
      return api<T>(path).then(
        (result) => {
          if (isCancelled()) return;
          dataRef.current = result;
          setState({ path, data: result, error: null });
        },
        (e: unknown) => {
          if (isCancelled()) return;
          const error = e instanceof ApiError ? e : new ApiError(0, "Network error");
          setState((s) => ({ path, data: s.path === path ? s.data : undefined, error }));
        },
      );
    },
    [path],
  );
  const load = useCallback(() => fetchInto(), [fetchInto]);

  useEffect(() => {
    // The cancelled flag drops responses that arrive after the path changed (no stale data).
    let cancelled = false;
    void fetchInto(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [fetchInto]);

  useEffect(() => {
    if (!options.interval || !path) return;
    const id = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      const poll = shouldPollRef.current ? shouldPollRef.current(dataRef.current) : true;
      if (poll) void load();
    }, options.interval);
    return () => window.clearInterval(id);
  }, [options.interval, path, load]);

  const current = state.path === path;
  const setData = useCallback((update: (prev: T | undefined) => T | undefined) => {
    setState((s) => ({ ...s, data: update(s.data) }));
  }, []);

  return {
    data: current ? state.data : undefined,
    error: current ? state.error : null,
    loading: Boolean(path) && !current,
    reload: load,
    setData,
  };
}
