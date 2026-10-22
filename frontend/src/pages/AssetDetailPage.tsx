import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";

import { assets, loans, maintenance, reservations } from "../api/endpoints";
import type { AssetStatus } from "../api/types";
import { useSession } from "../auth/session";
import { ActivityList } from "../components/ActivityList";
import { IssueLoanDialog, NewTicketDialog, ReserveDialog } from "../components/Workflows";
import {
  AssetStatusBadge,
  AvailabilityBadge,
  LoanStatusBadge,
  MaintenanceStatusBadge,
  PriorityBadge,
  ReservationStatusBadge,
} from "../components/ui/Badge";
import { Button, ButtonLink } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/Dialog";
import { EmptyState, ErrorState, Spinner, errorMessage } from "../components/ui/Feedback";
import { Field, Select, Textarea } from "../components/ui/Form";
import { Card, DescriptionList, PageHeader } from "../components/ui/Layout";
import { useToast } from "../components/ui/Toast";
import { ASSET_STATUS_LABEL, LIFECYCLE_TRANSITIONS, formatDate, formatDateTime, formatMoney } from "../lib/format";

type Tab = "loans" | "reservations" | "maintenance" | "history";

export function AssetDetailPage() {
  const id = Number(useParams().id);
  const { can } = useSession();
  const [dialog, setDialog] = useState<"reserve" | "loan" | "ticket" | "lifecycle" | null>(null);
  const [tab, setTab] = useState<Tab>("loans");
  const query = useQuery({ queryKey: ["asset", id], queryFn: () => assets.get(id) });
  const schedule = useQuery({ queryKey: ["asset-schedule", id], queryFn: () => assets.schedule(id), enabled: query.isSuccess });

  if (query.isLoading) return <Spinner label="Loading asset" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const asset = query.data!;
  const isStaff = can(asset.department, "staff");
  const isManager = can(asset.department, "manager");
  const reservable = asset.status === "in_service" && asset.is_loanable;
  const tabs: Array<[Tab, string]> = [
    ["loans", "Loans"],
    ["reservations", "Reservations"],
    ["maintenance", "Maintenance"],
    ...(isStaff ? ([["history", "History"]] as Array<[Tab, string]>) : []),
  ];

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-2 text-sm text-muted">
        <Link to="/assets" className="hover:underline">
          Inventory
        </Link>{" "}
        / <span className="font-mono">{asset.inventory_tag}</span>
      </nav>
      <PageHeader
        title={asset.name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono">{asset.inventory_tag}</span>
            <AssetStatusBadge status={asset.status} />
            <AvailabilityBadge available={asset.is_available} onLoan={asset.has_active_loan} />
            {!asset.is_loanable && <span className="text-xs">Not lendable</span>}
          </span>
        }
        actions={
          <>
            {reservable && (
              <Button variant="secondary" onClick={() => setDialog("reserve")}>
                Reserve
              </Button>
            )}
            {isStaff && asset.is_available && <Button onClick={() => setDialog("loan")}>Issue loan</Button>}
            {!["retired", "disposed"].includes(asset.status) && (
              <Button variant="secondary" onClick={() => setDialog("ticket")}>
                {isStaff ? "New ticket" : "Report a problem"}
              </Button>
            )}
            {isStaff && (
              <ButtonLink variant="secondary" to={`/assets/${asset.id}/edit`}>
                Edit
              </ButtonLink>
            )}
            {isManager && LIFECYCLE_TRANSITIONS[asset.status].length > 0 && (
              <Button variant="ghost" onClick={() => setDialog("lifecycle")}>
                Change status…
              </Button>
            )}
          </>
        }
      />

      <div className="grid gap-6 lg:grid-cols-[1.6fr_1fr]">
        <Card title="Details">
          <DescriptionList
            items={[
              ["Category", asset.category_name],
              ["Department", asset.department_detail.name],
              ["Manufacturer", asset.manufacturer],
              ["Model", asset.model_number],
              ...(isStaff ? ([["Serial number", asset.serial_number]] as Array<[string, string | undefined]>) : []),
              ["Location", [asset.building, asset.room].filter(Boolean).join(", ")],
              ...(isStaff
                ? ([
                    ["Custodian", asset.custodian_detail?.display_name],
                    ["Purchased", formatDate(asset.purchase_date)],
                    ["Purchase cost", formatMoney(asset.purchase_cost)],
                  ] as Array<[string, string | undefined]>)
                : []),
              ["Warranty expires", formatDate(asset.warranty_expires)],
              ["Status since", formatDateTime(asset.status_changed_at)],
              ["Description", asset.description],
              ...(isStaff ? ([["Internal notes", asset.notes]] as Array<[string, string | undefined]>) : []),
            ]}
          />
        </Card>
        <Card title="Upcoming schedule" padded={false}>
          {schedule.isLoading ? (
            <Spinner />
          ) : schedule.data?.busy.length ? (
            <ul className="divide-y divide-line">
              {schedule.data.busy.map((b) => (
                <li key={`${b.kind}-${b.id}`} className="px-5 py-3 text-sm">
                  <p className="font-medium">
                    {b.kind === "loan" ? "On loan" : b.status === "approved" ? "Reserved" : "Requested"}
                  </p>
                  <p className="text-muted tabular">
                    {formatDateTime(b.starts_at)} → {formatDateTime(b.ends_at)}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 py-8 text-center text-sm text-muted">Nothing booked. The asset is free.</p>
          )}
        </Card>
      </div>

      <Card className="mt-6" padded={false}>
        <div role="tablist" aria-label="Asset records" className="flex gap-1 overflow-x-auto border-b border-line px-3">
          {tabs.map(([key, label]) => (
            <button
              key={key}
              role="tab"
              type="button"
              aria-selected={tab === key}
              aria-controls={`panel-${key}`}
              id={`tab-${key}`}
              onClick={() => setTab(key)}
              className={`border-b-2 px-3 py-3 text-sm font-medium ${tab === key ? "border-brand-700 text-brand-700" : "border-transparent text-muted hover:text-ink"}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
          {tab === "loans" && <AssetLoans assetId={id} />}
          {tab === "reservations" && <AssetReservations assetId={id} />}
          {tab === "maintenance" && <AssetTickets assetId={id} />}
          {tab === "history" && <AssetHistory assetId={id} />}
        </div>
      </Card>

      <ReserveDialog asset={asset} open={dialog === "reserve"} onClose={() => setDialog(null)} />
      {dialog === "loan" && <IssueLoanDialog asset={asset} open onClose={() => setDialog(null)} />}
      {dialog === "ticket" && <NewTicketDialog asset={asset} open onClose={() => setDialog(null)} />}
      {dialog === "lifecycle" && <LifecycleDialog assetId={asset.id} status={asset.status} onClose={() => setDialog(null)} />}
    </>
  );
}

function LifecycleDialog({ assetId, status, onClose }: { assetId: number; status: AssetStatus; onClose: () => void }) {
  const options = LIFECYCLE_TRANSITIONS[status];
  const [next, setNext] = useState<AssetStatus>(options[0]!);
  const [reason, setReason] = useState("");
  const client = useQueryClient();
  const toast = useToast();
  const mutation = useMutation({
    mutationFn: () => assets.lifecycle(assetId, next, reason),
    onSuccess: () => {
      ["asset", "assets", "dashboard", "reservations", "asset-schedule", "asset-history"].forEach((k) => client.invalidateQueries({ queryKey: [k] }));
      toast(`Status changed to ${ASSET_STATUS_LABEL[next]}.`);
      onClose();
    },
  });
  return (
    <ConfirmDialog
      open
      onClose={onClose}
      title="Change asset status"
      confirmLabel="Change status"
      tone={next === "disposed" || next === "lost" ? "danger" : "primary"}
      pending={mutation.isPending}
      error={mutation.error ? errorMessage(mutation.error) : null}
      onConfirm={() => mutation.mutate()}
      message="Leaving service cancels this asset's future reservations. Disposal is permanent."
    >
      <Field label="New status">
        <Select value={next} onChange={(e) => setNext(e.target.value as AssetStatus)}>
          {options.map((s) => (
            <option key={s} value={s}>
              {ASSET_STATUS_LABEL[s]}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Reason" required={next === "retired" || next === "disposed"}>
        <Textarea value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ConfirmDialog>
  );
}

function Rows({ children, empty }: { children: ReactNode[]; empty: string }) {
  if (!children.length) return <EmptyState title={empty} />;
  return <ul className="divide-y divide-line">{children}</ul>;
}

function AssetLoans({ assetId }: { assetId: number }) {
  const q = useQuery({ queryKey: ["loans", { asset: assetId }], queryFn: () => loans.list({ asset: assetId, page_size: 50 }) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  return (
    <Rows empty="No loans recorded">
      {q.data!.results.map((l) => (
        <li key={l.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm">
          <span>
            <span className="font-medium">{l.borrower_detail.display_name}</span>
            <span className="text-muted"> · {formatDateTime(l.issued_at)} → due {formatDateTime(l.due_at)}</span>
          </span>
          <LoanStatusBadge status={l.status} overdue={l.is_overdue} />
        </li>
      ))}
    </Rows>
  );
}

function AssetReservations({ assetId }: { assetId: number }) {
  const q = useQuery({ queryKey: ["reservations", { asset: assetId }], queryFn: () => reservations.list({ asset: assetId, page_size: 50 }) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  return (
    <Rows empty="No reservations you can see">
      {q.data!.results.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm">
          <span>
            <span className="font-medium">{r.requester.display_name}</span>
            <span className="text-muted">
              {" "}
              · {formatDateTime(r.starts_at)} → {formatDateTime(r.ends_at)} · {r.purpose}
            </span>
          </span>
          <ReservationStatusBadge status={r.status} />
        </li>
      ))}
    </Rows>
  );
}

function AssetTickets({ assetId }: { assetId: number }) {
  const q = useQuery({ queryKey: ["maintenance", { asset: assetId }], queryFn: () => maintenance.list({ asset: assetId, page_size: 50 }) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  return (
    <Rows empty="No maintenance tickets you can see">
      {q.data!.results.map((t) => (
        <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm">
          <Link to={`/maintenance?ticket=${t.id}`} className="font-medium hover:underline">
            MT-{t.id} {t.title}
          </Link>
          <span className="flex gap-2">
            <PriorityBadge priority={t.priority} />
            <MaintenanceStatusBadge status={t.status} />
          </span>
        </li>
      ))}
    </Rows>
  );
}

function AssetHistory({ assetId }: { assetId: number }) {
  const q = useQuery({ queryKey: ["asset-history", assetId], queryFn: () => assets.history(assetId, { page_size: 50 }) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  return q.data!.results.length ? <ActivityList events={q.data!.results} /> : <EmptyState title="No history yet" />;
}
