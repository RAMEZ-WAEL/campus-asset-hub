import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router";

import { assets, categories, departments } from "../api/endpoints";
import type { Asset, AssetInput } from "../api/types";
import { useDepartments } from "../auth/session";
import { UserPicker } from "../components/Pickers";
import { Button, ButtonLink } from "../components/ui/Button";
import { ErrorState, Spinner, errorMessage, fieldError } from "../components/ui/Feedback";
import { Checkbox, Field, FormError, Input, Select, Textarea } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { useToast } from "../components/ui/Toast";

const EMPTY: Required<Omit<AssetInput, "custodian" | "category" | "department">> & {
  custodian: number | null;
  category: number | "";
  department: number | "";
} = {
  inventory_tag: "",
  name: "",
  description: "",
  category: "",
  manufacturer: "",
  model_number: "",
  serial_number: "",
  department: "",
  building: "",
  room: "",
  purchase_date: "",
  purchase_cost: "",
  warranty_expires: "",
  custodian: null,
  is_loanable: true,
  notes: "",
};

const FIELDS = Object.keys(EMPTY);

function toForm(asset: Asset): typeof EMPTY {
  const stored = asset as unknown as Record<string, unknown>;
  return Object.fromEntries(Object.entries(EMPTY).map(([key, blank]) => [key, stored[key] ?? blank])) as typeof EMPTY;
}

export function AssetFormPage() {
  const { id } = useParams();
  const editing = Boolean(id);
  const navigate = useNavigate();
  const toast = useToast();
  const client = useQueryClient();
  const allowed = useDepartments("staff");
  const [form, setForm] = useState(EMPTY);

  const existing = useQuery({ queryKey: ["asset", Number(id)], queryFn: () => assets.get(Number(id)), enabled: editing });
  const cats = useQuery({ queryKey: ["categories"], queryFn: categories.list });
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => departments.list() });

  // Fill the form once. A background refresh must not overwrite what is being typed.
  const [original, setOriginal] = useState<typeof EMPTY | null>(null);
  if (existing.data && !original) {
    const loaded = toForm(existing.data);
    setOriginal(loaded);
    setForm(loaded);
  }
  if (!editing && form.department === "" && allowed.length === 1) setForm({ ...form, department: allowed[0]!.id });

  const mutation = useMutation({
    mutationFn: () => {
      const body: AssetInput = {
        ...form,
        category: form.category || null,
        department: form.department || null,
        purchase_date: form.purchase_date || null,
        purchase_cost: form.purchase_cost === "" ? null : form.purchase_cost,
        warranty_expires: form.warranty_expires || null,
      };
      if (!editing) return assets.create(body);
      // Send only what this person changed, so two people editing different
      // fields of the same asset do not undo each other's work.
      const changed = Object.fromEntries(
        Object.entries(body).filter(([key]) => form[key as keyof typeof form] !== original?.[key as keyof typeof form]),
      );
      return assets.update(Number(id), changed);
    },
    onSuccess: (asset) => {
      client.invalidateQueries({ queryKey: ["assets"] });
      client.invalidateQueries({ queryKey: ["asset", asset.id] });
      client.invalidateQueries({ queryKey: ["dashboard"] });
      toast(editing ? "Asset updated." : `${asset.inventory_tag} added to inventory.`);
      navigate(`/assets/${asset.id}`);
    },
  });

  if (editing && existing.isLoading) return <Spinner />;
  if (editing && existing.isError) return <ErrorState error={existing.error} />;

  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((f) => ({ ...f, [key]: value }));
  const err = (field: string) => fieldError(mutation.error, field);
  const banner = mutation.error && !FIELDS.some((f) => err(f)) ? errorMessage(mutation.error) : null;
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };

  return (
    <>
      <PageHeader title={editing ? `Edit ${existing.data?.inventory_tag ?? "asset"}` : "Add asset"} description="Fields marked * are required." />
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
        <FormError message={banner} />
        <Card title="Identification">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Inventory tag" required error={err("inventory_tag")} hint="Stored in upper case, e.g. IT-LAP-042">
              <Input value={form.inventory_tag ?? ""} onChange={(e) => set("inventory_tag", e.target.value)} maxLength={40} />
            </Field>
            <Field label="Name" required error={err("name")} className="lg:col-span-2">
              <Input value={form.name ?? ""} onChange={(e) => set("name", e.target.value)} maxLength={160} />
            </Field>
            <Field label="Category" required error={err("category")}>
              <Select value={form.category} onChange={(e) => set("category", e.target.value ? Number(e.target.value) : "")}>
                <option value="">Choose…</option>
                {cats.data?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Manufacturer" error={err("manufacturer")}>
              <Input value={form.manufacturer ?? ""} onChange={(e) => set("manufacturer", e.target.value)} />
            </Field>
            <Field label="Model" error={err("model_number")}>
              <Input value={form.model_number ?? ""} onChange={(e) => set("model_number", e.target.value)} />
            </Field>
            <Field label="Serial number" error={err("serial_number")} hint="Must be unique when provided.">
              <Input value={form.serial_number ?? ""} onChange={(e) => set("serial_number", e.target.value)} />
            </Field>
            <Field label="Description" className="sm:col-span-2" error={err("description")}>
              <Textarea value={form.description ?? ""} onChange={(e) => set("description", e.target.value)} />
            </Field>
          </div>
        </Card>
        <Card title="Ownership and location">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Department" required error={err("department")} hint={editing ? "Moving departments requires manager rights in both." : undefined}>
              <Select value={form.department} onChange={(e) => set("department", e.target.value ? Number(e.target.value) : "")}>
                <option value="">Choose…</option>
                {(editing ? depts.data?.results ?? [] : allowed).map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Building" error={err("building")}>
              <Input value={form.building ?? ""} onChange={(e) => set("building", e.target.value)} />
            </Field>
            <Field label="Room" error={err("room")}>
              <Input value={form.room ?? ""} onChange={(e) => set("room", e.target.value)} />
            </Field>
            <div className="sm:col-span-2">
              <UserPicker label="Custodian" value={form.custodian} onChange={(v) => set("custodian", v)} current={existing.data?.custodian_detail} department={form.department || undefined} error={err("custodian")} />
            </div>
            <div className="flex items-end pb-2">
              <Checkbox label="Borrowers may reserve and borrow it" checked={Boolean(form.is_loanable)} onChange={(e) => set("is_loanable", e.target.checked)} />
            </div>
          </div>
        </Card>
        <Card title="Purchase and warranty">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Purchase date" error={err("purchase_date")}>
              <Input type="date" value={form.purchase_date ?? ""} onChange={(e) => set("purchase_date", e.target.value)} />
            </Field>
            <Field label="Purchase cost (USD)" error={err("purchase_cost")}>
              <Input type="number" min="0" step="0.01" inputMode="decimal" value={form.purchase_cost ?? ""} onChange={(e) => set("purchase_cost", e.target.value)} />
            </Field>
            <Field label="Warranty expires" error={err("warranty_expires")}>
              <Input type="date" value={form.warranty_expires ?? ""} onChange={(e) => set("warranty_expires", e.target.value)} />
            </Field>
            <Field label="Internal notes" className="sm:col-span-3" error={err("notes")}>
              <Textarea value={form.notes ?? ""} onChange={(e) => set("notes", e.target.value)} />
            </Field>
          </div>
        </Card>
        <div className="flex justify-end gap-2">
          <ButtonLink variant="secondary" to={editing ? `/assets/${id}` : "/assets"}>
            Cancel
          </ButtonLink>
          <Button type="submit" loading={mutation.isPending}>
            {editing ? "Save changes" : "Add asset"}
          </Button>
        </div>
      </form>
    </>
  );
}
