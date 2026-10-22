# Verification record

Release audit of 2026-10-22 (local machine: Linux, Docker 29.9, Compose 5.6, Python 3.12.14, Node 26 / Node 22 in containers).
Every row lists a command that was **actually run** during the audit and its observed result.
**PASS** = executed and succeeded · **FAIL** = executed and found a defect (fixed defects are listed separately below) · **BLOCKED** = could not be run here · **NOT RUN** = no suitable check was executed.

Commits audited: `3635eaf` (start) → fixes in `71e84eb` and the commit that adds this file.

## Results (final state)

| # | Check | Command | Result |
|---|---|---|---|
| 1 | Repository root and isolation | `git rev-parse --show-toplevel` → `/home/ramez/Projects/campus-asset-hub`; `git remote -v` → none | PASS |
| 2 | `.env` never committed | `git log --all -- .env backend/.env frontend/.env` → 0 commits | PASS |
| 3 | Real secret values absent from history | values from `.env` grepped (not printed) in `git log --all -p` → 0 occurrences | PASS |
| 4 | Secret patterns in tracked files | `git grep` for AWS/GitHub/OpenAI keys, private keys → none. Only committed credentials: test password (`conftest.py`), dev-only demo password, CI throwaway DB password | PASS |
| 5 | Generated files not tracked | `git ls-files` checked for node_modules, dist, venv, caches, reports → none | PASS |
| 6 | Lockfiles present and reproducible | `scripts/lock-backend.sh` regenerates identical pins; `package-lock.json` present; `pip check` OK | PASS |
| 7 | Backend lint/format | `make lint` (ruff check + format --check + eslint) | PASS |
| 8 | Migrations complete | `manage.py makemigrations --check --dry-run` → No changes detected | PASS |
| 9 | OpenAPI schema | `make schema` (`--validate --fail-on-warn`), committed `docs/openapi.yaml` is current | PASS |
| 10 | Backend tests on PostgreSQL 16 | `make test-backend` → **142 passed** (3 consecutive runs) | PASS |
| 11 | Concurrency tests (8 threads × 10 rounds) | `pytest tests/test_concurrency.py` → 6 passed, repeated 5× | PASS |
| 12 | Frontend type check (strict) | `make typecheck` | PASS |
| 13 | Frontend unit tests | `make test-frontend` → **22 passed** | PASS |
| 14 | Production build | `make build` | PASS |
| 15 | E2E + accessibility | `cd frontend && npm run e2e` → **17 passed** (14 workflow/authz, 3 axe WCAG 2.1 A/AA) on a freshly recreated `_e2e` DB | PASS |
| 16 | Production configuration smoke test | `make smoke-prod` → **22/22 checks**, two consecutive runs | PASS |
| 17 | Deploy checklist | `check --deploy --fail-level WARNING` with strong secrets → no issues; short key, example key and example DB password refused | PASS |
| 18 | Live authorization probe (dev API over HTTP) | `python3 scripts/authz-probe.py` → 15/15 IDOR, role and immutability requests return the expected 403/404/405 | PASS |
| 19 | Audit trail at DB level | `UPDATE`/`DELETE` on `audit_auditevent` via psql inside a rolled-back transaction → both rejected by the trigger | PASS |
| 20 | Dependency audit (Python) | `pip-audit -r requirements.txt -r requirements-dev.txt` → no known vulnerabilities | PASS |
| 21 | Dependency audit (npm) | `npm audit` (all deps) → 0 vulnerabilities | PASS |
| 22 | Compose files valid | `docker compose config -q` (dev and dev+prod) | PASS |
| 23 | CI workflow static check | `docker run rhysd/actionlint:1.7.7` → no findings | PASS |
| 24 | Dev stack health | `docker compose ps` → db, redis, backend healthy; worker, beat, frontend running; worker executed all 3 scheduled tasks via Redis (earlier run) | PASS |
| 25 | Clean checkout, Docker path | `git clone` into a scratch dir → `cp .env.example .env` (random secrets, alternate ports and project name because the dev stack was running) → `docker compose up -d --build` → `seed_demo` → frontend 200, login 200, scoped asset list 14, dashboard OK | PASS |
| 26 | Clean checkout, local path | in the same clone: `make venv`, `make test-backend` → 142 passed; `npm ci`, `npm run test` → 22 passed, typecheck and lint OK, **while the Docker frontend was running** | PASS (after fixes D7/D8) |
| 27 | GitHub Actions run | requires pushing to a remote | **BLOCKED** (no push authorized) |
| 28 | Real SMTP delivery | needs SMTP credentials | **BLOCKED** |
| 29 | Load / performance testing | — | NOT RUN |
| 30 | TLS end to end with a real certificate | simulated with `X-Forwarded-Proto: https` in the smoke test only | NOT RUN |

## Defects found during this audit (all fixed, with regression coverage)

| ID | Severity | Defect | How found | Fix / coverage |
|---|---|---|---|---|
| D1 | High | Behind nginx every client shared **one** login-throttle bucket (key = nginx IP). Ten failed logins by anyone blocked sign-in for the whole site for a minute. | Ran prod config; Redis held a single key `throttle_login_172.20.0.5`, and gunicorn's access log showed that IP (nginx) for all requests | nginx appends to X-Forwarded-For; `DJANGO_NUM_PROXIES=1` in prod compose; smoke checks "client A throttled / client B (different IP, forged XFF) not throttled"; `test_behind_proxy_each_client_has_its_own_bucket` |
| D2 | High | HTTPS redirect loop behind the documented TLS proxy (nginx overwrote `X-Forwarded-Proto`) | `curl -H 'X-Forwarded-Proto: https'` through nginx → 301 | `map $http_x_forwarded_proto`; smoke check "no redirect loop" + "plain http redirected" |
| D3 | Medium | CSRF failed for every unsafe request on non-standard ports (nginx `Host $host` dropped the port) | Login through nginx on :8080 returned 403 "CSRF verification failed" | `Host $http_host`; smoke check "first attempt is 400, not 403" |
| D4 | Medium | JS/CSS bundles served without CSP, nosniff, frame and referrer headers (nginx `add_header` inheritance) | `curl -I` on `/_app/*.js` | Header snippet included in every location; smoke checks per route class |
| D5 | Medium | Concurrent overlapping reservation requests could **deadlock** in PostgreSQL → unhandled `OperationalError` (HTTP 500); integrity held (one winner) | Repeating the race test 15× (failed on 1 run) | Asset row lock before insert; deadlock/serialization → 409 `retry`; race tests now run 10 rounds; `test_transaction_conflicts_become_409_not_500` |
| D6 | Medium | `djangorestframework 3.16.1`: PYSEC-2026-3827 (JSON bodies bypass `DATA_UPLOAD_MAX_MEMORY_SIZE`) and PYSEC-2026-3828 | `pip-audit` | Upgraded to 3.17.2; full suite passes |
| D7 | Low | `.env` had two variables for the DB host port (`CAH_DB_PORT`, `POSTGRES_PORT`); changing one broke `make test-backend` | Clean-checkout test (135 errors) | Single `POSTGRES_PORT`; documented |
| D8 | Low | `docker compose up` created a **root-owned** `frontend/node_modules` on the host, so `npm ci` failed afterwards | Clean-checkout test (EACCES) | node_modules volume and Vite cache moved outside the bind mount |
| D9 | Low | CI asserted "weak secret refused" with `! cmd`, which never fails a step under `bash -e` | actionlint/shellcheck SC2251 | Explicit `if … then exit 1` |
| D10 | Low | Login limited per IP only (one account brute-forceable from many IPs; campus NAT shares IPs) | Review | Per-username limit (10/min) + per-IP 30/min; `test_one_account_cannot_be_brute_forced_from_many_addresses` |
| D11 | Low | Prod accepted `.env.example`-style secrets if long enough | Review | Placeholder markers and DB password length refused; 7 subprocess tests |
| D12 | Low | vitest 3.2.7 (dev only): critical/moderate advisories in tinypool, @vitest/mocker | `npm audit` | vitest 4.1.12 |

Audit-process note: an early manual "second client" probe reused the same container IP (sequential `docker run --rm`), so it was not valid evidence. The smoke script now runs both probes concurrently and asserts distinct IPs. D1 stands on the Redis key and access-log evidence above.

## Remaining risks

* GitHub Actions has never actually run (BLOCKED). The workflow is statically valid and its steps mirror commands that pass locally.
* The application connects to PostgreSQL as the superuser from the official image; a superuser can disable the audit trigger (see SECURITY.md).
* No SSO/MFA, no load testing, and email delivery is untested beyond the console backend.
* Throwaway compose projects created by this audit still have volumes: `cah-prodcheck_pgdata`, `cah-cleancheck_pgdata`, `cah-cleancheck_frontend_node_modules`. They were kept because the audit does not delete volumes. They can be removed with `docker compose -p <name> down -v` if wanted.

## Reproduce

```bash
cd /home/ramez/Projects/campus-asset-hub
make infra                                   # if the dev stack is not running
make lint typecheck schema test-backend test-frontend build
(cd frontend && npm run e2e)
make smoke-prod
backend/.venv/bin/python -m pip install pip-audit && backend/.venv/bin/pip-audit -r backend/requirements.txt -r backend/requirements-dev.txt   # or in a separate venv
(cd frontend && npm audit)
docker run --rm -v "$PWD":/repo -w /repo rhysd/actionlint:1.7.7
```
