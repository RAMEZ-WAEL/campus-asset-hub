import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { categories, departments, memberships, users } from "../api/endpoints";
import type { AdminUser, Department, Membership, Role } from "../api/types";
import { ApiError } from "../api/client";
import { useDepartments, useSession } from "../auth/session";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog, Dialog } from "../components/ui/Dialog";
import { EmptyState, ErrorState, Spinner, errorMessage, fieldError } from "../components/ui/Feedback";
import { Checkbox, Field, FormError, Input, Select } from "../components/ui/Form";
import { Card, PageHeader } from "../components/ui/Layout";
import { DataTable, Pagination, type Column } from "../components/ui/Table";
import { Tabs } from "../components/ui/Tabs";
import { useToast } from "../components/ui/Toast";
import { formatDateTime } from "../lib/format";
import { useDebounced, usePageFallback, useUrlFilters } from "../lib/hooks";

const ROLE_LABEL: Record<Role, string> = { borrower: "Borrower", staff: "Staff", manager: "Manager" };

type Section = "members" | "users" | "departments";

export function AdminPage() {
  const { isAdmin, isManagerAnywhere } = useSession();
  const { values, set } = useUrlFilters(["tab"] as const);
  if (!isManagerAnywhere) return <ErrorState error={new ApiError(403, "This area is for department managers.")} />;
  const tabs: Array<readonly [Section, string]> = [
    ["members", "Department members"],
    ...(isAdmin ? ([["users", "User accounts"], ["departments", "Departments & categories"]] as const) : []),
  ];
  const tab = tabs.find(([key]) => key === values.tab)?.[0] ?? "members";
  return (
    <>
      <PageHeader title="Administration" description={isAdmin ? "Accounts, departments and memberships." : "Manage who belongs to your departments."} />
      <Tabs label="Administration sections" tabs={tabs} value={tab} onChange={(key) => set("tab", key === "members" ? "" : key)}>
        {tab === "members" && <MembersPanel />}
        {tab === "users" && isAdmin && <UsersPanel />}
        {tab === "departments" && isAdmin && <DepartmentsPanel />}
      </Tabs>
    </>
  );
}

function MembersPanel() {
  const { isAdmin, user } = useSession();
  const depts = useQuery({ queryKey: ["departments"], queryFn: () => departments.list() });
  const manageable = useDepartments("manager");
  const [dept, setDept] = useState<number | "">("");
  const active = dept || manageable[0]?.id || "";
  const [page, setPage] = useState(1);
  const list = useQuery({
    queryKey: ["memberships", active, page],
    queryFn: () => memberships.list({ department: active, page, page_size: 25, ordering: "user__username" }),
    enabled: Boolean(active),
  });
  const steppingBack = usePageFallback(list.error, page, setPage);
  const client = useQueryClient();
  const toast = useToast();
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>("borrower");
  const [removing, setRemoving] = useState<Membership | null>(null);
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["memberships"] });
    client.invalidateQueries({ queryKey: ["departments"] });
  };
  const add = useMutation({
    mutationFn: () => memberships.create({ username, department: Number(active), role }),
    onSuccess: (m) => {
      refresh();
      setUsername("");
      toast(`${m.user.display_name} added as ${ROLE_LABEL[m.role].toLowerCase()}.`);
    },
  });
  const change = useMutation({
    mutationFn: ({ id, role }: { id: number; role: Role }) => memberships.update(id, role),
    onSuccess: () => {
      refresh();
      toast("Role updated.");
    },
    onError: (e) => toast(errorMessage(e) ?? "Could not change role.", "error"),
  });
  const remove = useMutation({
    mutationFn: (id: number) => memberships.remove(id),
    onSuccess: () => {
      refresh();
      setRemoving(null);
      toast("Member removed.");
    },
  });
  const roles: Role[] = isAdmin ? ["borrower", "staff", "manager"] : ["borrower", "staff"];
  const editable = (m: Membership) => isAdmin || (m.role !== "manager" && m.user.id !== user?.id);

  const columns: Column<Membership>[] = [
    { key: "name", header: "Person", cell: (m) => (<span>{m.user.display_name}<span className="block text-xs text-muted">{m.user.username} · {m.user.email}</span></span>) },
    {
      key: "role",
      header: "Role",
      cell: (m) =>
        editable(m) ? (
          <select aria-label={`Role for ${m.user.display_name}`} className="rounded border border-line-strong bg-surface px-2 py-1 text-sm" value={m.role} onChange={(e) => change.mutate({ id: m.id, role: e.target.value as Role })}>
            {roles.map((r) => (<option key={r} value={r}>{ROLE_LABEL[r]}</option>))}
          </select>
        ) : (
          <Badge tone="violet">{ROLE_LABEL[m.role]}</Badge>
        ),
    },
    { key: "since", header: "Member since", cell: (m) => formatDateTime(m.created_at), className: "hidden md:table-cell" },
    { key: "x", header: <span className="sr-only">Actions</span>, className: "text-right", cell: (m) => (editable(m) ? <Button size="sm" variant="ghost" onClick={() => setRemoving(m)}>Remove</Button> : null) },
  ];

  if (depts.isLoading) return <Spinner />;
  if (!manageable.length) return <EmptyState title="No departments to manage" />;
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
      <Card padded={false}>
        <div className="border-b border-line p-4">
          <Field label="Department" className="max-w-xs">
            <Select value={active} onChange={(e) => { setDept(Number(e.target.value)); setPage(1); }}>
              {manageable.map((d) => (<option key={d.id} value={d.id}>{d.name}</option>))}
            </Select>
          </Field>
        </div>
        {list.isLoading || steppingBack ? <Spinner /> : list.isError ? <ErrorState error={list.error} /> : list.data!.results.length ? (
          <>
            <DataTable caption="Members" columns={columns} rows={list.data!.results} />
            <Pagination page={page} pageSize={25} count={list.data!.count} onPage={setPage} />
          </>
        ) : <EmptyState title="No members yet" />}
      </Card>
      <Card title="Add a member">
        <form className="flex flex-col gap-4" onSubmit={(e: FormEvent) => { e.preventDefault(); add.mutate(); }} noValidate>
          <FormError message={add.error && !fieldError(add.error, "username") ? errorMessage(add.error) : null} />
          <Field label="Username or email" required error={fieldError(add.error, "username")} hint="The person must already have an account.">
            <Input value={username} onChange={(e) => setUsername(e.target.value)} />
          </Field>
          <Field label="Role">
            <Select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {roles.map((r) => (<option key={r} value={r}>{ROLE_LABEL[r]}</option>))}
            </Select>
          </Field>
          <div><Button type="submit" loading={add.isPending} disabled={!username}>Add member</Button></div>
        </form>
      </Card>
      <ConfirmDialog open={Boolean(removing)} onClose={() => { setRemoving(null); remove.reset(); }} title="Remove member" tone="danger" confirmLabel="Remove" pending={remove.isPending} error={remove.error ? errorMessage(remove.error) : null} onConfirm={() => removing && remove.mutate(removing.id)} message={removing ? `${removing.user.display_name} will lose access to this department. Their history is kept.` : ""} />
    </div>
  );
}

function UsersPanel() {
  const [search, setSearch] = useState("");
  const q = useDebounced(search);
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: ["users", q, page], queryFn: () => users.list({ search: q, page, page_size: 25 }) });
  const [editing, setEditing] = useState<AdminUser | "new" | null>(null);
  const columns: Column<AdminUser>[] = [
    { key: "name", header: "Person", cell: (u) => (<span>{u.display_name}<span className="block text-xs text-muted">{u.username} · {u.email}</span></span>) },
    { key: "access", header: "Access", cell: (u) => (u.is_system_admin ? <Badge tone="violet">System admin</Badge> : u.memberships.map((m) => `${m.department_code.toUpperCase()} ${m.role}`).join(", ") || "—") },
    { key: "active", header: "Status", cell: (u) => (u.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="slate">Deactivated</Badge>) },
    { key: "last", header: "Last sign-in", cell: (u) => formatDateTime(u.last_login), className: "hidden lg:table-cell" },
    { key: "x", header: <span className="sr-only">Actions</span>, className: "text-right", cell: (u) => <Button size="sm" variant="ghost" onClick={() => setEditing(u)}>Edit</Button> },
  ];
  return (
    <Card padded={false}>
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line p-4">
        <Field label="Search people" className="w-72">
          <Input type="search" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        </Field>
        <Button onClick={() => setEditing("new")}>New account</Button>
      </div>
      {list.isLoading ? <Spinner /> : list.isError ? <ErrorState error={list.error} /> : (
        <>
          <DataTable caption="User accounts" columns={columns} rows={list.data!.results} />
          <Pagination page={page} pageSize={25} count={list.data!.count} onPage={setPage} />
        </>
      )}
      {editing && <UserDialog user={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </Card>
  );
}

function UserDialog({ user, onClose }: { user: AdminUser | null; onClose: () => void }) {
  const [form, setForm] = useState({
    username: user?.username ?? "",
    first_name: user?.first_name ?? "",
    last_name: user?.last_name ?? "",
    email: user?.email ?? "",
    is_active: user?.is_active ?? true,
    is_system_admin: user?.is_system_admin ?? false,
    password: "",
  });
  const client = useQueryClient();
  const toast = useToast();
  const mutation = useMutation({
    mutationFn: () => {
      const body = { ...form, password: form.password || undefined };
      return user ? users.update(user.id, body) : users.create({ ...body, password: form.password });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["users"] });
      client.invalidateQueries({ queryKey: ["me"] }); // it may be their own account
      toast(user ? "Account updated." : "Account created.");
      onClose();
    },
  });
  const err = (f: string) => fieldError(mutation.error, f);
  const fields = ["username", "first_name", "last_name", "email", "password"];
  return (
    <Dialog open onClose={onClose} title={user ? `Edit ${user.username}` : "New account"} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="user-form" loading={mutation.isPending}>Save</Button></>}>
      <form id="user-form" className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }} noValidate>
        <div className="sm:col-span-2"><FormError message={mutation.error && !fields.some(err) ? errorMessage(mutation.error) : null} /></div>
        <Field label="Username" required error={err("username")}><Input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label="Email" required error={err("email")}><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="First name" error={err("first_name")}><Input value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} /></Field>
        <Field label="Last name" error={err("last_name")}><Input value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} /></Field>
        <Field label={user ? "Reset password" : "Password"} required={!user} error={err("password")} hint="At least 10 characters." className="sm:col-span-2"><Input type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <Checkbox label="Account active" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
        <Checkbox label="System administrator" checked={form.is_system_admin} onChange={(e) => setForm({ ...form, is_system_admin: e.target.checked })} />
      </form>
    </Dialog>
  );
}

function DepartmentsPanel() {
  const depts = useQuery({ queryKey: ["departments", "admin"], queryFn: () => departments.list({ page_size: 100 }) });
  const cats = useQuery({ queryKey: ["categories"], queryFn: categories.list });
  const client = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState({ code: "", name: "", description: "" });
  const [category, setCategory] = useState("");
  const [deactivating, setDeactivating] = useState<Department | null>(null);
  const create = useMutation({
    mutationFn: () => departments.create(form),
    onSuccess: () => { client.invalidateQueries({ queryKey: ["departments"] }); setForm({ code: "", name: "", description: "" }); toast("Department created."); },
  });
  const toggle = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) => departments.update(id, { is_active }),
    onSuccess: (d) => {
      client.invalidateQueries({ queryKey: ["departments"] });
      setDeactivating(null);
      toast(d.is_active ? `${d.name} is active again.` : `${d.name} deactivated.`);
    },
    onError: (e, { is_active }) => {
      if (is_active) toast(errorMessage(e) ?? "Could not activate the department.", "error");
    },
  });
  const addCategory = useMutation({
    mutationFn: () => categories.create({ name: category, description: "" }),
    onSuccess: () => { client.invalidateQueries({ queryKey: ["categories"] }); setCategory(""); toast("Category added."); },
  });
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
      <Card title="Departments" padded={false}>
        {depts.isLoading ? <Spinner /> : (
          <ul className="divide-y divide-line">
            {depts.data?.results.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm">
                <span><span className="font-medium">{d.name}</span> <span className="font-mono text-xs text-muted">{d.code}</span><span className="block text-xs text-muted">{d.member_count} members · {d.asset_count} assets</span></span>
                <span className="flex items-center gap-3">{d.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="slate">Inactive</Badge>}
                  <Button size="sm" variant="ghost" onClick={() => (d.is_active ? setDeactivating(d) : toggle.mutate({ id: d.id, is_active: true }))}>{d.is_active ? "Deactivate" : "Activate"}</Button></span>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <div className="flex flex-col gap-6">
        <Card title="New department">
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }} noValidate>
            <FormError message={create.error && !fieldError(create.error, "code") && !fieldError(create.error, "name") ? errorMessage(create.error) : null} />
            <Field label="Code" required error={fieldError(create.error, "code")} hint="Short slug, e.g. chem"><Input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} /></Field>
            <Field label="Name" required error={fieldError(create.error, "name")}><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <div><Button type="submit" loading={create.isPending}>Create</Button></div>
          </form>
        </Card>
        <Card title="Categories">
          <p className="text-sm text-muted">{cats.data?.map((c) => c.name).join(", ")}</p>
          <form className="mt-3 flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); addCategory.mutate(); }} noValidate>
            <Field label="New category" className="flex-1" error={fieldError(addCategory.error, "name")}><Input value={category} onChange={(e) => setCategory(e.target.value)} /></Field>
            <Button type="submit" loading={addCategory.isPending} disabled={!category}>Add</Button>
          </form>
        </Card>
      </div>
      <ConfirmDialog
        open={Boolean(deactivating)}
        onClose={() => { setDeactivating(null); toggle.reset(); }}
        title={`Deactivate ${deactivating?.name ?? ""}`}
        tone="danger"
        confirmLabel="Deactivate"
        pending={toggle.isPending}
        error={toggle.error ? errorMessage(toggle.error) : null}
        onConfirm={() => deactivating && toggle.mutate({ id: deactivating.id, is_active: false })}
        message={deactivating ? `Its ${deactivating.member_count} members lose access to its ${deactivating.asset_count} assets until it is activated again. Nothing is deleted.` : ""}
      />
    </div>
  );
}
