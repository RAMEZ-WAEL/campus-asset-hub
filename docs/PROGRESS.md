# Progress log

Newest entry first. Each entry: what was done, commands run, results, known issues, next task.

## 2026-12-24: Robustness review

Read all of the code again as a reviewer, wrote a failing test for every suspicion, and kept only what really failed.
Findings and fixes: [VERIFICATION.md](VERIFICATION.md#robustness-review-2026-12-24).

- **Results**: backend **186 passed** (91 % line coverage), frontend **28 passed**, E2E **34 passed** including axe on 14 screens,
  `ruff`, `eslint`, `tsc`, production build and OpenAPI validation clean, no pending migrations.
- API fuzzing with Schemathesis after the fixes: 14,063 generated requests as an administrator and as a borrower, no 5xx answer.
- **Not run here**: `make smoke-prod` needs Docker; CI runs it on every push.
- Removed `django.contrib.admin`. It had no registered models, was not reachable in production, and in development its `/admin`
  address took over the application's own Administration page on reload.

## 2026-12-24: Prepared for publication

- README: demo recording, how the project was built, copyright notice. Local machine paths removed from the docs.
- `frontend/e2e/capture-screenshots.mjs` now captures at 2x (3x for the phone view), and all screenshots were retaken.
- Dependencies moved to patched releases (Django 5.2.20, DRF 3.18.2, sqlparse 0.6.1, React Router 7.18.8). DRF 3.18 derives
  a validator from the "one active loan" constraint and answered 400 instead of 409; the loan serializer now leaves that
  check to the service. `pip-audit` and `npm audit --omit=dev`: 0 known vulnerabilities.
- Checks after the upgrade: backend 142 passed, frontend 22 passed, `tsc`, `eslint` and `ruff` clean.

## 2026-10-22 ~19:00: Release audit

Full evidence is in [VERIFICATION.md](VERIFICATION.md).

**Done**
- Re-verified the repository, secrets, Git history, lockfiles, Docker services and every documented command, instead of relying on the previous report.
- Found and fixed 12 defects (D1–D12 in VERIFICATION.md). The most important: a shared login-throttle bucket behind nginx (site-wide login lockout), an HTTPS redirect loop behind a TLS proxy, CSRF failures on non-standard ports, missing security headers on bundles, an intermittent PostgreSQL deadlock that returned 500 on concurrent reservation requests, and a vulnerable DRF version.
- Added `scripts/prod-smoke.sh` (22 checks, also in CI), `scripts/lock-backend.sh`, per-username login throttling, refusal of placeholder production secrets, and a German summary in the README.
- Clean-checkout test (fresh `git clone`) passes on both the Docker and the local path after fixing two setup traps.

**Results (final)**: backend **142 passed** (×3), concurrency 6 passed (×5, 10 rounds each), frontend **22 passed**, E2E **17 passed**, prod smoke **22/22** (×2), `check --deploy` clean, pip-audit and npm audit clean, actionlint clean.
**Blocked**: GitHub Actions (no push), real SMTP. **Not run**: load testing, real TLS.
**Git**: local commits only; no remote; nothing pushed or deployed.

## 2026-10-22 ~18:20 — Phases D–F: frontend, E2E, security review, delivery

**Done**
- React 19 + TS strict SPA: login, responsive layout, dashboard (staff/borrower), inventory list/detail/form, reservations (mine + department queue), loans (issue/return/extend/mark lost), maintenance (tickets + state machine dialog), audit trail, CSV import/export, administration (members/users/departments/categories), account/password.
- Bugs found by running the app in a browser and fixed: login state not updating after sign-in (query cache cleared under the observer); "Check out" offered for future reservations; SPA deep links `/assets/:id` 404 behind nginx (Vite `assets/` dir clash, now `_app/`); low-contrast `subtle` text (axe).
- Independent read-only security review (subagent): 0 high, 8 medium/low findings, all fixed with regression tests (see SECURITY.md table).
- Docker: full dev stack (6 services) up and healthy; Celery worker executed all three scheduled tasks via Redis; production override (gunicorn + nginx + prod settings) built and served under a separate compose project `cah-prodcheck`, then stopped (its volume was kept).
- CI workflow (backend, frontend, e2e, docker jobs), RUNBOOK, README with real screenshots, decisions, security doc.

**Commands run (final pass) and results**
| Gate | Result |
|---|---|
| `ruff check .` / `ruff format --check .` | PASS (96 files) |
| `makemigrations --check --dry-run` | PASS (no changes) |
| `spectacular --validate --fail-on-warn` | PASS (0 warnings) → docs/openapi.yaml |
| `pytest --cov` on PostgreSQL 16 | **132 passed, 0 failed**, coverage 90% |
| `eslint . --max-warnings=0` | PASS |
| `tsc -b --noEmit` (strict) | PASS |
| `vitest run` | **22 passed** (6 files) |
| `npm run build` | PASS |
| `playwright test` (isolated `_e2e` DB, Chromium) | **17 passed** (14 workflow/authz + 3 axe WCAG 2.1 AA) |
| `manage.py check --deploy` (prod settings) | PASS; weak secret refused |
| `docker compose config -q` (dev + prod) | PASS |
| Docker image builds (backend, web) | PASS |
| GitHub Actions | NOT RUN — no remote push (not authorized) |

**Known defects**: none open.
**Blocked / not run**: CI on GitHub (no push); real SMTP delivery (console backend only); load testing.
**Git**: commits on local `main` only; no remote configured; nothing pushed.
**Next task (if resuming)**: optional features (QR labels, reservation calendar view), or push to a remote after explicit approval so CI can run.

## 2026-10-22 ~14:20 — Phase A–C: backend complete and green

**Done**
- Project created at `campus-asset-hub` (own Git repo, branch `main`). `../design` not modified.
- Docker Compose dev stack defined; `db` (postgres:16) and `redis` (redis:7-alpine) running and healthy on 127.0.0.1:5462/6392.
- Backend: settings (base/dev/test/prod), custom user, departments/memberships + `access.py`, assets, reservations (GiST exclusion), loans (partial unique), maintenance (state machine + history), append-only audit (trigger), CSV import/export, dashboard, Celery tasks, health, OpenAPI.
- Seed command `seed_demo` (idempotent, 3 departments, 11 users, 44 assets, loans incl. overdue, reservations, tickets).
- Pinned `requirements.txt` / `requirements-dev.txt`.

**Commands run**
- `manage.py migrate` (all apps, incl. `btree_gist` + audit trigger) — OK
- `manage.py makemigrations --check --dry-run` — No changes detected
- `manage.py spectacular --validate --fail-on-warn` — 0 warnings, 0 errors
- `pytest` (config.settings.test, PostgreSQL) — **123 passed, 0 failed**
- `ruff check .` / `ruff format --check .` — clean
- `manage.py seed_demo` twice — seeded, then no-op

**Known issues**: none open in backend.

**Next task**: Phase D — scaffold the React/TypeScript frontend (Vite, Tailwind, TanStack Query, Router), API client with CSRF, login + layout + dashboard.
