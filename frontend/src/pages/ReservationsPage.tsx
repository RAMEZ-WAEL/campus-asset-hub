import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { reservations } from "../api/endpoints";
import type { Reservation, ReservationStatus } from "../api/types";
import { useSession } from "../auth/session";
import { IssueLoanDialog, RejectReservationDialog, ReserveDialog } from "../components/Workflows";
import { ReservationStatusBadge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/Dialog";
import { EmptyState, ErrorState, Spinner, errorMessage } from "../components/ui/Feedback";
import { Field, Select } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { DataTable, Pagination, type Column } from "../components/ui/Table";
import { useToast } from "../components/ui/Toast";
import { RESERVATION_STATUS_LABEL, formatDateTime } from "../lib/format";
import { useUrlFilters } from "../lib/hooks";

const PAGE_SIZE = 20;
const PICKUP_WINDOW_MS = 30 * 60_000; // matches the server's early-pickup grace

/** A reservation can be checked out from 30 minutes before it starts until it ends. */
export function isCurrent(r: Pick<Reservation, "starts_at" | "ends_at">, now = Date.now()): boolean {
  return new Date(r.starts_at).getTime() - PICKUP_WINDOW_MS <= now && now < new Date(r.ends_at).getTime();
}

export function ReservationsPage() {
  const { user, isStaffAnywhere, can } = useSession();
  const { values, page, set, setPage } = useUrlFilters(["view", "status"] as const);
  const view = isStaffAnywhere && values.view === "review" ? "review" : "mine";
  const [requestOpen, setRequestOpen] = useState(false);
  const [rejecting, setRejecting] = useState<Reservation | null>(null);
  const [cancelling, setCancelling] = useState<Reservation | null>(null);
  const [fulfilling, setFulfilling] = useState<Reservation | null>(null);
  const toast = useToast();
  const client = useQueryClient();

  const params = {
    mine: view === "mine" ? true : undefined,
    status: values.status || (view === "review" ? undefined : undefined),
    ordering: view === "review" ? "starts_at" : "-starts_at",
    page,
    page_size: PAGE_SIZE,
  };
  const list = useQuery({ queryKey: ["reservations", params], queryFn: () => reservations.list(params), placeholderData: keepPreviousData });

  const invalidate = () => ["reservations", "dashboard", "asset-schedule", "asset"].forEach((k) => client.invalidateQueries({ queryKey: [k] }));
  const approve = useMutation({
    mutationFn: (r: Reservation) => reservations.approve(r.id),
    onSuccess: (r) => {
      invalidate();
      toast(`Approved ${r.asset_detail.inventory_tag} for ${r.requester.display_name}.`);
    },
    onError: (err) => toast(errorMessage(err) ?? "Could not approve.", "error"),
  });
  const cancel = useMutation({
    mutationFn: (r: Reservation) => reservations.cancel(r.id),
    onSuccess: () => {
      invalidate();
      toast("Reservation cancelled.");
      setCancelling(null);
    },
  });

  const columns: Column<Reservation>[] = [
    {
      key: "asset",
      header: "Asset",
      cell: (r) => (
        <Link to={`/assets/${r.asset}`} className="block hover:underline">
          <span className="font-mono text-xs text-muted">{r.asset_detail.inventory_tag}</span>
          <span className="block font-medium">{r.asset_detail.name}</span>
        </Link>
      ),
    },
    ...(view === "review" ? [{ key: "who", header: "Requested by", cell: (r: Reservation) => r.requester.display_name }] : []),
    {
      key: "when",
      header: "When",
      cell: (r) => (
        <span className="tabular">
          {formatDateTime(r.starts_at)}
          <span className="block text-muted">→ {formatDateTime(r.ends_at)}</span>
        </span>
      ),
    },
    {
      key: "purpose",
      header: "Purpose",
      cell: (r) => (
        <span className="line-clamp-2 max-w-xs">
          {r.purpose}
          {r.status === "rejected" && r.rejection_reason && <span className="block text-xs text-red-800">Reason: {r.rejection_reason}</span>}
        </span>
      ),
      className: "hidden md:table-cell",
    },
    { key: "status", header: "Status", cell: (r) => <ReservationStatusBadge status={r.status} /> },
    {
      key: "actions",
      header: <span className="sr-only">Actions</span>,
      className: "text-right",
      cell: (r) => (
        <div className="flex justify-end gap-2">
          {r.can_review && (
            <>
              <Button size="sm" onClick={() => approve.mutate(r)} loading={approve.isPending && approve.variables?.id === r.id}>
                Approve
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setRejecting(r)}>
                Reject
              </Button>
            </>
          )}
          {r.status === "approved" && can(r.asset_detail.department_id, "staff") && isCurrent(r) && (
            <Button size="sm" variant="secondary" onClick={() => setFulfilling(r)}>
              Check out
            </Button>
          )}
          {r.can_cancel && (
            <Button size="sm" variant="ghost" onClick={() => setCancelling(r)}>
              Cancel
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Reservations"
        description={view === "review" ? "Requests for equipment in your departments." : "Your requests and bookings."}
        actions={<Button onClick={() => setRequestOpen(true)}>Request a reservation</Button>}
      />
      {isStaffAnywhere && (
        <div role="tablist" aria-label="Reservation views" className="mb-4 inline-flex rounded-lg border border-line bg-surface p-1">
          {(
            [
              ["mine", "My reservations"],
              ["review", "Department queue"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={view === key}
              onClick={() => set("view", key === "mine" ? "" : key)}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${view === key ? "bg-brand-700 text-white" : "text-muted hover:text-ink"}`}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      <Card padded={false}>
        <div className="flex flex-wrap items-end gap-3 border-b border-line p-4">
          <Field label="Status" className="w-48">
            <Select value={values.status} onChange={(e) => set("status", e.target.value)}>
              <option value="">All</option>
              {(Object.keys(RESERVATION_STATUS_LABEL) as ReservationStatus[]).map((s) => (
                <option key={s} value={s}>
                  {RESERVATION_STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        {list.isLoading ? (
          <Spinner label="Loading reservations" />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : list.data!.results.length === 0 ? (
          <EmptyState
            title={view === "review" ? "Nothing to review" : "You have no reservations"}
            action={view === "mine" ? <Button variant="secondary" onClick={() => setRequestOpen(true)}>Request one</Button> : undefined}
          >
            {view === "review" ? "New requests from your departments will appear here." : `Signed in as ${user?.display_name}.`}
          </EmptyState>
        ) : (
          <>
            <DataTable caption="Reservations" columns={columns} rows={list.data!.results} />
            <Pagination page={page} pageSize={PAGE_SIZE} count={list.data!.count} onPage={setPage} />
          </>
        )}
      </Card>
      {requestOpen && <ReserveDialog open onClose={() => setRequestOpen(false)} />}
      <RejectReservationDialog reservation={rejecting} onClose={() => setRejecting(null)} />
      {fulfilling && <IssueLoanDialog open reservation={fulfilling} onClose={() => setFulfilling(null)} />}
      <ConfirmDialog
        open={Boolean(cancelling)}
        onClose={() => setCancelling(null)}
        title="Cancel reservation"
        confirmLabel="Cancel reservation"
        tone="danger"
        pending={cancel.isPending}
        error={cancel.error ? errorMessage(cancel.error) : null}
        onConfirm={() => cancelling && cancel.mutate(cancelling)}
        message={cancelling ? `Release ${cancelling.asset_detail.inventory_tag} for ${formatDateTime(cancelling.starts_at)}?` : ""}
      />
    </>
  );
}
