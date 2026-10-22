import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import type { Me } from "../api/types";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/ui/Toast";

export const STAFF: Me = {
  id: 2,
  username: "it.staff",
  display_name: "Lina Mansour",
  email: "it.staff@campus.example",
  first_name: "Lina",
  last_name: "Mansour",
  is_system_admin: false,
  memberships: [{ department_id: 1, department_code: "it", department_name: "IT Services", role: "staff" }],
};

export const BORROWER: Me = {
  ...STAFF,
  id: 7,
  username: "student.ali",
  display_name: "Ali Hassan",
  first_name: "Ali",
  memberships: [{ department_id: 1, department_code: "it", department_name: "IT Services", role: "borrower" }],
};

type Handler = (url: URL, init: RequestInit) => unknown | Response | Promise<unknown | Response>;

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Route fetch calls by "METHOD /path" (path without /api/v1 and query string). */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Array<{ method: string; path: string; url: URL; init: RequestInit }> = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init.method ?? "GET").toUpperCase();
    const path = url.pathname.replace(/^\/api\/v1/, "");
    calls.push({ method, path, url, init });
    if (path === "/auth/csrf/") {
      document.cookie = "cah_csrftoken=test-token";
      return new Response(null, { status: 204 });
    }
    const handler = routes[`${method} ${path}`];
    if (!handler) return json({ detail: `No mock for ${method} ${path}`, code: "not_found" }, 404);
    const result = await handler(url, init);
    return result instanceof Response ? result : json(result);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

export function page<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

export function renderApp(ui: ReactElement, { path = "/", route = "/" }: { path?: string; route?: string } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SessionProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={[route]}>
            <Routes>
              <Route path={path} element={ui} />
              <Route path="*" element={<p>Navigated away</p>} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </SessionProvider>
    </QueryClientProvider>,
  );
}
