# Runbook

All commands run from the repository root unless noted. `make help` lists the shortcuts.

## 1. Fresh machine setup

Requirements: Docker + Compose v2, Python 3.12, Node 22+ (20.19+ works), GNU make.

```bash
cp .env.example .env            # then replace both placeholders with random values
make venv                       # backend/.venv with pinned dev dependencies
(cd frontend && npm ci)
make infra                      # PostgreSQL 16 on 127.0.0.1:5462, Redis 7 on :6392
make migrate
make seed                       # demo departments, users, assets (idempotent)
```

Generate secrets: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

Ports: `POSTGRES_PORT` is both the Compose database host port and the port host tools connect to. Redis uses `CAH_REDIS_PORT` and must match the port in `REDIS_URL`.
The Docker frontend keeps `node_modules` in a named volume outside the source tree, so you can also run `npm ci` on the host at the same time.

## 2. Running the app

**Option A — everything in Docker** (hot reload via bind mounts):

```bash
docker compose up -d --build     # db, redis, backend (:8010), worker, beat, frontend (:5183)
docker compose exec backend python manage.py seed_demo
```

**Option B — local processes** (fastest feedback):

```bash
make infra && make run           # Django on :8010
cd frontend && npm run dev       # Vite on :5183, proxies /api to :8010
make worker                      # optional: Celery worker
make beat                        # optional: Celery beat scheduler
```

Open http://localhost:5183. **Development only:** every seeded account uses the demo password `CampusDemo-2026!`
(override with `CAH_SEED_PASSWORD`). `seed_demo` refuses to run when `DEBUG` is off. Never seed a production database. Accounts:

| Username | Role |
|---|---|
| `admin` | System administrator |
| `it.manager`, `phys.manager`, `media.manager` | Department managers |
| `it.staff`, `phys.staff`, `media.staff` | Staff (media.staff is also an IT borrower) |
| `student.ali`, `student.maya`, `student.noah`, `prof.sara` | Borrowers |

API docs (login first): http://localhost:5183/api/v1/docs/ — schema at `/api/v1/schema/`, exported to `docs/openapi.yaml` by `make schema`.

## 3. Quality gates

| Check | Command |
|---|---|
| Backend lint/format | `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .` |
| Backend tests (PostgreSQL) | `make test-backend` (needs `make infra`) |
| Migrations complete | `cd backend && .venv/bin/python manage.py makemigrations --check --dry-run` |
| OpenAPI | `make schema` |
| Frontend lint / types / unit | `cd frontend && npm run lint && npm run typecheck && npm run test` |
| Production build | `cd frontend && npm run build` |
| E2E + accessibility | `cd frontend && npm run e2e` |
| Deploy checklist | `DJANGO_SETTINGS_MODULE=config.settings.prod DJANGO_SECRET_KEY=<40+ chars> POSTGRES_PASSWORD=<12+ chars> DJANGO_ALLOWED_HOSTS=example.edu backend/.venv/bin/python backend/manage.py check --deploy` |
| Production smoke test | `make smoke-prod`: builds and starts the prod configuration as compose project `cah-prodcheck` on :8090, then checks routing, security headers on every route class, TLS forwarding, CSRF and per-client throttling. Stops the containers afterwards and keeps the volumes. |

`npm run e2e` starts its **own** Django (:8011) and Vite (:5184) against a throwaway database
named `<POSTGRES_DB>_e2e`, which it drops and recreates every run (the command refuses any
name not ending in `_e2e`). Your development database is never touched. Install the browser once with
`npx playwright install chromium`.

## 4. Background jobs

| Task | Schedule (beat) | Behavior |
|---|---|---|
| `apps.loans.tasks.send_due_reminders` | hourly at :00 | Emails borrowers whose loans fall due within `CAH_DUE_REMINDER_HOURS` (24). Claimed with a conditional UPDATE → at most once per loan per due date. |
| `apps.loans.tasks.process_overdue_loans` | hourly at :15 | Emails + audits newly overdue loans once. Loans stay `active`. |
| `apps.reservations.tasks.expire_stale_reservations` | hourly at :30 | Pending past start / approved past end → `expired`. |
| `apps.transfers.tasks.run_import` | on demand | CSV imports above `CAH_IMPORT_ASYNC_THRESHOLD` (500) rows. Idempotent. |

Emails use the console backend in development (visible in `docker compose logs worker`).
Configure SMTP with `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` plus Django's `EMAIL_*` variables in production.

Run a task by hand: `docker compose exec backend python -c "import django;django.setup();from apps.loans.tasks import process_overdue_loans as t;print(t.delay())"`.

## 5. Database

* Migrations are in `backend/apps/*/migrations`. The reservations migration enables `btree_gist`; the audit migration installs an append-only trigger. Both need a role that can create extensions/functions (the default container superuser can). `btree_gist` is a trusted extension on PostgreSQL 13+.
* Verify migrations on a clean database without touching the dev DB: `cd frontend && npm run e2e` (it recreates `_e2e`), or CI's "Migrate a clean database" step.
* Backups: `docker compose exec db pg_dump -U cah campus_asset_hub > backup.sql`.
* **Never** run `docker compose down -v` or delete the `pgdata` volume unless you intend to destroy the data.

## 6. Production-like run

```bash
DJANGO_SECRET_KEY=<40+ random chars> DJANGO_ALLOWED_HOSTS=assets.example.edu \
DJANGO_CSRF_TRUSTED_ORIGINS=https://assets.example.edu \
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The `web` service (nginx, :8080) serves the built SPA, proxies `/api/` to gunicorn, and sets CSP and the other security headers on every response.

Required production variables:

| Variable | Notes |
|---|---|
| `DJANGO_SECRET_KEY` | 40+ random characters. Startup fails on missing, short or example values. |
| `POSTGRES_PASSWORD` | 12+ characters. Startup fails on the `.env.example` placeholder. |
| `DJANGO_ALLOWED_HOSTS` | Public host name(s). |
| `CAH_PROD_CSRF_TRUSTED_ORIGINS` | Public origin(s), e.g. `https://assets.example.edu`. This is a separate variable so the dev value in `.env` is never inherited. |
| `DJANGO_NUM_PROXIES` | Trusted proxy hops in front of gunicorn: `1` (default, nginx only) or `2` (TLS proxy + nginx). Throttling keys on the client address the outermost trusted proxy reports. If this is wrong, either every user shares one bucket or clients can spoof their identity. |

Put a TLS-terminating proxy in front of `web` that sets `X-Forwarded-Proto: https` and appends to `X-Forwarded-For`.
nginx passes both through, so Django sees the request as secure and doesn't redirect again.

## 7. Dependencies

* Backend: edit `backend/requirements.in`, run `scripts/lock-backend.sh` (rewrites the pinned `requirements.txt`), then `backend/.venv/bin/pip install -r backend/requirements-dev.txt` and run the test suite.
* Frontend: `npm install <pkg>@<version>`; commit `package-lock.json`; CI uses `npm ci`.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `connection refused :5462` | `make infra`; check `docker compose ps`. |
| 403 "CSRF Failed" from scripts | GET `/api/v1/auth/csrf/` first and send the `cah_csrftoken` cookie value as `X-CSRFToken`. |
| 429 on login | Login is limited to 30 attempts/min per client address (`LOGIN_THROTTLE_RATE`) and 10/min per username (`LOGIN_USER_THROTTLE_RATE`). Wait a minute. In production, check `DJANGO_NUM_PROXIES`. |
| Vite proxy errors | Is Django on :8010? Inside Docker the target is `http://backend:8000` (`VITE_API_PROXY_TARGET`). |
| E2E port already in use | Another E2E run is still running; stop the process on :8011/:5184. |

## 9. Resuming interrupted work

1. Read `docs/PROGRESS.md` (newest entry first): it names the next task.
2. `git status && git log --oneline -5`.
3. `docker compose ps`, then `make infra` if needed.
4. Re-run the relevant gate from §3. Don't assume earlier work passed without re-running it.
