# 0003 Department-scoped RBAC with one access module

**Context.** Four roles; three of them only make sense inside a department.
**Decision.** `User.is_system_admin` for global access; `Membership(user, department, role ∈ {borrower, staff, manager})` for everything else. `apps/organization/access.py` is the only place that answers "which departments, at which rank". Querysets are scoped (out-of-scope → 404); actions check rank (insufficient → 403). Managers manage borrower/staff memberships of their own departments only; only system admins grant the manager role.
**Consequences.** A user can hold different roles in different departments. Inactive departments grant nothing.
