#!/usr/bin/env bash
# Smoke-test the production configuration (gunicorn + nginx + prod settings).
#
# Runs under its own compose project (default: cah-prodcheck) on a separate
# port, so the development stack and its database are untouched. Volumes are
# kept on exit (stop with: docker compose -p cah-prodcheck ... down).
#
# Usage: scripts/prod-smoke.sh [--keep-running]
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT="${SMOKE_PROJECT:-cah-prodcheck}"
PORT="${SMOKE_PORT:-8090}"
ORIGIN="http://localhost:${PORT}"
NET="${PROJECT}_default"
CURL_IMAGE="curlimages/curl:8.11.0"

if [ -f .env ]; then set -a; . ./.env; set +a; fi
# Strong throwaway secrets for this check only, unless real ones are exported.
export DJANGO_SECRET_KEY="${SMOKE_SECRET_KEY:-$(python3 -c 'import secrets;print(secrets.token_urlsafe(50))')}"
# Production refuses the .env.example placeholder (e.g. in CI); use a throwaway one.
case "${POSTGRES_PASSWORD:-}" in
  ""|*change-me*|*replace-with*|*ci-only*) export POSTGRES_PASSWORD="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')" ;;
esac
export CAH_WEB_PORT="$PORT"
export CAH_PROD_CSRF_TRUSTED_ORIGINS="$ORIGIN"
# Plain-HTTP local check: no TLS proxy, so don't force HTTPS or Secure cookies.
export DJANGO_SECURE_SSL_REDIRECT=false DJANGO_SECURE_COOKIES=false
compose() { docker compose -p "$PROJECT" -f docker-compose.yml -f docker-compose.prod.yml "$@"; }
incurl() { docker run --rm --network "$NET" "$CURL_IMAGE" "$@"; }

fail=0
check() { # name, expected, actual
  if [ "$2" = "$3" ]; then echo "PASS  $1"; else echo "FAIL  $1 (expected '$2', got '$3')"; fail=1; fi
}

compose up -d --build db redis backend web >/dev/null
for _ in $(seq 1 60); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${PORT}/api/v1/health/")" = 200 ] && break
  sleep 2
done
compose exec -T redis redis-cli FLUSHDB >/dev/null

B="http://127.0.0.1:${PORT}"
check "health through nginx" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$B/api/v1/health/")"
check "SPA deep link /assets/123" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$B/assets/123")"
JS=$(curl -s "$B/" | grep -o '/_app/[^"]*\.js' | head -1)
for path in / "$JS" /api/v1/health/; do
  H=$(curl -sI "$B$path")
  for header in X-Content-Type-Options X-Frame-Options Content-Security-Policy Referrer-Policy; do
    check "$header on ${path:0:24}" 1 "$(echo "$H" | grep -ci "^$header:")"
  done
done
check "index.html revalidated" 1 "$(curl -sI "$B/" | grep -ci '^cache-control: no-cache')"
check "bundles immutable" 1 "$(curl -sI "$B$JS" | grep -ci 'immutable')"

# Behind a TLS proxy (X-Forwarded-Proto: https) Django must not redirect again.
DJANGO_SECURE_SSL_REDIRECT=true compose up -d backend >/dev/null
for _ in $(seq 1 60); do
  code=$(incurl -s -o /dev/null -w '%{http_code}' -H "Host: localhost:${PORT}" -H 'X-Forwarded-Proto: https' "http://web:8080/api/v1/health/" || true)
  [ "$code" = 200 ] && break; sleep 2
done
check "no redirect loop behind TLS proxy" 200 "$code"
check "plain http is redirected to https" 301 "$(incurl -s -o /dev/null -w '%{http_code}' -H "Host: localhost:${PORT}" "http://web:8080/api/v1/health/")"
DJANGO_SECURE_SSL_REDIRECT=false compose up -d backend >/dev/null
for _ in $(seq 1 60); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' "$B/api/v1/health/")" = 200 ] && break; sleep 2
done
compose exec -T redis redis-cli FLUSHDB >/dev/null

# Login attempts from two separate clients (containers with different IPs).
PROBE='J=/tmp/j; H="Host: localhost:'"$PORT"'"; O="'"$ORIGIN"'";
curl -s -c $J -b $J -o /dev/null -H "$H" http://web:8080/api/v1/auth/csrf/;
T=$(awk "/cah_csrftoken/ {print \$7}" $J); i=0;
while [ $i -lt $1 ]; do curl -s -c $J -b $J -o /dev/null -w "%{http_code} " -H "$H" -H "X-CSRFToken: $T" -H "Content-Type: application/json" -H "Origin: $O" -H "X-Forwarded-For: 6.6.6.6" -d "{\"username\":\"probe$i$2\",\"password\":\"x\"}" http://web:8080/api/v1/auth/login/; i=$((i+1)); done'
# Both probe containers run at the same time so they get different IP addresses
# (sequential --rm containers reuse the same one).
for c in a b; do
  docker run -d --rm --name "${PROJECT}-probe-$c" --network "$NET" --entrypoint sleep "$CURL_IMAGE" 300 >/dev/null
done
trap 'docker rm -f "${PROJECT}-probe-a" "${PROJECT}-probe-b" >/dev/null 2>&1 || true' EXIT
check "probe containers have distinct IPs" 1 "$( { docker exec "${PROJECT}-probe-a" hostname -i; docker exec "${PROJECT}-probe-b" hostname -i; } | sort -u | wc -l | awk '{print ($1==2)}')"
A=$(docker exec "${PROJECT}-probe-a" sh -c "$PROBE" sh 31 a)
check "CSRF works on non-standard port (first attempt is 400, not 403)" 400 "$(echo "$A" | awk '{print $1}')"
check "client A throttled after 30 attempts" 429 "$(echo "$A" | awk '{print $31}')"
Bc=$(docker exec "${PROJECT}-probe-b" sh -c "$PROBE" sh 1 b)
check "client B (other IP, same forged XFF) not throttled" "400" "$(echo "$Bc" | awk '{print $1}')"

[ "${1:-}" = "--keep-running" ] || compose stop >/dev/null
if [ $fail -eq 0 ]; then echo "prod smoke: ALL PASS"; else echo "prod smoke: FAILURES"; fi
exit $fail
