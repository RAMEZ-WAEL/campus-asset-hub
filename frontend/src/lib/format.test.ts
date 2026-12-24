import { describe, expect, it } from "vitest";

import { isCurrent } from "../pages/ReservationsPage";
import { formatDate, formatMoney, humanizeAction, localInputToIso, toLocalInput } from "./format";

describe("format helpers", () => {
  it("formats calendar dates without timezone drift", () => {
    expect(formatDate("2026-01-01")).toMatch(/2026/);
    expect(formatDate(null)).toBe("—");
  });

  it("formats money and empty values", () => {
    expect(formatMoney("1249.5")).toMatch(/1,249\.50/);
    expect(formatMoney(null)).toBe("—");
  });

  it("round-trips datetime-local values through ISO", () => {
    const local = toLocalInput(new Date(2026, 4, 3, 9, 30));
    expect(local).toBe("2026-05-03T09:30");
    expect(new Date(localInputToIso(local)!).getHours()).toBe(9);
  });

  it("humanizes audit actions", () => {
    expect(humanizeAction("reservation.approved")).toBe("Reservation approved");
    expect(humanizeAction("maintenance.status_changed")).toBe("Maintenance status changed");
    expect(humanizeAction("auth.login")).toBe("Signed in");
  });

  it("allows checkout from 30 minutes before a reservation starts until it ends", () => {
    const now = Date.parse("2026-05-03T10:00:00Z");
    const window = (start: string, end: string) => ({ starts_at: start, ends_at: end });
    expect(isCurrent(window("2026-05-03T10:20:00Z", "2026-05-03T12:00:00Z"), now)).toBe(true);
    expect(isCurrent(window("2026-05-03T11:00:00Z", "2026-05-03T12:00:00Z"), now)).toBe(false);
    expect(isCurrent(window("2026-05-03T08:00:00Z", "2026-05-03T10:00:00Z"), now)).toBe(false);
  });
});
