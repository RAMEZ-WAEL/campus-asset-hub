export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export type Role = "borrower" | "staff" | "manager";

export interface UserSummary {
  id: number;
  username: string;
  display_name: string;
  email: string;
}

export interface MembershipBrief {
  department_id: number;
  department_code: string;
  department_name: string;
  role: Role;
}

export interface Me extends UserSummary {
  first_name: string;
  last_name: string;
  is_system_admin: boolean;
  memberships: MembershipBrief[];
}

export interface Department {
  id: number;
  code: string;
  name: string;
  description: string;
  is_active: boolean;
  my_role: Role | "admin" | null;
  member_count: number;
  asset_count: number;
  created_at: string;
}

export interface Membership {
  id: number;
  user: UserSummary;
  department: number;
  department_name: string;
  role: Role;
  created_at: string;
}

export interface AdminUser {
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  display_name: string;
  email: string;
  is_active: boolean;
  is_system_admin: boolean;
  memberships: MembershipBrief[];
  date_joined: string;
  last_login: string | null;
}

export interface Category {
  id: number;
  name: string;
  description: string;
}

export type AssetStatus = "in_service" | "in_maintenance" | "lost" | "retired" | "disposed";

export interface DepartmentRef {
  id: number;
  code: string;
  name: string;
}

export interface Asset {
  id: number;
  inventory_tag: string;
  name: string;
  description: string;
  category: number;
  category_name: string;
  manufacturer: string;
  model_number: string;
  serial_number?: string;
  department: number;
  department_detail: DepartmentRef;
  building: string;
  room: string;
  purchase_date?: string | null;
  purchase_cost?: string | null;
  warranty_expires: string | null;
  custodian?: number | null;
  custodian_detail?: UserSummary | null;
  status: AssetStatus;
  is_loanable: boolean;
  is_available: boolean;
  has_active_loan: boolean;
  notes?: string;
  status_changed_at: string | null;
  can_manage: boolean;
  created_at: string;
  updated_at: string;
}

export type AssetInput = Partial<
  Pick<
    Asset,
    | "inventory_tag"
    | "name"
    | "description"
    | "manufacturer"
    | "model_number"
    | "serial_number"
    | "building"
    | "room"
    | "purchase_date"
    | "purchase_cost"
    | "warranty_expires"
    | "custodian"
    | "is_loanable"
    | "notes"
  >
> & {
  /** Null when nothing is chosen yet; the server answers with a field error. */
  category?: number | null;
  department?: number | null;
};

export interface AssetRef {
  id: number;
  inventory_tag: string;
  name: string;
  department_id: number;
}

export type ReservationStatus = "pending" | "approved" | "rejected" | "cancelled" | "fulfilled" | "expired";

export interface Reservation {
  id: number;
  asset: number;
  asset_detail: AssetRef;
  requester: UserSummary;
  purpose: string;
  starts_at: string;
  ends_at: string;
  status: ReservationStatus;
  decided_by: UserSummary | null;
  decided_at: string | null;
  rejection_reason: string;
  cancelled_at: string | null;
  can_review: boolean;
  can_cancel: boolean;
  created_at: string;
}

export type LoanStatus = "active" | "returned" | "lost";
export type Condition = "excellent" | "good" | "fair" | "damaged";

export interface Loan {
  id: number;
  asset: number;
  asset_detail: AssetRef;
  borrower: number;
  borrower_detail: UserSummary;
  issued_by: UserSummary;
  reservation: number | null;
  status: LoanStatus;
  is_overdue: boolean;
  issued_at: string;
  due_at: string;
  checkout_condition: Condition;
  checkout_notes: string;
  closed_at: string | null;
  closed_by: UserSummary | null;
  return_condition: Condition | "";
  return_notes: string;
  can_manage: boolean;
}

export type MaintenanceStatus = "open" | "in_progress" | "on_hold" | "resolved" | "cancelled";
export type Priority = "low" | "medium" | "high" | "critical";

export interface StatusChange {
  id: number;
  from_status: MaintenanceStatus | "";
  to_status: MaintenanceStatus;
  actor: UserSummary;
  note: string;
  created_at: string;
}

export interface Ticket {
  id: number;
  asset: number;
  asset_detail: AssetRef;
  title: string;
  description: string;
  priority: Priority;
  status: MaintenanceStatus;
  takes_asset_out_of_service: boolean;
  reporter: UserSummary;
  assignee: number | null;
  assignee_detail: UserSummary | null;
  cost: string | null;
  resolution_notes: string;
  started_at: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
  history: StatusChange[];
  can_manage: boolean;
}

export interface AuditEvent {
  id: number;
  action: string;
  entity_type: string;
  entity_id: string;
  entity_label: string;
  department_id: number | null;
  actor: number | null;
  actor_name: string;
  changes: Record<string, { from: unknown; to: unknown }>;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ImportJob {
  id: number;
  filename: string;
  department: number;
  department_name: string;
  status: "queued" | "processing" | "succeeded" | "failed";
  total_rows: number;
  created_count: number;
  errors: Array<{ row: number | null; column: string | null; message: string }>;
  created_by: UserSummary;
  created_at: string;
  finished_at: string | null;
}

export interface DashboardSummary {
  scope: "all" | "departments" | "personal";
  assets_total: number;
  assets_by_status: Record<AssetStatus, number>;
  assets_available: number;
  loans_active: number;
  loans_overdue: number;
  loans_due_soon: number;
  reservations_pending: number;
  reservations_upcoming: number;
  maintenance_open: number;
  maintenance_by_priority: Partial<Record<Priority, number>>;
  my_active_loans: number;
  my_upcoming_reservations: number;
  recent_activity: AuditEvent[];
}

export interface BusyWindow {
  kind: "reservation" | "loan";
  status: string;
  starts_at: string;
  ends_at: string;
  id: number;
}
