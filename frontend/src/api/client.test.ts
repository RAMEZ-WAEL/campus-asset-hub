import { afterEach, describe, expect, it, vi } from "vitest";

import { json, mockApi } from "../test/utils";
import { ApiError, api, buildQuery, sessionEvents } from "./client";

afterEach(() => {
  document.cookie = "cah_csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
  vi.unstubAllGlobals();
});

describe("buildQuery", () => {
  it("skips empty values and repeats arrays", () => {
    expect(buildQuery({ a: 1, b: "", c: undefined, d: null, e: ["x", "y"], f: false })).toBe("?a=1&e=x&e=y&f=false");
    expect(buildQuery({})).toBe("");
  });
});

describe("request", () => {
  it("fetches a CSRF cookie and sends it on unsafe requests", async () => {
    const { calls } = mockApi({ "POST /things/": () => ({ ok: true }) });
    await api.post("/things/", { name: "x" });
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["GET /auth/csrf/", "POST /things/"]);
    const headers = calls[1]!.init.headers as Record<string, string>;
    expect(headers["X-CSRFToken"]).toBe("test-token");
    expect(headers["Content-Type"]).toBe("application/json");
    expect(calls[1]!.init.credentials).toBe("same-origin");
  });

  it("does not send CSRF on GET", async () => {
    const { calls } = mockApi({ "GET /things/": () => [] });
    await api.get("/things/", { page: 2 });
    expect(calls).toHaveLength(1);
    expect(calls[0]!.url.search).toBe("?page=2");
  });

  it("maps the error envelope to ApiError with field errors", async () => {
    mockApi({
      "POST /things/": () =>
        json({ detail: "Name is required.", code: "invalid", errors: { name: ["Name is required."] } }, 400),
    });
    const error = await api.post("/things/", {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(400);
    expect((error as ApiError).fieldError("name")).toBe("Name is required.");
  });

  it("uses a friendly fallback for non-JSON server errors", async () => {
    mockApi({ "GET /boom/": () => new Response("<html>bad gateway</html>", { status: 502 }) });
    const error = (await api.get("/boom/").catch((e: unknown) => e)) as ApiError;
    expect(error.message).toBe("The server had a problem. Please try again.");
  });

  it("announces an expired session on 401", async () => {
    mockApi({ "GET /auth/me/": () => json({ detail: "Not logged in", code: "not_authenticated" }, 401) });
    const listener = vi.fn();
    sessionEvents.addEventListener("session-expired", listener);
    await expect(api.get("/auth/me/")).rejects.toBeInstanceOf(ApiError);
    expect(listener).toHaveBeenCalledOnce();
    sessionEvents.removeEventListener("session-expired", listener);
  });

  it("refreshes the CSRF token once when the server rejects it", async () => {
    let attempts = 0;
    const { calls } = mockApi({
      "POST /things/": () => {
        attempts += 1;
        return attempts === 1 ? json({ detail: "CSRF Failed: CSRF token missing.", code: "permission_denied" }, 403) : { ok: true };
      },
    });
    document.cookie = "cah_csrftoken=stale";
    await expect(api.post("/things/")).resolves.toEqual({ ok: true });
    expect(calls.filter((c) => c.path === "/auth/csrf/")).toHaveLength(1);
  });
});
