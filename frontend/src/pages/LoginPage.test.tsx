import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { STAFF, json, mockApi, renderApp } from "../test/utils";
import { LoginPage } from "./LoginPage";

afterEach(() => vi.unstubAllGlobals());

describe("LoginPage", () => {
  it("shows the server's error and clears the password", async () => {
    mockApi({
      "GET /auth/me/": () => json({ detail: "Authentication credentials were not provided.", code: "not_authenticated" }, 401),
      "POST /auth/login/": () => json({ detail: "Invalid username or password.", code: "invalid_credentials" }, 400),
    });
    renderApp(<LoginPage />, { path: "/login", route: "/login" });
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Username/), "it.staff");
    await user.type(screen.getByLabelText(/Password/), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid username or password.");
    expect(screen.getByLabelText(/Password/)).toHaveValue("");
  });

  it("signs in and leaves the login page", async () => {
    const { calls } = mockApi({
      "GET /auth/me/": () => json({ detail: "no", code: "not_authenticated" }, 401),
      "POST /auth/login/": () => STAFF,
    });
    renderApp(<LoginPage />, { path: "/login", route: "/login" });
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Username/), "it.staff");
    await user.type(screen.getByLabelText(/Password/), "secret-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Navigated away")).toBeInTheDocument();
    const login = calls.find((c) => c.path === "/auth/login/")!;
    expect(JSON.parse(String(login.init.body))).toEqual({ username: "it.staff", password: "secret-password" });
  });

  it("disables submit until both fields are filled", async () => {
    mockApi({ "GET /auth/me/": () => json({ detail: "no" }, 401) });
    renderApp(<LoginPage />, { path: "/login", route: "/login" });
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled());
  });
});
