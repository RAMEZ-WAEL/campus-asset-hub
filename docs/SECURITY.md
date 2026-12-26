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
* Brute force: two Redis-backed limits on login, 30/min per client address and 10/min per target username (the username is hashed in the cache key). The client address is taken from the right-most trusted `X-Forwarded-For` entry (`DJANGO_NUM_PROXIES`). Password changes are limited per user. Failed attempts are audited with the username only. Error message is identical for unknown users and wrong passwords.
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
| Grant manager role, manage departments, users and categories | | | | ✓ |

## Threats and mitigations

| Threat | Mitigation | Evidence |
|---|---|---|
| IDOR (changing ids in URLs/bodies) | Scoped querysets; body FKs validated | `test_department_isolation_list_and_detail`, `test_other_department_*`, `test_cannot_reserve_other_department_*` |
| Filter widening (`?department=<other>`) | Filters apply *after* scoping | `test_filter_by_foreign_department_returns_nothing`, `test_dashboard_department_filter_cannot_widen_scope` |
| Role escalation via memberships | Managers can't grant/alter manager role or own membership | `apps/organization/tests/test_memberships.py` |
| Mass assignment (status, requester, issued_by) | Read-only serializer fields; state changes only via service actions | `test_status_cannot_be_mass_assigned`, `test_requester_cannot_be_spoofed`, `test_borrower_cannot_be_spoofed_into_issued_by` |
| Reservation manipulation / double booking | Exclusion constraint + transactions + row locks; self-approval blocked for everyone except a system administrator | `test_database_constraint_blocks_overlap_without_service`, `tests/test_concurrency.py` |
| Double check-out | Partial unique index + asset row lock | `test_concurrent_loans_for_same_asset_only_one_wins` |
| Audit tampering | Model guards, read-only API, DB trigger | `apps/audit/tests/test_audit.py` |
| Malicious CSV upload | 2 MB cap (read limit+1 bytes only), 5 000 rows, UTF-8 only, binary sniff, header allow-list, all-or-nothing, manager-only, throttled | `apps/transfers/tests/test_csv.py` |
| CSV/formula injection on export | Cells starting with `= + - @ TAB CR` are prefixed with `'` | `test_export_is_staff_only_scoped_and_formula_safe`, `test_sanitize_cell` |
| Information leakage | Uniform error envelope, IntegrityError → generic 409, DataError → generic 400, DEBUG off outside dev, borrowers don't receive cost/serial/notes/custodian | `test_borrower_sees_limited_fields_and_active_fleet` |
| CSRF | Session auth + CSRF header; login CSRF-protected | `test_login_requires_csrf_token`, `test_login_session_me_and_logout` |
| Clickjacking / sniffing | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin` | settings |
| Secrets in Git | `.env` ignored; `.env.example` placeholders; prod refuses short/missing `DJANGO_SECRET_KEY` | `config/settings/prod.py` |

## Production configuration
`config.settings.prod`: DEBUG off, `SECRET_KEY` ≥ 40 chars required, secure cookies, `SECURE_SSL_REDIRECT`, HSTS (1 year), proxy SSL header, WhiteNoise static files, restrictive `ALLOWED_HOSTS` from env. Ports in Compose bind to 127.0.0.1 only.

## Security review (2026-10-22)

The backend was checked against this document in a separate read-only pass, which found no high-severity issues. Every medium and low finding was fixed and has a regression test in `backend/apps/common/tests/test_security_regressions.py`:

| # | Finding | Fix |
|---|---|---|
| 1 | A forged `X-Forwarded-For` header could reset the login throttle | DRF `NUM_PROXIES` defaults to 0, so `REMOTE_ADDR` is used. nginx overwrites XFF. Behind a trusted proxy, set `DJANGO_NUM_PROXIES`. |
| 2 | Borrowers could recover serial numbers and custodians through search and filters | Serial search uses an annotation that is blank outside the caller's staff departments. The `custodian` and `warranty_expires_before` filters are scoped to staff departments. |
| 3 | Reporters of a ticket saw its cost, resolution and staff notes | Non-managers get these fields blanked. |
| 4 | Directory filters revealed memberships in other departments | The department filter is applied inside the scope with a single join. The role filter was removed. |
| 5 | Asset history showed events from the asset's previous department | Events are scoped to the caller's staff departments. |
| 6 | Foreign-key filters acted as existence oracles | All FK filters are plain number filters (`apps/common/filters.py`). The loan `reservation` field returns one message for "missing" and "not yours". |
| 7 | Any manager could rename global categories | Category writes are restricted to system administrators. |
| 8 | Staff could issue loans to themselves | Refused unless the loan fulfils a reservation approved by someone else, or the actor is a system administrator. |

Automated accessibility checks (axe-core, WCAG 2.1 A/AA) run in the E2E suite (`frontend/e2e/a11y.spec.ts`). They found and fixed one contrast failure.

## Release audit (2026-10-22)

These were found by running the production configuration (gunicorn + nginx + prod settings) and probing it from separate containers. All are fixed and covered by `scripts/prod-smoke.sh` (in CI) and `backend/apps/accounts/tests/test_throttling_and_prod.py`:

| Finding | Impact | Fix |
|---|---|---|
| Behind nginx, every client shared one login-throttle bucket (the key was nginx's IP) | Ten failed logins by anyone blocked sign-in for everyone for a minute | nginx appends to `X-Forwarded-For`; Django uses the right-most trusted hop (`DJANGO_NUM_PROXIES=1` in prod compose) |
| nginx overwrote `X-Forwarded-Proto` with `http` | Endless HTTPS redirect behind the documented TLS proxy | The upstream scheme is passed through (`map $http_x_forwarded_proto`) |
| nginx sent `Host: $host` (port dropped) | CSRF origin check failed on non-standard ports | `Host $http_host` |
| A location-level `add_header` cancelled the server-level security headers | JS/CSS bundles were served without CSP, nosniff or frame options | Headers moved into a snippet included in every location; duplicate Django headers hidden |
| Per-IP-only login limit | A single account could be brute-forced from many addresses; a campus NAT shares one IP | Added a per-username limit and raised the per-IP limit to 30/min |
| `.env.example` placeholder secrets were accepted by prod settings if ≥40 characters | A copy-pasted example config could reach production | Production refuses placeholder or short `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` |

## Residual risks / not in scope for v1
* No MFA or SSO (SAML/OIDC would be the next step for a university deployment).
* The membership endpoint resolves usernames/emails for managers, which lets a manager confirm that an account exists.
* Login throttling is per client IP via DRF; a distributed attack would need a WAF or account-level lockout.
* Inventory tags and serial numbers are unique across the whole university. A staff member who tries a duplicate learns that the value exists somewhere, even in another department. This is accepted: uniqueness across departments is a business requirement.
* The Compose setup connects the application as the PostgreSQL superuser created by the official image. A superuser can disable the audit trigger or `TRUNCATE` the table. For a real deployment, run the app as a least-privilege role (no DDL, no TRUNCATE on `audit_auditevent`) and ship audit events to external log storage.
* Email is sent through Django's console backend in development; production SMTP configuration is operator responsibility.
* No antivirus scanning of uploads (only CSV text is accepted and it is never stored as a file).
* Department ids in the membership create endpoint are global; a manager learns whether a department id exists via 403 vs 400.
