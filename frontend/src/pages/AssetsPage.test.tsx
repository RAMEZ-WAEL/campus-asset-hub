import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Asset } from "../api/types";
import { BORROWER, STAFF, json, mockApi, page, renderApp } from "../test/utils";
import { AssetsPage } from "./AssetsPage";

afterEach(() => vi.unstubAllGlobals());

function asset(overrides: Partial<Asset> = {}): Asset {
  return {
    id: 1,
    inventory_tag: "IT-LAP-001",
    name: "Dell Latitude 7440",
    description: "",
    category: 1,
    category_name: "Laptop",
    manufacturer: "Dell",
    model_number: "7440",
    department: 1,
    department_detail: { id: 1, code: "it", name: "IT Services" },
    building: "Library",
    room: "A-1",
    warranty_expires: null,
    status: "in_service",
    is_loanable: true,
    is_available: true,
    has_active_loan: false,
    status_changed_at: null,
    can_manage: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

const common = {
  "GET /departments/": () => page([{ id: 1, code: "it", name: "IT Services" }]),
  "GET /categories/": () => [{ id: 1, name: "Laptop", description: "" }],
};

describe("AssetsPage", () => {
  it("lists assets with status and availability", async () => {
    mockApi({
      ...common,
      "GET /auth/me/": () => STAFF,
      "GET /assets/": () => page([asset(), asset({ id: 2, inventory_tag: "IT-LAP-002", is_available: false, has_active_loan: true })]),
    });
    renderApp(<AssetsPage />, { path: "/assets", route: "/assets" });
    const table = await screen.findByRole("table", { name: "Assets" });
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(within(table).getByText("On loan")).toBeInTheDocument();
    expect(screen.getByText("2 assets")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Add asset" })).toBeInTheDocument();
  });

  it("sends filters to the server", async () => {
    const { calls } = mockApi({ ...common, "GET /auth/me/": () => STAFF, "GET /assets/": () => page([asset()]) });
    renderApp(<AssetsPage />, { path: "/assets", route: "/assets" });
    await screen.findByRole("table", { name: "Assets" });
    await userEvent.setup().selectOptions(screen.getByLabelText("Availability"), "true");
    await waitFor(() => expect(calls.some((c) => c.path === "/assets/" && c.url.searchParams.get("available") === "true")).toBe(true));
  });

  it("shows an empty state", async () => {
    mockApi({ ...common, "GET /auth/me/": () => STAFF, "GET /assets/": () => page([]) });
    renderApp(<AssetsPage />, { path: "/assets", route: "/assets" });
    expect(await screen.findByText("No assets match these filters")).toBeInTheDocument();
  });

  it("shows an error state with retry", async () => {
    mockApi({ ...common, "GET /auth/me/": () => STAFF, "GET /assets/": () => json({ detail: "Database unavailable." }, 503) });
    renderApp(<AssetsPage />, { path: "/assets", route: "/assets" });
    expect(await screen.findByText("Something went wrong")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("hides staff actions from borrowers", async () => {
    mockApi({ ...common, "GET /auth/me/": () => BORROWER, "GET /assets/": () => page([asset({ can_manage: false })]) });
    renderApp(<AssetsPage />, { path: "/assets", route: "/assets" });
    await screen.findByRole("table", { name: "Assets" });
    expect(screen.queryByRole("link", { name: "Add asset" })).not.toBeInTheDocument();
    expect(screen.queryByText("Export CSV")).not.toBeInTheDocument();
  });
});
