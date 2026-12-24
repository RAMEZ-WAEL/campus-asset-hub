import { api } from "./client";
import type {
  AdminUser,
  Asset,
  AssetInput,
  AssetStatus,
  AuditEvent,
  BusyWindow,
  Category,
  Condition,
  DashboardSummary,
  Department,
  ImportJob,
  Loan,
  MaintenanceStatus,
  Me,
  Membership,
  Page,
  Priority,
  Reservation,
  Role,
  Ticket,
  UserSummary,
} from "./types";

type Params = Record<string, string | number | boolean | undefined | null | Array<string | number>>;

export const auth = {
  me: () => api.get<Me>("/auth/me/"),
  login: (username: string, password: string) => api.post<Me>("/auth/login/", { username, password }),
  logout: () => api.post<void>("/auth/logout/"),
  changePassword: (current_password: string, new_password: string) =>
    api.post<void>("/auth/password/", { current_password, new_password }),
};

export const dashboard = {
  summary: (department?: number) => api.get<DashboardSummary>("/dashboard/", { department }),
};

export const departments = {
  list: (params?: Params) => api.get<Page<Department>>("/departments/", { page_size: 100, ...params }),
  create: (body: Pick<Department, "code" | "name" | "description">) => api.post<Department>("/departments/", body),
  update: (id: number, body: Partial<Pick<Department, "name" | "description" | "is_active">>) =>
    api.patch<Department>(`/departments/${id}/`, body),
};

export const memberships = {
  list: (params?: Params) => api.get<Page<Membership>>("/memberships/", params),
  create: (body: { username: string; department: number; role: Role }) =>
    api.post<Membership>("/memberships/", body),
  update: (id: number, role: Role) => api.patch<Membership>(`/memberships/${id}/`, { role }),
  remove: (id: number) => api.delete<void>(`/memberships/${id}/`),
};

export const users = {
  list: (params?: Params) => api.get<Page<AdminUser>>("/users/", params),
  create: (body: Partial<AdminUser> & { password: string }) => api.post<AdminUser>("/users/", body),
  update: (id: number, body: Partial<AdminUser> & { password?: string }) => api.patch<AdminUser>(`/users/${id}/`, body),
  directory: (params?: Params) => api.get<Page<UserSummary>>("/directory/", params),
};

export const categories = {
  list: () => api.get<Category[]>("/categories/"),
  create: (body: Pick<Category, "name" | "description">) => api.post<Category>("/categories/", body),
};

export const assets = {
  list: (params?: Params) => api.get<Page<Asset>>("/assets/", params),
  get: (id: number) => api.get<Asset>(`/assets/${id}/`),
  create: (body: AssetInput) => api.post<Asset>("/assets/", body),
  update: (id: number, body: Partial<AssetInput>) => api.patch<Asset>(`/assets/${id}/`, body),
  lifecycle: (id: number, status: AssetStatus, reason: string) =>
    api.post<Asset>(`/assets/${id}/lifecycle/`, { status, reason }),
  history: (id: number, params?: Params) => api.get<Page<AuditEvent>>(`/assets/${id}/history/`, params),
  schedule: (id: number) => api.get<{ busy: BusyWindow[] }>(`/assets/${id}/schedule/`),
};

export const reservations = {
  list: (params?: Params) => api.get<Page<Reservation>>("/reservations/", params),
  create: (body: { asset: number | null; starts_at: string | null; ends_at: string | null; purpose: string }) =>
    api.post<Reservation>("/reservations/", body),
  approve: (id: number) => api.post<Reservation>(`/reservations/${id}/approve/`),
  reject: (id: number, reason: string) => api.post<Reservation>(`/reservations/${id}/reject/`, { reason }),
  cancel: (id: number, reason = "") => api.post<Reservation>(`/reservations/${id}/cancel/`, { reason }),
};

export const loans = {
  list: (params?: Params) => api.get<Page<Loan>>("/loans/", params),
  issue: (body: {
    asset: number | null;
    borrower: number | null;
    due_at: string | null;
    checkout_condition: Condition;
    checkout_notes: string;
    reservation?: number | null;
  }) => api.post<Loan>("/loans/", body),
  returnLoan: (id: number, return_condition: Condition, return_notes: string) =>
    api.post<Loan>(`/loans/${id}/return/`, { return_condition, return_notes }),
  extend: (id: number, due_at: string | null, reason: string) => api.post<Loan>(`/loans/${id}/extend/`, { due_at, reason }),
  markLost: (id: number, notes: string) => api.post<Loan>(`/loans/${id}/mark-lost/`, { notes }),
};

export const maintenance = {
  list: (params?: Params) => api.get<Page<Ticket>>("/maintenance/", params),
  get: (id: number) => api.get<Ticket>(`/maintenance/${id}/`),
  create: (body: {
    asset: number | null;
    title: string;
    description: string;
    priority: Priority;
    takes_asset_out_of_service: boolean;
    assignee?: number | null;
  }) => api.post<Ticket>("/maintenance/", body),
  update: (id: number, body: Partial<Pick<Ticket, "title" | "description" | "priority" | "assignee" | "cost">>) =>
    api.patch<Ticket>(`/maintenance/${id}/`, body),
  transition: (
    id: number,
    body: { status: MaintenanceStatus; note?: string; resolution_notes?: string; cost?: string | null },
  ) => api.post<Ticket>(`/maintenance/${id}/transition/`, body),
};

export const audit = {
  list: (params?: Params) => api.get<Page<AuditEvent>>("/audit-events/", params),
};

export const imports = {
  list: (params?: Params) => api.get<Page<ImportJob>>("/imports/", params),
  get: (id: number) => api.get<ImportJob>(`/imports/${id}/`),
  upload: (department: number, file: File) => {
    const form = new FormData();
    form.append("department", String(department));
    form.append("file", file);
    return api.post<ImportJob>("/imports/", form);
  },
};
