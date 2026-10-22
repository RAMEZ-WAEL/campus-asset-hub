# 0008 Append-only audit trail

**Decision.** `AuditEvent` rows are written by services (actor, action, entity, department id, diff, metadata). Immutability: model `save/delete` guards, read-only API, and a PostgreSQL trigger rejecting UPDATE/DELETE. `department_id` is a plain integer so no cascade ever rewrites history. Sensitive keys (password, token, secret…) are dropped from diffs and metadata. Managers see their departments' events; system admins see all, including login events.
