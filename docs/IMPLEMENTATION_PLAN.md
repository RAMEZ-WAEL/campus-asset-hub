# Implementation plan

## Environment (inspected 2026-10-22)

| Item | Finding |
|---|---|
| Project root | `/home/ramez/Projects/campus-asset-hub` (new sibling directory, own Git repo). `../design` left untouched. |
| Python | 3.12.14 used for the backend venv (system default 3.14 is newer than Django 5.2's tested range). |
| Node | v26 / npm 12 locally; containers and CI use Node 22 LTS. |
| Docker | Engine 29.9, Compose 5.6. Other unrelated containers run on ports 5450/8072/3080 — this project binds 5462/6392/8010/5183 on 127.0.0.1 only. |
| Network | PyPI, npm and Docker Hub reachable. |

## Architecture

Structured monolith.

```
browser ──► Vite dev server / reverse proxy (same origin)
              │  /api/* (session cookie + X-CSRFToken)
              ▼
         Django + DRF  ──► PostgreSQL 16 (constraints, GiST exclusion, triggers)
              │
              └─► Redis ◄── Celery worker + beat (reminders, overdue, expiry, big imports)
```

Backend apps: `accounts`, `organization` (departments, memberships, **access.py**), `assets`, `reservations`, `loans`, `maintenance`, `audit`, `transfers` (CSV), `dashboard`, `common`.
Each domain app has `models.py` (constraints), `services.py` (rules, transactions, audit), `api.py` (serializers + viewsets), `tests/`.

Frontend: React 19 + TypeScript strict + Vite, React Router, TanStack Query, Tailwind CSS v4, Vitest + Testing Library, Playwright.

## Phases

| Phase | Scope | Status |
|---|---|---|
| A | Environment inspection, plan, docs, skills | done |
| B | Backend foundation, Compose, settings, lint/test tooling | done |
| C | Models, services, APIs, permissions, audit, CSV, Celery, backend tests | done (see PROGRESS) |
| D | Frontend: auth, layout, dashboard, inventory, reservations, loans, maintenance, audit, import/export, admin | done |
| E | Playwright E2E, independent security review, axe a11y checks, fixes | done |
| F | CI, README, screenshots, final verification report | done (CI not executed: no push) |

## Acceptance checklist

Product
- [x] Inventory CRUD, search, filters, pagination
- [x] Reservations request/approve/reject/cancel with DB-backed overlap prevention
- [x] Loans issue/return/extend/mark lost; overdue handling
- [x] Maintenance workflow with asset availability effects
- [x] Append-only audit trail with UI
- [x] CSV import (atomic, row errors) and safe export
- [x] Dashboard from live queries
- [x] Authentication, RBAC, department isolation

Engineering
- [x] Migrations reproducible from an empty database
- [x] Backend tests incl. PostgreSQL constraint + concurrency tests
- [x] Frontend unit tests, type check, lint, production build
- [x] Playwright E2E on the running stack
- [x] OpenAPI schema validates without warnings
- [~] CI workflow mirrors local commands (written and YAML-validated; never executed on GitHub)
- [x] Security review documented

Delivery
- [x] `../design` untouched (verified by `git -C ../design status`)
