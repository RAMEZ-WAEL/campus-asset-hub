#!/usr/bin/env bash
# Regenerate backend/requirements.txt (runtime pins) from backend/requirements.in.
# requirements-dev.txt pins the extra dev/test tools; update those versions by hand.
set -euo pipefail
cd "$(dirname "$0")/../backend"
PY="${PYTHON:-.venv/bin/python}"
REPORT="$(mktemp)"
"$PY" -m pip install --quiet --dry-run --ignore-installed --report "$REPORT" -r requirements.in
"$PY" - "$REPORT" <<'PYEOF'
import json, sys
report = json.load(open(sys.argv[1]))
pins = sorted(f"{i['metadata']['name']}=={i['metadata']['version']}" for i in report["install"])
header = "# Pinned runtime dependencies. Regenerate with scripts/lock-backend.sh.\n"
open("requirements.txt", "w").write(header + "\n".join(pins) + "\n")
print(f"wrote {len(pins)} pins to backend/requirements.txt")
PYEOF
rm -f "$REPORT"
