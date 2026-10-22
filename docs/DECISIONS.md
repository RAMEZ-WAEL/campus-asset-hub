# Decision log

| # | Decision |
|---|---|
| [0001](decisions/0001-structured-monolith.md) | Structured monolith with a service layer |
| [0002](decisions/0002-session-auth-csrf.md) | Session cookies + CSRF instead of JWT |
| [0003](decisions/0003-department-scoped-rbac.md) | Department-scoped RBAC with one access module |
| [0004](decisions/0004-reservation-exclusion-constraint.md) | Reservation overlap prevention with a GiST exclusion constraint |
| [0005](decisions/0005-loans-and-overdue.md) | One active loan per asset; overdue is derived |
| [0006](decisions/0006-availability-model.md) | Operational status vs derived availability |
| [0007](decisions/0007-atomic-csv-import.md) | Atomic CSV import, formula-safe export |
| [0008](decisions/0008-append-only-audit.md) | Append-only audit trail |

Stack adjustments
- Python 3.12 (not the host's 3.14) for Django 5.2 LTS compatibility.
- PostgreSQL 16 image (already cached locally; any 14+ works).
- Node 22 LTS in containers/CI; the host's Node 26 is used only for local tooling.
