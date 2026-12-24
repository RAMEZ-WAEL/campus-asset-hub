/**
 * Dialogs for the core workflows. Each one owns its form state and mutation,
 * shows server-side field errors, and invalidates the queries it affects.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { loans, maintenance, reservations } from "../api/endpoints";
import type { Asset, Condition, Loan, Priority, Reservation } from "../api/types";
import { useSession } from "../auth/session";
import { formatDateTime, hoursFromNow, localInputToIso, toLocalInput } from "../lib/format";
import { AssetPicker, UserPicker } from "./Pickers";
import { Button } from "./ui/Button";
import { ConfirmDialog, Dialog } from "./ui/Dialog";
import { errorMessage, fieldError } from "./ui/Feedback";
import { Checkbox, Field, FormError, Input, Select, Textarea } from "./ui/Form";
import { useToast } from "./ui/Toast";

const INVALIDATE = ["assets", "asset", "reservations", "loans", "maintenance", "dashboard", "asset-schedule", "asset-history"];

function useInvalidate() {
  const client = useQueryClient();
  return () => INVALIDATE.forEach((key) => client.invalidateQueries({ queryKey: [key] }));
}

/** Server errors without a field go to the banner; field errors show next to inputs. */
function bannerError(error: unknown, fields: string[]): string | null {
  if (!error) return null;
  return fields.some((f) => fieldError(error, f)) ? null : errorMessage(error);
}

function FormFooter({ onClose, pending, label, formId }: { onClose: () => void; pending: boolean; label: string; formId: string }) {
  return (
    <>
      <Button variant="secondary" onClick={onClose} disabled={pending}>
        Cancel
      </Button>
      <Button type="submit" form={formId} loading={pending}>
        {label}
      </Button>
    </>
  );
}

export function ReserveDialog({ asset, open, onClose }: { asset?: Asset | null; open: boolean; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const [assetId, setAssetId] = useState<number | null>(asset?.id ?? null);
  const [start, setStart] = useState(toLocalInput(hoursFromNow(24)));
  const [end, setEnd] = useState(toLocalInput(hoursFromNow(26)));
  const [purpose, setPurpose] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      reservations.create({ asset: assetId, starts_at: localInputToIso(start), ends_at: localInputToIso(end), purpose }),
    onSuccess: () => {
      invalidate();
      toast("Reservation requested. Staff will review it.");
      setPurpose("");
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };
  const fields = ["asset", "starts_at", "ends_at", "purpose"];
  return (
    <Dialog open={open} onClose={onClose} title={asset ? `Reserve ${asset.inventory_tag}` : "Request a reservation"} footer={<FormFooter onClose={onClose} pending={mutation.isPending} label="Request reservation" formId="reserve-form" />}>
      <form id="reserve-form" onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <FormError message={bannerError(mutation.error, fields)} />
        {asset ? (
          <p className="text-sm text-muted">
            {asset.name} · {asset.department_detail.name}
          </p>
        ) : (
          <AssetPicker label="Asset" value={assetId} onChange={setAssetId} required error={fieldError(mutation.error, "asset")} filters={{ status: "in_service", is_loanable: true }} />
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Starts" required error={fieldError(mutation.error, "starts_at")}>
            <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
          </Field>
          <Field label="Ends" required error={fieldError(mutation.error, "ends_at")} hint="The asset is free again at this time.">
            <Input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} />
          </Field>
        </div>
        <Field label="Purpose" required error={fieldError(mutation.error, "purpose")}>
          <Textarea value={purpose} onChange={(e) => setPurpose(e.target.value)} placeholder="e.g. Recording a guest lecture in Room A-201" maxLength={500} />
        </Field>
      </form>
    </Dialog>
  );
}

export function IssueLoanDialog({ asset, open, onClose, reservation }: { asset?: Asset | null; open: boolean; onClose: () => void; reservation?: Reservation | null }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const [assetId, setAssetId] = useState<number | null>(asset?.id ?? reservation?.asset ?? null);
  const [borrower, setBorrower] = useState<number | null>(reservation?.requester.id ?? null);
  const [due, setDue] = useState(toLocalInput(reservation ? new Date(reservation.ends_at) : hoursFromNow(72)));
  const [condition, setCondition] = useState<Condition>("good");
  const [notes, setNotes] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      loans.issue({
        asset: assetId,
        borrower,
        due_at: localInputToIso(due),
        checkout_condition: condition,
        checkout_notes: notes,
        reservation: reservation?.id ?? null,
      }),
    onSuccess: (loan) => {
      invalidate();
      toast(`${loan.asset_detail.inventory_tag} issued to ${loan.borrower_detail.display_name}.`);
      onClose();
    },
  });
  const department = asset?.department ?? reservation?.asset_detail.department_id;
  const fields = ["asset", "borrower", "due_at", "reservation"];
  return (
    <Dialog open={open} onClose={onClose} size="lg" title={asset ? `Issue ${asset.inventory_tag}` : "Issue a loan"} footer={<FormFooter onClose={onClose} pending={mutation.isPending} label="Issue loan" formId="issue-form" />}>
      <form id="issue-form" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }} className="flex flex-col gap-4" noValidate>
        <FormError message={bannerError(mutation.error, fields)} />
        {asset || reservation ? (
          <p className="text-sm text-muted">
            {asset ? `${asset.inventory_tag} · ${asset.name}` : `${reservation!.asset_detail.inventory_tag} · ${reservation!.asset_detail.name}`}
            {reservation && ` — fulfils reservation by ${reservation.requester.display_name}`}
          </p>
        ) : (
          <AssetPicker label="Asset" value={assetId} onChange={setAssetId} required error={fieldError(mutation.error, "asset")} filters={{ available: true }} />
        )}
        {reservation ? null : (
          <UserPicker label="Borrower" value={borrower} onChange={setBorrower} required department={department} error={fieldError(mutation.error, "borrower")} />
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Due back" required error={fieldError(mutation.error, "due_at")}>
            <Input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
          </Field>
          <Field label="Condition at check-out">
            <Select value={condition} onChange={(e) => setCondition(e.target.value as Condition)}>
              <option value="excellent">Excellent</option>
              <option value="good">Good</option>
              <option value="fair">Fair</option>
              <option value="damaged">Damaged</option>
            </Select>
          </Field>
        </div>
        <Field label="Notes" hint="Accessories, visible wear, anything the next person should know.">
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}

export function ReturnLoanDialog({ loan, onClose }: { loan: Loan | null; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const [condition, setCondition] = useState<Condition>("good");
  const [notes, setNotes] = useState("");
  const mutation = useMutation({
    mutationFn: () => loans.returnLoan(loan!.id, condition, notes),
    onSuccess: (l) => {
      invalidate();
      toast(condition === "damaged" ? `${l.asset_detail.inventory_tag} returned; a maintenance ticket was opened.` : `${l.asset_detail.inventory_tag} checked in.`);
      onClose();
    },
  });
  return (
    <Dialog open={Boolean(loan)} onClose={onClose} title={`Check in ${loan?.asset_detail.inventory_tag ?? ""}`} footer={<FormFooter onClose={onClose} pending={mutation.isPending} label="Confirm return" formId="return-form" />}>
      <form id="return-form" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }} className="flex flex-col gap-4" noValidate>
        <FormError message={errorMessage(mutation.error)} />
        {loan && (
          <p className="text-sm text-muted">
            Borrowed by {loan.borrower_detail.display_name}, due {formatDateTime(loan.due_at)}
            {loan.is_overdue && <strong className="text-red-700"> (overdue)</strong>}.
          </p>
        )}
        <Field label="Condition on return" required>
          <Select value={condition} onChange={(e) => setCondition(e.target.value as Condition)}>
            <option value="excellent">Excellent</option>
            <option value="good">Good</option>
            <option value="fair">Fair</option>
            <option value="damaged">Damaged — opens a maintenance ticket</option>
          </Select>
        </Field>
        <Field label="Return notes">
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}

export function ExtendLoanDialog({ loan, onClose }: { loan: Loan | null; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  // Three days after the current due date, or from now when that has already passed.
  const [due, setDue] = useState(() => {
    const later = loan ? new Date(new Date(loan.due_at).getTime() + 72 * 3_600_000) : new Date(0);
    const fromNow = hoursFromNow(72);
    return toLocalInput(later > fromNow ? later : fromNow);
  });
  const [reason, setReason] = useState("");
  const mutation = useMutation({
    mutationFn: () => loans.extend(loan!.id, localInputToIso(due), reason),
    onSuccess: () => {
      invalidate();
      toast("Due date extended.");
      onClose();
    },
  });
  return (
    <Dialog open={Boolean(loan)} onClose={onClose} title="Extend loan" footer={<FormFooter onClose={onClose} pending={mutation.isPending} label="Extend" formId="extend-form" />}>
      <form id="extend-form" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }} className="flex flex-col gap-4" noValidate>
        <FormError message={bannerError(mutation.error, ["due_at"])} />
        {loan && (
          <p className="text-sm text-muted">
            {loan.asset_detail.inventory_tag}, borrowed by {loan.borrower_detail.display_name}. Currently due {formatDateTime(loan.due_at)}.
          </p>
        )}
        <Field label="New due date" required error={fieldError(mutation.error, "due_at")}>
          <Input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
        <Field label="Reason">
          <Input value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}

export function MarkLostDialog({ loan, onClose }: { loan: Loan | null; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const [notes, setNotes] = useState("");
  const mutation = useMutation({
    mutationFn: () => loans.markLost(loan!.id, notes),
    onSuccess: () => {
      invalidate();
      toast("Loan closed as lost.");
      onClose();
    },
  });
  return (
    <ConfirmDialog
      open={Boolean(loan)}
      onClose={onClose}
      title="Mark as lost"
      tone="danger"
      confirmLabel="Mark lost"
      pending={mutation.isPending}
      error={mutation.error ? errorMessage(mutation.error) : null}
      onConfirm={() => mutation.mutate()}
      message={`This closes the loan and sets ${loan?.asset_detail.inventory_tag ?? "the asset"} to Lost. Future reservations for it are cancelled.`}
    >
      <Field label="What happened?" required>
        <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
    </ConfirmDialog>
  );
}

export function RejectReservationDialog({ reservation, onClose }: { reservation: Reservation | null; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const [reason, setReason] = useState("");
  const mutation = useMutation({
    mutationFn: () => reservations.reject(reservation!.id, reason),
    onSuccess: () => {
      invalidate();
      toast("Reservation rejected.");
      setReason("");
      onClose();
    },
  });
  return (
    <ConfirmDialog
      open={Boolean(reservation)}
      onClose={onClose}
      title="Reject reservation"
      tone="danger"
      confirmLabel="Reject"
      pending={mutation.isPending}
      error={mutation.error ? errorMessage(mutation.error) : null}
      onConfirm={() => mutation.mutate()}
      message={reservation ? `${reservation.requester.display_name} requested ${reservation.asset_detail.inventory_tag} for ${formatDateTime(reservation.starts_at)} – ${formatDateTime(reservation.ends_at)}.` : ""}
    >
      <Field label="Reason (shown to the requester)" required>
        <Textarea value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </ConfirmDialog>
  );
}

export function NewTicketDialog({ asset, open, onClose }: { asset?: Asset | null; open: boolean; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const { can, isStaffAnywhere } = useSession();
  const [assetId, setAssetId] = useState<number | null>(asset?.id ?? null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState<Priority>("medium");
  const [offline, setOffline] = useState(true);
  const [assignee, setAssignee] = useState<number | null>(null);
  const isStaff = asset ? can(asset.department, "staff") : isStaffAnywhere;
  const mutation = useMutation({
    mutationFn: () =>
      maintenance.create({
        asset: assetId,
        title,
        description,
        priority,
        takes_asset_out_of_service: isStaff && offline,
        assignee: isStaff ? assignee : null,
      }),
    onSuccess: (ticket) => {
      invalidate();
      toast(`Ticket MT-${ticket.id} opened.`);
      setTitle("");
      setDescription("");
      onClose();
    },
  });
  const fields = ["asset", "title", "assignee", "takes_asset_out_of_service"];
  return (
    <Dialog open={open} onClose={onClose} size="lg" title={isStaff ? "New maintenance ticket" : "Report a problem"} footer={<FormFooter onClose={onClose} pending={mutation.isPending} label={isStaff ? "Open ticket" : "Send report"} formId="ticket-form" />}>
      <form id="ticket-form" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }} className="flex flex-col gap-4" noValidate>
        <FormError message={bannerError(mutation.error, fields)} />
        {asset ? (
          <p className="text-sm text-muted">
            {asset.inventory_tag} · {asset.name}
          </p>
        ) : (
          <AssetPicker label="Asset" value={assetId} onChange={setAssetId} required error={fieldError(mutation.error, "asset")} />
        )}
        <Field label="Title" required error={fieldError(mutation.error, "title")}>
          <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} />
        </Field>
        <Field label="Description">
          <Textarea value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field label="Priority">
          <Select value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </Select>
        </Field>
        {isStaff && (
          <>
            <Checkbox label="Take the asset out of service while this ticket is open" checked={offline} onChange={(e) => setOffline(e.target.checked)} />
            {fieldError(mutation.error, "takes_asset_out_of_service") && (
              <p className="text-xs font-medium text-red-700">{fieldError(mutation.error, "takes_asset_out_of_service")}</p>
            )}
            <UserPicker label="Assignee" value={assignee} onChange={setAssignee} department={asset?.department} error={fieldError(mutation.error, "assignee")} />
          </>
        )}
      </form>
    </Dialog>
  );
}
