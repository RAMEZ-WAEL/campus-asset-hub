/**
 * Thin fetch wrapper for the Django API.
 *
 * - Same-origin requests with the session cookie.
 * - Sends X-CSRFToken (read from the `cah_csrftoken` cookie) on unsafe methods,
 *   fetching /auth/csrf/ first when the cookie is missing.
 * - Normalises the backend error envelope `{detail, code, errors}` into ApiError.
 * - Broadcasts `session-expired` on 401 so the app can return to the login page.
 */

export const API_BASE = "/api/v1";
const CSRF_COOKIE = "cah_csrftoken";

export type FieldErrors = Record<string, string[]>;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: FieldErrors;

  constructor(status: number, message: string, code = "error", fieldErrors: FieldErrors = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }

  fieldError(name: string): string | undefined {
    return this.fieldErrors[name]?.[0];
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

export const sessionEvents = new EventTarget();

function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

let csrfPromise: Promise<void> | null = null;

export async function ensureCsrf(force = false): Promise<string> {
  if (force || !readCookie(CSRF_COOKIE)) {
    csrfPromise ??= fetch(`${API_BASE}/auth/csrf/`, { credentials: "same-origin" }).then(() => undefined);
    try {
      await csrfPromise;
    } finally {
      csrfPromise = null;
    }
  }
  return readCookie(CSRF_COOKIE) ?? "";
}

type Query = Record<string, string | number | boolean | null | undefined | Array<string | number>>;

export function buildQuery(params?: Query): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => search.append(key, String(v)));
    else search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

interface RequestOptions {
  method?: string;
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
}

/** An empty input reaches the server as null or ""; people only need to know that it is required. */
function plainWords(message: string): string {
  return /^This field may not be (null|blank)\.$/.test(message) ? "This field is required." : message;
}

async function parseError(response: Response): Promise<ApiError> {
  let payload: { detail?: unknown; code?: unknown; errors?: unknown } = {};
  try {
    payload = await response.json();
  } catch {
    /* non-JSON error (proxy, 502 …) */
  }
  const fallback =
    response.status === 403
      ? "You do not have permission to do that."
      : response.status === 404
        ? "Not found."
        : response.status >= 500
          ? "The server had a problem. Please try again."
          : "The request could not be completed.";
  const detail = typeof payload.detail === "string" ? payload.detail : fallback;
  const code = typeof payload.code === "string" ? payload.code : "error";
  const errors =
    payload.errors && typeof payload.errors === "object" ? (payload.errors as FieldErrors) : ({} as FieldErrors);
  const worded = Object.fromEntries(Object.entries(errors).map(([field, messages]) => [field, messages.map(plainWords)]));
  return new ApiError(response.status, plainWords(detail), code, worded);
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;

  if (options.body instanceof FormData) {
    body = options.body;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  const unsafe = !["GET", "HEAD", "OPTIONS"].includes(method);
  if (unsafe) headers["X-CSRFToken"] = await ensureCsrf();

  const send = () =>
    fetch(`${API_BASE}${path}${buildQuery(options.query)}`, {
      method,
      headers,
      body,
      credentials: "same-origin",
      signal: options.signal,
    });

  let response = await send();
  if (unsafe && response.status === 403) {
    // The CSRF cookie may have rotated (e.g. after login in another tab): refresh once.
    const clone = response.clone();
    const err = await parseError(clone);
    if (/csrf/i.test(err.message)) {
      headers["X-CSRFToken"] = await ensureCsrf(true);
      response = await send();
    }
  }

  if (response.status === 401) {
    sessionEvents.dispatchEvent(new Event("session-expired"));
    throw await parseError(response);
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  const type = response.headers.get("content-type") ?? "";
  if (type.includes("application/json")) return (await response.json()) as T;
  return (await response.text()) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>(path, { query, signal }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

/** Trigger a browser download for a same-origin authenticated GET (e.g. CSV export). */
export function downloadUrl(path: string, query?: Query): string {
  return `${API_BASE}${path}${buildQuery(query)}`;
}
