import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { audit } from "../api/endpoints";
import type { AuditEvent } from "../api/types";
import { ApiError } from "../api/client";
import { useDepartments, useSession } from "../auth/session";
import { EmptyState, ErrorState, Spinner } from "../components/ui/Feedback";
import { Field, Input, Select } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { DataTable, Pagination, type Column } from "../components/ui/Table";
import { formatDateTime, humanizeAction } from "../lib/format";
import { usePageFallback, useUrlFilters } from "../lib/hooks";

const PAGE_SIZE = 30;

function Changes({ event }: { event: AuditEvent }) {
  const entries = Object.entries(event.changes ?? {});
  const meta = Object.entries(event.metadata ?? {}).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length));
  if (!entries.length && !meta.length) return <span className="text-muted">—</span>;
  return (
    <ul className="flex flex-col gap-0.5 font-mono text-xs">
      {entries.map(([field, c]) => (
        <li key={field}>
          <span className="text-muted">{field}:</span> {String(c.from ?? "∅")} → {String(c.to ?? "∅")}
        </li>
      ))}
      {meta.slice(0, 3).map(([k, v]) => (
        <li key={k} className="text-muted">
          {k}: {typeof v === "object" ? JSON.stringify(v) : String(v)}
        </li>
      ))}
    </ul>
  );
}

export function AuditPage() {
  const { isManagerAnywhere, user } = useSession();
  const departments = useDepartments("manager");
  const { values, page, set, setPage } = useUrlFilters(["action_prefix", "entity_type", "since", "department_id"] as const);
  const params = {
    action_prefix: values.action_prefix,
    entity_type: values.entity_type,
    department_id: values.department_id,
    since: values.since ? new Date(`${values.since}T00:00:00`).toISOString() : undefined,
    page,
    page_size: PAGE_SIZE,
  };
  const list = useQuery({ queryKey: ["audit", params], queryFn: () => audit.list(params), placeholderData: keepPreviousData, enabled: isManagerAnywhere });

  const steppingBack = usePageFallback(list.error, page, setPage);

  if (!isManagerAnywhere) return <ErrorState error={new ApiError(403, "This area is for department managers.")} />;

  const columns: Column<AuditEvent>[] = [
    { key: "time", header: "When", cell: (e) => <time dateTime={e.created_at} className="tabular">{formatDateTime(e.created_at)}</time> },
    { key: "action", header: "Event", cell: (e) => <span className="font-medium">{humanizeAction(e.action)}</span> },
    { key: "entity", header: "Record", cell: (e) => e.entity_label || `${e.entity_type} #${e.entity_id}` },
    { key: "actor", header: "By", cell: (e) => e.actor_name },
    { key: "changes", header: "Details", cell: (e) => <Changes event={e} />, className: "hidden lg:table-cell" },
  ];

  return (
    <>
      <PageHeader title="Audit trail" description="Append-only record of changes. Entries cannot be edited or deleted." />
      <Card padded={false}>
        <div className="grid gap-3 border-b border-line p-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Event type">
            <Select value={values.action_prefix} onChange={(e) => set("action_prefix", e.target.value)}>
              <option value="">All events</option>
              <option value="asset.">Assets</option>
              <option value="reservation.">Reservations</option>
              <option value="loan.">Loans</option>
              <option value="maintenance.">Maintenance</option>
              <option value="import.">Imports</option>
              <option value="membership.">Memberships</option>
              {user?.is_system_admin && <option value="auth.">Sign-ins</option>}
              {user?.is_system_admin && <option value="user.">Users</option>}
              {user?.is_system_admin && <option value="category.">Categories</option>}
            </Select>
          </Field>
          <Field label="Department">
            <Select value={values.department_id} onChange={(e) => set("department_id", e.target.value)}>
              <option value="">All visible</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Since">
            <Input type="date" value={values.since} onChange={(e) => set("since", e.target.value)} />
          </Field>
        </div>
        {list.isLoading || steppingBack ? (
          <Spinner label="Loading audit trail" />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : list.data!.results.length === 0 ? (
          <EmptyState title="No events match" />
        ) : (
          <>
            <DataTable caption="Audit events" columns={columns} rows={list.data!.results} />
            <Pagination page={page} pageSize={PAGE_SIZE} count={list.data!.count} onPage={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
