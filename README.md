# Campus Asset Hub

[![CI](https://github.com/RAMEZ-WAEL/campus-asset-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/RAMEZ-WAEL/campus-asset-hub/actions/workflows/ci.yml)

Equipment inventory, reservations, loans and maintenance for university departments, with a full audit trail.

![Dashboard](docs/screenshots/dashboard.png)

**35-second demo:** a student requests a laptop, a second student is refused the overlapping slot, staff approve, and the audit trail records it.

![Demo: request, overlap refusal, approval, audit trail](docs/demo.gif)

## The problem

University IT desks, labs and media centers lend out laptops, cameras, projectors and lab instruments, often tracked in spreadsheets.
That leads to double bookings, items that are "somewhere", nobody knowing an oscilloscope is out for calibration, and no record of who changed what.
Campus Asset Hub is a full-stack web application for that lifecycle:

* **Inventory**: tags, serials, locations, warranty, custodians, operational status, CSV import/export.
* **Reservations**: request → approve/reject → check out. **PostgreSQL itself refuses overlapping bookings.**
* **Loans**: check-out/check-in, condition notes, extensions, overdue tracking and reminders, mark lost.
* **Maintenance**: tickets with a state machine that take the asset out of service while open.
* **Departments and roles**: each department sees only its own equipment; borrowers, staff, managers and system admins have distinct rights.
* **Audit trail**: append-only, enforced down to a database trigger.

**At a glance:** 250 automated tests on every push, 34 of them in a real browser · 14,063 generated API requests without a server error · 91 % backend line coverage.

This is a portfolio project. It has not been deployed for real users.

<details>
<summary><strong>Kurzfassung (Deutsch)</strong></summary>

Campus Asset Hub ist eine Full-Stack-Webanwendung zur Verwaltung von Hochschul-Equipment (Laptops, Kameras, Laborgeräte):
Inventar, Reservierungen mit Genehmigungsworkflow, Ausleihe und Rückgabe, Wartungstickets, CSV-Import/-Export und ein unveränderliches Audit-Log.
Die Berechtigungen sind rollenbasiert und auf Fachbereiche beschränkt (Ausleihende, Mitarbeitende, Leitung, Systemadministration).

Technisch: Django 5.2 + Django REST Framework, PostgreSQL 16, Celery/Redis, React 19 + TypeScript (strict), Docker Compose, GitHub Actions.
Kritische Regeln stehen direkt in der Datenbank: Eine GiST-Exclusion-Constraint verhindert überlappende Reservierungen, ein partieller Unique-Index verhindert doppelte Ausleihen, und ein Trigger macht das Audit-Log unveränderlich.
Nebenläufigkeit wird mit echten parallelen Datenbankverbindungen getestet.
Dazu kommen Tests für Berechtigungen und Abteilungsisolation, Playwright-End-to-End-Tests, automatische Barrierefreiheitsprüfungen (WCAG 2.1 AA) und ein Smoke-Test der Produktionskonfiguration.
Die Belege zu allen Prüfungen stehen in [docs/VERIFICATION.md](docs/VERIFICATION.md).

</details>

## Three bugs worth reading about

**Two correct features that deadlocked together.** Approving a reservation locked the reservation and then the asset. Issuing a loan locked them the other way round. Each worked alone, and PostgreSQL stopped one of them when both ran at the same moment. Every path now locks the asset first.

**A reminder that could disappear.** A reminder was marked as sent before the mail went out, so that it could not go out twice. One mail error then lost it for good and stopped the rest of the run. Now the mark is taken back on failure, the other reminders continue, and the next run tries again.

**Pages that skipped rows.** Many laptops share one name. Sorted by name, their order was not defined, so page 2 could repeat an asset from page 1 and never show another. Every sort order now ends with the id.

All 22 findings of that review, each with the test that failed first, are in [docs/VERIFICATION.md](docs/VERIFICATION.md#robustness-review-2026-12-24).

## Features

| Area | What you can do |
|---|---|
| Dashboard | Live counts (assets by status, available, active, overdue and due-soon loans, pending and upcoming reservations, open maintenance by priority, recent activity). Borrowers get a personal view. |
| Inventory | Search (tag, name, serial, model, room), filter (department, category, status, availability), sort, paginate, create/edit with field validation, retire/dispose/reinstate/mark lost (managers), per-asset schedule and history. |
| Reservations | Request with a purpose and a time window; staff approve or reject (with a reason) from a department queue; requesters cancel; nobody approves their own; check out directly from an approved reservation. |
| Loans | Issue to department members; return with condition (a *damaged* return opens a maintenance ticket automatically); extend; managers mark lost; overdue flag and filter. |
| Maintenance | Borrowers report problems. Staff triage, assign, track progress (open → in progress ⇄ on hold → resolved / cancelled), record cost and resolution, with full status history. |
| Audit | Every state change, import, export, membership change and sign-in, with before/after values. Read-only for everyone, including admins. |
| Import / export | Template download. Atomic CSV import with per-row errors (large files go to Celery). Formula-safe CSV export of the filtered inventory. |
| Administration | Admins manage accounts, departments and categories. Managers manage borrower/staff memberships in their own departments. |
| Background jobs | Due-date reminders, overdue processing, stale-reservation expiry, large imports (Celery + Redis, all idempotent). |

| | |
|---|---|
| ![Inventory](docs/screenshots/inventory.png) | ![Asset detail](docs/screenshots/asset-detail.png) |
| ![Reservations queue](docs/screenshots/reservations.png) | ![Loans](docs/screenshots/loans.png) |
| ![Audit trail](docs/screenshots/audit.png) | ![Import & export](docs/screenshots/import-export.png) |

<img src="docs/screenshots/mobile-loans.png" alt="Loans on a phone: each row becomes a card" width="260">

## Architecture

```
            Browser (React SPA)
                  │  same origin: session cookie + X-CSRFToken
                  ▼
  Vite dev server / nginx (prod: static files, CSP, proxy /api)
                  │
                  ▼
     Django 5.2 + Django REST Framework  ──────────────►  PostgreSQL 16
     ├─ api.py        serializers + viewsets               • GiST exclusion: no overlapping reservations
     ├─ services.py   business rules, transactions,        • partial unique: one active loan per asset
     │                row locks, audit events              • functional unique: tags / serials
     └─ access.py     department-scoped RBAC               • trigger: audit log is append-only
                  │
                  ▼
           Redis  ◄──  Celery worker + beat (reminders, overdue, expiry, big imports)
```

Structured monolith. Each domain app (`accounts`, `organization`, `assets`, `reservations`, `loans`, `maintenance`, `audit`, `transfers`, `dashboard`)
keeps its invariants in the database, its rules in `services.py`, and its HTTP layer in `api.py`.
All authorization decisions go through `apps/organization/access.py`.

### Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12, Django 5.2 LTS, DRF 3.18, drf-spectacular (OpenAPI 3), django-filter, psycopg 3, Celery 5.5, Redis 7, gunicorn, WhiteNoise |
| Database | PostgreSQL 16 (`btree_gist`, range types, exclusion and partial unique constraints, triggers) |
| Frontend | React 19, TypeScript 5.9 (strict), Vite 7, React Router 7, TanStack Query 5, Tailwind CSS 4, a small accessible component set |
| Tests | pytest + pytest-django (on PostgreSQL), Vitest + Testing Library, Playwright + axe-core |
| Delivery | Docker Compose (dev + prod override), nginx, GitHub Actions, Ruff, ESLint |

## Getting started

```bash
cp .env.example .env               # set POSTGRES_PASSWORD and DJANGO_SECRET_KEY to random values
docker compose up -d --build       # db, redis, backend :8010, worker, beat, frontend :5183
docker compose exec backend python manage.py seed_demo
```

The first start takes a minute or two, because the frontend container installs its dependencies.
If ports 5462, 6392, 8010 or 5183 are taken, change `POSTGRES_PORT`, `CAH_REDIS_PORT` (keep `REDIS_URL` in sync), `CAH_BACKEND_PORT` or `CAH_FRONTEND_PORT` in `.env`.

Open http://localhost:5183 and sign in as `admin`, `it.manager`, `it.staff` or `student.ali`, using the **development-only** demo password `CampusDemo-2026!`. The seed command refuses to run when `DEBUG` is off, and production settings refuse example or weak secrets.
Local (non-Docker) setup, production-like run, background jobs and troubleshooting are in **[docs/RUNBOOK.md](docs/RUNBOOK.md)**.

### Database and seed data

* `make migrate` applies the migrations, including the `btree_gist` extension and the audit trigger.
* `make seed` runs `seed_demo`. It is deterministic and idempotent: 3 departments, 11 users, 44 assets, plus active, due-soon, overdue and returned loans, pending, approved and rejected reservations, and maintenance tickets. It refuses to run when `DEBUG` is off unless you set `CAH_ALLOW_SEED=1`.

## Quality checks

```bash
make test-backend      # pytest on PostgreSQL (needs `make infra`)
make lint typecheck    # ruff + eslint, tsc --strict
make test-frontend     # vitest
make schema            # OpenAPI validation (fails on warnings)
cd frontend && npm run e2e   # Playwright E2E + axe accessibility, on an isolated freshly seeded DB
make build             # production frontend bundle
make smoke-prod        # prod config (nginx + gunicorn) on :8090: routing, headers, TLS forwarding, CSRF, throttling
```

Evidence for every check, with commands, is in [docs/VERIFICATION.md](docs/VERIFICATION.md). CI (`.github/workflows/ci.yml`) runs the same commands, plus a clean-database migration, `check --deploy` and Docker image builds.

### What the tests cover

* **Permissions**: the matrix for borrower, staff, manager, another department and admin on every resource, plus IDOR (foreign ids return 404), filter widening, mass assignment and role escalation.
* **Database invariants**: overlapping, adjacent and inactive reservations, double loans and check constraints, all inserted straight through the ORM, which proves PostgreSQL enforces them on its own.
* **Concurrency**: 8 threads on separate connections racing to reserve the same slot or check out the same asset (exactly one wins), concurrent approve/reject, and concurrent returns.
* **Workflows**: reservation, loan, maintenance and lifecycle state machines, overdue handling, reminder idempotency, atomic CSV import with row errors and size/format limits, and formula-safe export.
* **Audit**: events for every operation; updates and deletes are refused by the model, the API and the database trigger.
* **Frontend**: the API client (CSRF, error mapping, 401 handling), the login flow, the inventory list states, and server field errors in dialogs.
* **End to end**: login and redirects, inventory search/create, reservation request → overlap refusal → approval, rejection, loan issue and return, overdue display, maintenance resolving an asset, borrower restrictions, CSV import, and WCAG 2.1 A/AA scans of the main screens and dialogs.

## API

REST under `/api/v1/`. Interactive docs are at `/api/v1/docs/` after logging in, and the exported schema is in [docs/openapi.yaml](docs/openapi.yaml).
Errors use one envelope, `{"detail", "code", "errors": {field: [messages]}}`. Business-rule conflicts return **409** (`overlap`, `already_loaned`, `invalid_transition`, `self_approval`, …).
Lists support `?search=`, `?ordering=`, `?page=` / `?page_size=` (max 100), and resource-specific filters.

| Resource | Endpoints |
|---|---|
| Auth | `GET auth/csrf/` · `POST auth/login/` · `POST auth/logout/` · `GET auth/me/` · `POST auth/password/` |
| Assets | `assets/` (list/create/retrieve/update) · `assets/{id}/lifecycle/` · `assets/{id}/history/` · `assets/{id}/schedule/` · `assets/export/` · `categories/` |
| Reservations | `reservations/` · `reservations/{id}/approve/` · `/reject/` · `/cancel/` |
| Loans | `loans/` · `loans/{id}/return/` · `/extend/` · `/mark-lost/` |
| Maintenance | `maintenance/` · `maintenance/{id}/transition/` |
| Other | `dashboard/` · `audit-events/` · `imports/` (+ `imports/template/`) · `departments/` · `memberships/` · `users/` · `directory/` · `health/` |

## Security design

Session cookies (HttpOnly, SameSite, Secure in prod) with CSRF on every unsafe request, including login. Login is throttled. RBAC is scoped by department through one module; out-of-scope objects return 404.
State fields are read-only in serializers. Uploads have strict size and format limits, exports are formula-safe, and errors never leak internals.
Production settings refuse to start with a weak secret. The threat model, role matrix, the independent review and its fixes, and residual risks are in **[docs/SECURITY.md](docs/SECURITY.md)**.

## Key decisions

See [docs/DECISIONS.md](docs/DECISIONS.md). In short:
1. Business rules live in a service layer, not in views.
2. Session + CSRF auth instead of JWTs in browser storage.
3. One access module for department-scoped RBAC.
4. Overlap prevention is a **database** constraint over half-open `[start, end)` ranges.
5. "Overdue" is derived, not a status, so overdue loans stay active.
6. Operational status is separate from derived availability.
7. CSV imports are all-or-nothing.
8. The audit trail is append-only at three layers.

## Known limitations and future work

* No SSO/MFA. A university deployment would add SAML or OIDC.
* No calendar view of reservations yet (the asset page shows its upcoming schedule as a list).
* Single currency (USD) and English UI only.
* Email reminders go to the console backend until SMTP is configured.
* Not load-tested; no published performance numbers.
* Possible next steps: QR/printable asset labels, maintenance cost reports, XLSX import/export, and an optional integration with an ERP such as Odoo (not part of v1).

## Repository layout

```
backend/   Django project (config/, apps/*, tests/, conftest.py)
frontend/  React SPA (src/, e2e/ Playwright specs, nginx.conf, Dockerfile)
docs/      plan, changelog, decisions, runbook, security, OpenAPI schema, screenshots
```

## How this was built


The design decisions, the review findings and the checks are written down in [docs](docs/), so you can judge the result yourself.

## Copyright

Copyright (c) 2026 Ramez Wael. All rights reserved. The code is published for viewing as a portfolio project.
