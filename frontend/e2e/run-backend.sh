#!/usr/bin/env bash
# Prepare a throwaway e2e database and serve Django on the given port.
set -euo pipefail
PORT="${1:-8011}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi
BASE_DB="${POSTGRES_DB:-campus_asset_hub}"
export POSTGRES_DB="${BASE_DB}_e2e"
export DJANGO_SETTINGS_MODULE=config.settings.dev
export LOGIN_THROTTLE_RATE=1000/min LOGIN_USER_THROTTLE_RATE=1000/min
PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"
cd "$ROOT/backend"
"$PY" manage.py reset_e2e_db --database-name "$POSTGRES_DB"
"$PY" manage.py migrate --noinput
"$PY" manage.py seed_demo --password "${CAH_SEED_PASSWORD:-CampusDemo-2026!}"
exec "$PY" manage.py runserver "127.0.0.1:${PORT}" --noreload
