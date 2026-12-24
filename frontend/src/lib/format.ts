import type { AssetStatus, LoanStatus, MaintenanceStatus, Priority, ReservationStatus } from "../api/types";

const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dateOnly = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const money = new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" });

export function formatDateTime(value: string | null | undefined): string {
  return value ? dateTime.format(new Date(value)) : "—";
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  // Date-only strings are calendar dates; avoid shifting them through UTC.
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00`) : new Date(value);
  return dateOnly.format(date);
}

export function formatMoney(value: string | null | undefined): string {
  return value === null || value === undefined || value === "" ? "—" : money.format(Number(value));
}

export function relativeTo(value: string, now: Date = new Date()): string {
  const diffMs = new Date(value).getTime() - now.getTime();
  const abs = Math.abs(diffMs);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (abs < 3_600_000) return rtf.format(Math.round(diffMs / 60_000), "minute");
  if (abs < 86_400_000) return rtf.format(Math.round(diffMs / 3_600_000), "hour");
  return rtf.format(Math.round(diffMs / 86_400_000), "day");
}

/** `<input type="datetime-local">` value (local time) → ISO string with offset, or null when it is empty. */
export function localInputToIso(value: string): string | null {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

/** Date → value for `<input type="datetime-local">` in local time. */
export function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(
    date.getMinutes(),
  )}`;
}

export function hoursFromNow(hours: number, roundTo = 15): Date {
  const date = new Date(Date.now() + hours * 3_600_000);
  date.setSeconds(0, 0);
  date.setMinutes(Math.ceil(date.getMinutes() / roundTo) * roundTo);
  return date;
}

export const ASSET_STATUS_LABEL: Record<AssetStatus, string> = {
  in_service: "In service",
  in_maintenance: "In maintenance",
  lost: "Lost",
  retired: "Retired",
  disposed: "Disposed",
};

export const RESERVATION_STATUS_LABEL: Record<ReservationStatus, string> = {
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
  fulfilled: "Fulfilled",
  expired: "Expired",
};

export const LOAN_STATUS_LABEL: Record<LoanStatus, string> = {
  active: "Active",
  returned: "Returned",
  lost: "Lost",
};

export const MAINTENANCE_STATUS_LABEL: Record<MaintenanceStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  on_hold: "On hold",
  resolved: "Resolved",
  cancelled: "Cancelled",
};

export const PRIORITY_LABEL: Record<Priority, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

export const MAINTENANCE_TRANSITIONS: Record<MaintenanceStatus, MaintenanceStatus[]> = {
  open: ["in_progress", "on_hold", "resolved", "cancelled"],
  in_progress: ["on_hold", "resolved", "cancelled"],
  on_hold: ["in_progress", "resolved", "cancelled"],
  resolved: [],
  cancelled: [],
};

export const LIFECYCLE_TRANSITIONS: Record<AssetStatus, AssetStatus[]> = {
  in_service: ["retired", "lost"],
  in_maintenance: ["retired"],
  lost: ["in_service", "retired"],
  retired: ["in_service", "disposed"],
  disposed: [],
};

const SPECIAL_ACTIONS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.login_failed": "Failed sign-in attempt",
  "auth.password_changed": "Password changed",
  "loan.overdue": "Loan became overdue",
  "loan.reminder_sent": "Due-date reminder sent",
  "asset.exported": "Inventory exported",
};

export function humanizeAction(action: string): string {
  if (SPECIAL_ACTIONS[action]) return SPECIAL_ACTIONS[action];
  const [entity = "", verb = ""] = action.split(".");
  const nouns: Record<string, string> = {
    asset: "Asset",
    category: "Category",
    reservation: "Reservation",
    loan: "Loan",
    maintenance: "Maintenance",
    membership: "Membership",
    department: "Department",
    user: "User",
    import: "Import",
    auth: "Sign-in",
  };
  return `${nouns[entity] ?? entity} ${verb.replaceAll("_", " ")}`.trim();
}
