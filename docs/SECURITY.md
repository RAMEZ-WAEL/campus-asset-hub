# Security design

## Assets worth protecting
Equipment records (including purchase cost and serial numbers), borrower identities and loan history, the integrity of reservations/loans (who has what, when), the audit trail, and user accounts.

## Trust boundaries

```
Browser (untrusted) ──HTTPS──► reverse proxy / Vite proxy ──► Django API (trusted, enforces all rules)
                                                               ├─► PostgreSQL (constraints = last line of defence)
                                                               └─► Redis ◄─ Celery (trusted, no user input except stored import payloads)
```

* Everything from the browser — ids, filters, roles, department ids, uploaded files — is untrusted. The SPA hides buttons for convenience only; every rule is enforced server-side.
* Celery tasks act as the system (audit actor `null`) and only operate on database state.

## Authentication
* Django sessions; cookie `cah_session` is `HttpOnly`, `SameSite=Lax`, `Secure` in production; 8-hour lifetime. Login rotates the session key; logout flushes it.
* CSRF: DRF `SessionAuthentication` enforces the `X-CSRFToken` header for unsafe methods; the login endpoint is explicitly `csrf_protect`ed (a classic gap in SPAs).
* Passwords: Django PBKDF2 hashing, validators (min length 10, common-password, numeric, similarity). Admin-created and changed passwords go through the same validators.
* Brute force: `login` scope throttle (10/min per client by default, Redis-backed cache), failed attempts are audited with the username only. Error message is identical for unknown users and wrong passwords.
* Anonymous API requests receive 401 (so the SPA can redirect to login); the OpenAPI schema and docs require authentication.

## Authorization model
* `User.is_system_admin` → global access.
* `Membership(user, department, role)` with rank borrower < staff < manager. Memberships in inactive departments grant nothing.
* **Single implementation**: `backend/apps/organization/access.py`.
  * Querysets are scoped to the caller's departments → objects in other departments return **404** (no existence oracle).
  * In-scope but insufficient role → **403**.
  * Foreign keys in request bodies (asset, borrower, department, assignee, custodian) are validated against the caller's scope/the asset's department.
* Matrix (per department):

| Action | Borrower | Staff | Manager | System admin |
|---|---|---|---|---|
| See active assets (limited fields) | ✓ | ✓ (all fields, all statuses) | ✓ | ✓ |
| Create/edit assets | | ✓ | ✓ | ✓ |
| Retire/dispose/reinstate, move between departments | | | ✓ (both departments) | ✓ |
| Request/cancel own reservations | ✓ | ✓ | ✓ | ✓ |
| Approve/reject reservations (not own) | | ✓ | ✓ | ✓ (incl. own) |
| Issue/return/extend loans | | ✓ | ✓ | ✓ |
| Mark loan lost | | | ✓ | ✓ |
| Report maintenance issue (cannot take asset offline) | ✓ | ✓ | ✓ | ✓ |
| Manage maintenance tickets | | ✓ | ✓ | ✓ |
| Export CSV | | ✓ | ✓ | ✓ |
| Import CSV | | | ✓ | ✓ |
| View audit trail | | | ✓ (own departments) | ✓ (all, incl. logins) |
| Manage borrower/staff memberships | | | ✓ (not own, not managers) | ✓ |
| Grant manager role, manage departments/users | | | | ✓ |

## Threats and mitigations

| Threat | Mitigation | Evidence |
|---|---|---|
| IDOR (changing ids in URLs/bodies) | Scoped querysets; body FKs validated | `test_department_isolation_list_and_detail`, `test_other_department_*`, `test_cannot_reserve_other_department_*` |
| Filter widening (`?department=<other>`) | Filters apply *after* scoping | `test_filter_by_foreign_department_returns_nothing`, `test_dashboard_department_filter_cannot_widen_scope` |
| Role escalation via memberships | Managers can't grant/alter manager role or own membership | `apps/organization/tests/test_memberships.py` |
| Mass assignment (status, requester, issued_by) | Read-only serializer fields; state changes only via service actions | `test_status_cannot_be_mass_assigned`, `test_requester_cannot_be_spoofed`, `test_borrower_cannot_be_spoofed_into_issued_by` |
| Reservation manipulation / double booking | Exclusion constraint + transactions + row locks; self-approval blocked | `test_database_constraint_blocks_overlap_without_service`, `tests/test_concurrency.py` |
| Double check-out | Partial unique index + asset row lock | `test_concurrent_loans_for_same_asset_only_one_wins` |
| Audit tampering | Model guards, read-only API, DB trigger | `apps/audit/tests/test_audit.py` |
| Malicious CSV upload | 2 MB cap (read limit+1 bytes only), 5 000 rows, UTF-8 only, binary sniff, header allow-list, all-or-nothing, manager-only, throttled | `apps/transfers/tests/test_csv.py` |
| CSV/formula injection on export | Cells starting with `= + - @ TAB CR` are prefixed with `'` | `test_export_is_staff_only_scoped_and_formula_safe`, `test_sanitize_cell` |
| Information leakage | Uniform error envelope, IntegrityError → generic 409, DEBUG off outside dev, borrowers don't receive cost/serial/notes/custodian | `test_borrower_sees_limited_fields_and_active_fleet` |
| CSRF | Session auth + CSRF header; login CSRF-protected | `test_login_requires_csrf_token`, `test_login_session_me_and_logout` |
| Clickjacking / sniffing | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin` | settings |
| Secrets in Git | `.env` ignored; `.env.example` placeholders; prod refuses short/missing `DJANGO_SECRET_KEY` | `config/settings/prod.py` |

## Production configuration
`config.settings.prod`: DEBUG off, `SECRET_KEY` ≥ 40 chars required, secure cookies, `SECURE_SSL_REDIRECT`, HSTS (1 year), proxy SSL header, WhiteNoise static files, restrictive `ALLOWED_HOSTS` from env. Ports in Compose bind to 127.0.0.1 only.

## Residual risks / not in scope for v1
* No MFA or SSO (SAML/OIDC would be the next step for a university deployment).
* The membership endpoint resolves usernames/emails for managers, which lets a manager confirm that an account exists.
* Login throttling is per client IP via DRF; a distributed attack would need a WAF or account-level lockout.
* Email is sent through Django's console backend in development; production SMTP configuration is operator responsibility.
* No antivirus scanning of uploads (only CSV text is accepted and it is never stored as a file).
* Department ids in the membership create endpoint are global; a manager learns whether a department id exists via 403 vs 400.
