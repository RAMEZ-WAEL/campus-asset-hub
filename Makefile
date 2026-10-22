# Developer commands. Local commands load .env; CI exports the same variables.
SHELL := /bin/bash
ENV := set -a; [ -f .env ] && . ./.env; set +a;
PY := backend/.venv/bin/python
MANAGE := cd backend && $(CURDIR)/$(PY) manage.py

.PHONY: help venv infra up down logs migrate makemigrations seed run worker beat \
        lint fmt typecheck test-backend test-frontend test-e2e test build check schema smoke-prod

help:
	@grep -E '^[a-z-]+:' Makefile | cut -d: -f1 | sort | xargs -n1 echo " make"

venv:            ## create backend virtualenv with pinned dev deps
	python3.12 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements-dev.txt

infra:           ## start PostgreSQL + Redis only (for local dev/tests)
	docker compose up -d db redis

up:              ## full dev stack: db, redis, backend, worker, beat, frontend
	docker compose up -d --build

down:            ## stop containers (keeps the database volume)
	docker compose down

logs:
	docker compose logs -f --tail=100

migrate:
	$(ENV) $(MANAGE) migrate --noinput

makemigrations:
	$(ENV) $(MANAGE) makemigrations

seed:            ## deterministic demo data (idempotent)
	$(ENV) $(MANAGE) seed_demo

run:             ## Django dev server on :8010
	$(ENV) $(MANAGE) runserver 127.0.0.1:8010

worker:
	$(ENV) cd backend && $(CURDIR)/backend/.venv/bin/celery -A config worker --loglevel=INFO

beat:
	$(ENV) cd backend && $(CURDIR)/backend/.venv/bin/celery -A config beat --loglevel=INFO --schedule /tmp/cah-celerybeat

lint:            ## ruff + eslint
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd frontend && npm run lint

fmt:
	cd backend && .venv/bin/ruff format . && .venv/bin/ruff check --fix .

typecheck:
	cd frontend && npm run typecheck

schema:          ## validate + export OpenAPI schema
	$(ENV) $(MANAGE) spectacular --validate --fail-on-warn --file ../docs/openapi.yaml

test-backend:    ## pytest against PostgreSQL (needs `make infra`)
	$(ENV) cd backend && DJANGO_SETTINGS_MODULE=config.settings.test .venv/bin/pytest

test-frontend:
	cd frontend && npm run test

test-e2e:        ## Playwright; needs `make infra`, a seeded DB, and nothing else on :8011/:5184
	cd frontend && npm run e2e

build:
	cd frontend && npm run build

smoke-prod:      ## production config (nginx + gunicorn + prod settings) on :8090, separate compose project
	scripts/prod-smoke.sh

test: test-backend test-frontend

check: lint typecheck schema test build
