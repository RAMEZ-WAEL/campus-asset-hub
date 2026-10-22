import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AssetStatusBadge, AvailabilityBadge, LoanStatusBadge } from "./Badge";

describe("status badges", () => {
  it("always carries a text label (not color alone)", () => {
    render(
      <>
        <AssetStatusBadge status="in_maintenance" />
        <AvailabilityBadge available={false} onLoan />
        <LoanStatusBadge status="active" overdue />
        <LoanStatusBadge status="returned" overdue={false} />
      </>,
    );
    expect(screen.getByText("In maintenance")).toBeInTheDocument();
    expect(screen.getByText("On loan")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Returned")).toBeInTheDocument();
  });
});
