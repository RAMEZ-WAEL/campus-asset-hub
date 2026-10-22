import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Asset } from "../api/types";
import { BORROWER, json, mockApi, renderApp } from "../test/utils";
import { ReserveDialog } from "./Workflows";

afterEach(() => vi.unstubAllGlobals());

const ASSET = {
  id: 5,
  inventory_tag: "MEDIA-CAM-001",
  name: "Sony Alpha 7 IV",
  department: 1,
  department_detail: { id: 1, code: "media", name: "Media Center" },
} as Asset;

describe("ReserveDialog", () => {
  it("shows the overlap error from the server next to the start field", async () => {
    const { calls } = mockApi({
      "GET /auth/me/": () => BORROWER,
      "POST /reservations/": () =>
        json(
          {
            detail: "This asset is already reserved during the requested period.",
            code: "overlap",
            errors: { starts_at: ["This asset is already reserved during the requested period."] },
          },
          409,
        ),
    });
    renderApp(<ReserveDialog asset={ASSET} open onClose={() => undefined} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Purpose/), "Lecture capture");
    await user.click(screen.getByRole("button", { name: "Request reservation" }));
    const start = screen.getByLabelText(/Starts/);
    expect(await screen.findByText("This asset is already reserved during the requested period.")).toBeInTheDocument();
    expect(start).toHaveAttribute("aria-invalid", "true");
    const body = JSON.parse(String(calls.find((c) => c.method === "POST")!.init.body));
    expect(body).toMatchObject({ asset: 5, purpose: "Lecture capture" });
    expect(body.starts_at).toMatch(/Z$/);
  });
});
