import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { maintenance } from "../api/endpoints";
import type { MaintenanceStatus, Priority, Ticket } from "../api/types";
import { useSession } from "../auth/session";
import { NewTicketDialog } from "../components/Workflows";
import { MaintenanceStatusBadge, PriorityBadge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Dialog } from "../components/ui/Dialog";
import { EmptyState, ErrorState, Spinner, errorMessage, fieldError } from "../components/ui/Feedback";
import { Field, FormError, Input, Select, Textarea } from "../components/ui/Form";
import { Card, DescriptionList, PageHeader } from "../components/ui/Layout";
import { DataTable, Pagination, type Column } from "../components/ui/Table";
import { useToast } from "../components/ui/Toast";
import {
  MAINTENANCE_STATUS_LABEL,
  MAINTENANCE_TRANSITIONS,
  PRIORITY_LABEL,
  formatDateTime,
  formatMoney,
} from "../lib/format";
import { usePageFallback, useUrlFilters } from "../lib/hooks";

const PAGE_SIZE = 20;

export function MaintenancePage() {
  const { isStaffAnywhere } = useSession();
  const { values, page, set, update, setPage } = useUrlFilters(["is_open", "status", "priority", "ticket"] as const, ["ticket"]);
  const [newOpen, setNewOpen] = useState(false);
  const isOpen = values.is_open === "" && !values.status ? "true" : values.is_open;
  const params = {
    is_open: values.status ? undefined : isOpen === "all" ? undefined : isOpen,
    status: values.status || undefined,
    priority: values.priority || undefined,
    ordering: "-created_at",
    page,
    page_size: PAGE_SIZE,
  };
  const list = useQuery({ queryKey: ["maintenance", params], queryFn: () => maintenance.list(params), placeholderData: keepPreviousData });
  const steppingBack = usePageFallback(list.error, page, setPage);
  const selectedId = values.ticket ? Number(values.ticket) : null;

  const columns: Column<Ticket>[] = [
    {
      key: "title",
      header: "Ticket",
      cell: (t) => (
        <button type="button" className="text-left hover:underline" onClick={() => set("ticket", String(t.id))}>
          <span className="font-mono text-xs text-muted">MT-{t.id}</span>
          <span className="block font-medium">{t.title}</span>
        </button>
      ),
    },
    {
      key: "asset",
      header: "Asset",
      cell: (t) => (
        <Link to={`/assets/${t.asset}`} className="hover:underline">
          {t.asset_detail.inventory_tag}
          <span className="block text-xs text-muted">{t.asset_detail.name}</span>
        </Link>
      ),
    },
    { key: "priority", header: "Priority", cell: (t) => <PriorityBadge priority={t.priority} /> },
    { key: "status", header: "Status", cell: (t) => <MaintenanceStatusBadge status={t.status} /> },
    { key: "assignee", header: "Assignee", cell: (t) => t.assignee_detail?.display_name ?? "Unassigned", className: "hidden md:table-cell" },
    { key: "opened", header: "Opened", cell: (t) => formatDateTime(t.created_at), className: "hidden lg:table-cell tabular" },
  ];

  return (
    <>
      <PageHeader title="Maintenance" description="Repairs, calibrations and reported problems." actions={<Button onClick={() => setNewOpen(true)}>{isStaffAnywhere ? "New ticket" : "Report a problem"}</Button>} />
      <Card padded={false}>
        <div className="flex flex-wrap items-end gap-3 border-b border-line p-4">
          <Field label="Show" className="w-40">
            <Select
              value={values.status ? "" : isOpen}
              onChange={(e) => update({ status: "", is_open: e.target.value === "true" ? "" : e.target.value })}
            >
              <option value="true">Open</option>
              <option value="false">Closed</option>
              <option value="all">All</option>
              {values.status && <option value="">By status</option>}
            </Select>
          </Field>
          <Field label="Status" className="w-40">
            <Select value={values.status} onChange={(e) => set("status", e.target.value)}>
              <option value="">Any</option>
              {(Object.keys(MAINTENANCE_STATUS_LABEL) as MaintenanceStatus[]).map((s) => (
                <option key={s} value={s}>
                  {MAINTENANCE_STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Priority" className="w-40">
            <Select value={values.priority} onChange={(e) => set("priority", e.target.value)}>
              <option value="">Any</option>
              {(Object.keys(PRIORITY_LABEL) as Priority[]).map((p) => (
                <option key={p} value={p}>
                  {PRIORITY_LABEL[p]}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        {list.isLoading || steppingBack ? (
          <Spinner label="Loading tickets" />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : list.data!.results.length === 0 ? (
          <EmptyState title="No tickets here">Nothing matches these filters.</EmptyState>
        ) : (
          <>
            <DataTable caption="Maintenance tickets" columns={columns} rows={list.data!.results} />
            <Pagination page={page} pageSize={PAGE_SIZE} count={list.data!.count} onPage={setPage} />
          </>
        )}
      </Card>
      {newOpen && <NewTicketDialog open onClose={() => setNewOpen(false)} />}
      {selectedId && <TicketDialog id={selectedId} onClose={() => set("ticket", "")} />}
    </>
  );
}

function TicketDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const query = useQuery({ queryKey: ["maintenance", "detail", id], queryFn: () => maintenance.get(id) });
  const client = useQueryClient();
  const toast = useToast();
  const [next, setNext] = useState<MaintenanceStatus | "">("");
  const [note, setNote] = useState("");
  const [resolution, setResolution] = useState("");
  const [cost, setCost] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      maintenance.transition(id, { status: next as MaintenanceStatus, note, resolution_notes: resolution, cost: cost === "" ? null : cost }),
    onSuccess: (t) => {
      ["maintenance", "asset", "assets", "dashboard"].forEach((k) => client.invalidateQueries({ queryKey: [k] }));
      toast(`MT-${t.id} is now ${MAINTENANCE_STATUS_LABEL[t.status].toLowerCase()}.`);
      setNext("");
      setNote("");
      setResolution("");
      setCost("");
    },
  });
  const t = query.data;
  const options = t ? MAINTENANCE_TRANSITIONS[t.status] : [];

  return (
    <Dialog open onClose={onClose} size="lg" title={t ? `MT-${t.id} · ${t.title}` : "Ticket"}>
      {query.isLoading ? (
        <Spinner />
      ) : query.isError ? (
        <ErrorState error={query.error} />
      ) : (
        t && (
          <div className="flex flex-col gap-5">
            <div className="flex flex-wrap gap-2">
              <PriorityBadge priority={t.priority} />
              <MaintenanceStatusBadge status={t.status} />
              {t.takes_asset_out_of_service && <span className="text-xs text-muted">Asset out of service while open</span>}
            </div>
            <DescriptionList
              items={[
                ["Asset", <Link key="a" to={`/assets/${t.asset}`} className="text-brand-700 hover:underline">{`${t.asset_detail.inventory_tag} · ${t.asset_detail.name}`}</Link>],
                ["Reported by", `${t.reporter.display_name} on ${formatDateTime(t.created_at)}`],
                ["Assignee", t.assignee_detail?.display_name ?? "Unassigned"],
                ["Cost", formatMoney(t.cost)],
                ["Description", t.description],
                ["Resolution", t.resolution_notes],
              ]}
            />
            <div>
              <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">History</h3>
              <ol className="mt-2 flex flex-col gap-2 border-l-2 border-line pl-4">
                {t.history.map((h) => (
                  <li key={h.id} className="text-sm">
                    <span className="font-medium">{MAINTENANCE_STATUS_LABEL[h.to_status]}</span>
                    <span className="text-muted">
                      {" "}
                      · {h.actor.display_name} · {formatDateTime(h.created_at)}
                    </span>
                    {h.note && <p className="text-muted">{h.note}</p>}
                  </li>
                ))}
              </ol>
            </div>
            {t.can_manage && options.length > 0 && (
              <form
                className="flex flex-col gap-3 rounded-lg border border-line bg-canvas/60 p-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  mutation.mutate();
                }}
                noValidate
              >
                <h3 className="text-sm font-semibold">Update status</h3>
                <FormError message={mutation.error && !fieldError(mutation.error, "resolution_notes") ? errorMessage(mutation.error) : null} />
                <Field label="Move to" required>
                  <Select value={next} onChange={(e) => setNext(e.target.value as MaintenanceStatus)}>
                    <option value="">Choose…</option>
                    {options.map((s) => (
                      <option key={s} value={s}>
                        {MAINTENANCE_STATUS_LABEL[s]}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Note">
                  <Input value={note} onChange={(e) => setNote(e.target.value)} />
                </Field>
                {next === "resolved" && (
                  <div className="grid gap-3 sm:grid-cols-[1fr_10rem]">
                    <Field label="Resolution" required error={fieldError(mutation.error, "resolution_notes")}>
                      <Textarea value={resolution} onChange={(e) => setResolution(e.target.value)} />
                    </Field>
                    <Field label="Cost (USD)">
                      <Input type="number" min="0" step="0.01" value={cost} onChange={(e) => setCost(e.target.value)} />
                    </Field>
                  </div>
                )}
                <div>
                  <Button type="submit" disabled={!next} loading={mutation.isPending}>
                    Update ticket
                  </Button>
                </div>
              </form>
            )}
          </div>
        )
      )}
    </Dialog>
  );
}
