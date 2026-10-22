import type { ReactNode } from "react";

import type { AssetStatus, LoanStatus, MaintenanceStatus, Priority, ReservationStatus } from "../../api/types";
import {
  ASSET_STATUS_LABEL,
  LOAN_STATUS_LABEL,
  MAINTENANCE_STATUS_LABEL,
  PRIORITY_LABEL,
  RESERVATION_STATUS_LABEL,
} from "../../lib/format";

export type Tone = "green" | "amber" | "red" | "blue" | "slate" | "violet";

const TONES: Record<Tone, string> = {
  green: "bg-emerald-50 text-emerald-800 ring-emerald-600/25",
  amber: "bg-amber-50 text-amber-900 ring-amber-600/30",
  red: "bg-red-50 text-red-800 ring-red-600/25",
  blue: "bg-sky-50 text-sky-800 ring-sky-600/25",
  slate: "bg-stone-100 text-stone-700 ring-stone-500/25",
  violet: "bg-violet-50 text-violet-800 ring-violet-600/25",
};
const DOTS: Record<Tone, string> = {
  green: "bg-emerald-600",
  amber: "bg-amber-500",
  red: "bg-red-600",
  blue: "bg-sky-600",
  slate: "bg-stone-400",
  violet: "bg-violet-600",
};

/** Text label plus a colored dot: status is never conveyed by color alone. */
export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset ${TONES[tone]}`}
    >
      <span className={`size-1.5 rounded-full ${DOTS[tone]}`} aria-hidden />
      {children}
    </span>
  );
}

const ASSET_TONE: Record<AssetStatus, Tone> = {
  in_service: "green",
  in_maintenance: "amber",
  lost: "red",
  retired: "slate",
  disposed: "slate",
};

export function AssetStatusBadge({ status }: { status: AssetStatus }) {
  return <Badge tone={ASSET_TONE[status]}>{ASSET_STATUS_LABEL[status]}</Badge>;
}

export function AvailabilityBadge({ available, onLoan }: { available: boolean; onLoan: boolean }) {
  if (available) return <Badge tone="green">Available</Badge>;
  if (onLoan) return <Badge tone="blue">On loan</Badge>;
  return <Badge tone="slate">Unavailable</Badge>;
}

const RES_TONE: Record<ReservationStatus, Tone> = {
  pending: "amber",
  approved: "green",
  rejected: "red",
  cancelled: "slate",
  fulfilled: "blue",
  expired: "slate",
};

export function ReservationStatusBadge({ status }: { status: ReservationStatus }) {
  return <Badge tone={RES_TONE[status]}>{RESERVATION_STATUS_LABEL[status]}</Badge>;
}

export function LoanStatusBadge({ status, overdue }: { status: LoanStatus; overdue: boolean }) {
  if (status === "active" && overdue) return <Badge tone="red">Overdue</Badge>;
  const tone: Record<LoanStatus, Tone> = { active: "blue", returned: "green", lost: "red" };
  return <Badge tone={tone[status]}>{LOAN_STATUS_LABEL[status]}</Badge>;
}

const MT_TONE: Record<MaintenanceStatus, Tone> = {
  open: "amber",
  in_progress: "blue",
  on_hold: "violet",
  resolved: "green",
  cancelled: "slate",
};

export function MaintenanceStatusBadge({ status }: { status: MaintenanceStatus }) {
  return <Badge tone={MT_TONE[status]}>{MAINTENANCE_STATUS_LABEL[status]}</Badge>;
}

const PRIORITY_TONE: Record<Priority, Tone> = { low: "slate", medium: "blue", high: "amber", critical: "red" };

export function PriorityBadge({ priority }: { priority: Priority }) {
  return <Badge tone={PRIORITY_TONE[priority]}>{PRIORITY_LABEL[priority]}</Badge>;
}
