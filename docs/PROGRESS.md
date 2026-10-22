# Progress log

Newest entry first. Each entry: what was done, commands run, results, known issues, next task.

## 2026-10-22 ~14:20 — Phase A–C: backend complete and green

**Done**
- Project created at `/home/ramez/Projects/campus-asset-hub` (own Git repo, branch `main`). `../design` not modified.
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
