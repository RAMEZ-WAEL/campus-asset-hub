import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { dashboard } from "../api/endpoints";
import type { AssetStatus, Priority } from "../api/types";
import { useSession } from "../auth/session";
import { ActivityList } from "../components/ActivityList";
import { ButtonLink } from "../components/ui/Button";
import { ErrorState, Spinner } from "../components/ui/Feedback";
import { Card, PageHeader } from "../components/ui/Layout";
import { ASSET_STATUS_LABEL, PRIORITY_LABEL } from "../lib/format";

function Metric({ label, value, to, tone = "default", note }: { label: string; value: number; to?: string; tone?: "default" | "alert"; note?: string }) {
  const body = (
    <>
      <p className="text-xs font-medium tracking-wide text-muted uppercase">{label}</p>
      <p className={`mt-2 text-3xl font-semibold tabular ${tone === "alert" && value > 0 ? "text-red-700" : "text-ink"}`}>{value}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </>
  );
  const cls = "block rounded-xl border border-line bg-surface p-5 transition-colors";
  return to ? (
    <Link to={to} className={`${cls} hover:border-brand-500`}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

const STATUS_COLOR: Record<AssetStatus, string> = {
  in_service: "bg-emerald-600",
  in_maintenance: "bg-amber-500",
  lost: "bg-red-600",
  retired: "bg-stone-400",
  disposed: "bg-stone-300",
};

export function DashboardPage() {
  const { user, isStaffAnywhere, isManagerAnywhere } = useSession();
  const query = useQuery({ queryKey: ["dashboard"], queryFn: () => dashboard.summary() });

  if (query.isLoading) return <Spinner label="Loading dashboard" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const d = query.data!;
  const greeting = `Welcome back, ${user?.first_name || user?.display_name}`;

  if (!isStaffAnywhere) {
    return (
      <>
        <PageHeader title={greeting} description="Your loans and reservations at a glance." actions={<ButtonLink to="/assets?available=true">Find equipment</ButtonLink>} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Metric label="My active loans" value={d.my_active_loans} to="/loans" />
          <Metric label="My upcoming reservations" value={d.my_upcoming_reservations} to="/reservations" />
        </div>
      </>
    );
  }

  const statuses = Object.entries(d.assets_by_status) as Array<[AssetStatus, number]>;
  const total = Math.max(1, d.assets_total);
  const priorities: Priority[] = ["critical", "high", "medium", "low"];

  return (
    <>
      <PageHeader
        title={greeting}
        description={d.scope === "all" ? "All departments" : "Your departments"}
        actions={
          <>
            <ButtonLink to="/loans?new=1" variant="secondary">
              Issue a loan
            </ButtonLink>
            <ButtonLink to="/assets/new">Add asset</ButtonLink>
          </>
        }
      />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Metric label="Total assets" value={d.assets_total} to="/assets" />
        <Metric label="Available now" value={d.assets_available} to="/assets?available=true" />
        <Metric label="Active loans" value={d.loans_active} to="/loans" note={`${d.loans_due_soon} due within 48 h`} />
        <Metric label="Overdue loans" value={d.loans_overdue} to="/loans?overdue=true" tone="alert" />
        <Metric label="Pending reservations" value={d.reservations_pending} to="/reservations?view=review&status=pending" />
        <Metric label="Upcoming (7 days)" value={d.reservations_upcoming} to="/reservations?view=review&status=approved" />
        <Metric label="Open maintenance" value={d.maintenance_open} to="/maintenance?is_open=true" />
        <Metric label="My active loans" value={d.my_active_loans} to="/loans?mine=true" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <Card title="Assets by status">
          <div className="flex h-3 overflow-hidden rounded-full bg-canvas" aria-hidden>
            {statuses.map(([status, count]) =>
              count ? <div key={status} className={STATUS_COLOR[status]} style={{ width: `${(count / total) * 100}%` }} /> : null,
            )}
          </div>
          <ul className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
            {statuses.map(([status, count]) => (
              <li key={status} className="flex items-center justify-between gap-2">
                <Link to={`/assets?status=${status}`} className="flex items-center gap-2 hover:underline">
                  <span className={`size-2.5 rounded-sm ${STATUS_COLOR[status]}`} aria-hidden />
                  {ASSET_STATUS_LABEL[status]}
                </Link>
                <span className="font-medium tabular">{count}</span>
              </li>
            ))}
          </ul>
          <h3 className="mt-6 text-xs font-semibold tracking-wide text-muted uppercase">Open maintenance by priority</h3>
          <ul className="mt-2 grid grid-cols-4 gap-2 text-sm">
            {priorities.map((p) => (
              <li key={p} className="rounded-lg bg-canvas px-3 py-2">
                <p className="text-xs text-muted">{PRIORITY_LABEL[p]}</p>
                <p className="font-semibold tabular">{d.maintenance_by_priority[p] ?? 0}</p>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Recent activity" actions={isManagerAnywhere ? <Link to="/audit" className="text-sm text-brand-700 hover:underline">Audit trail</Link> : undefined} padded={false}>
          {d.recent_activity.length ? (
            <ActivityList events={d.recent_activity} />
          ) : (
            <p className="px-5 py-8 text-center text-sm text-muted">
              {isManagerAnywhere ? "No activity yet." : "Activity is visible to department managers."}
            </p>
          )}
        </Card>
      </div>
    </>
  );
}
