#!/usr/bin/env bash
# Checks a built server image the way Railway will run it: production mode, a volume
# owned by root at /data, accounts on it. Every wait is bounded; no step needs Sleeper.
#   deploy/smoke-test.sh ontheclock:ci
set -euo pipefail

image="$1"
port=8000
base="http://127.0.0.1:$port"
admin="ci-admin-token-0123456789-abcdefghijklmnopq"
data="$(mktemp -d)"
sudo chown root:root "$data" 2>/dev/null || true

fail() { echo "FAIL: $*"; docker logs api 2>&1 | tail -50 || true; exit 1; }
stop() { docker rm -f api >/dev/null 2>&1 || true; }
trap stop EXIT

start() {  # start [docker run options...]: run the image and wait for /healthz
    stop
    docker run -d --name api -p "$port:8000" "$@" "$image" >/dev/null
    for _ in $(seq 1 30); do
        if curl -fsS -m 2 "$base/healthz" >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    fail "the server did not come up"
}

code() {  # code URL [curl options...]: the HTTP status, 000 if no answer
    curl -s -o /dev/null -m 10 -w '%{http_code}' "$@" || true
}

context="$base/api/v1/sleeper/drafts/1/context"

echo "--- no keys configured: closed"
start
[ "$(code "$context")" = 503 ] || fail "no keys: expected 503"
echo "--- blank token is no token: still closed"
start -e ONTHECLOCK_API_TOKEN=
[ "$(code "$context" -H 'Authorization: Bearer ')" = 503 ] || fail "blank token: expected 503"

echo "--- production hides the docs; responses carry the security headers"
[ "$(code "$base/docs")" = 404 ] || fail "/docs should not exist in production"
[ "$(code "$base/openapi.json")" = 404 ] || fail "/openapi.json should not exist in production"
headers="$(curl -sSI -m 5 "$base/healthz")"
grep -qi '^strict-transport-security: max-age=' <<<"$headers" || fail "no HSTS"
grep -qi '^x-content-type-options: nosniff' <<<"$headers" || fail "no nosniff"
grep -qi '^cache-control: no-store' <<<"$headers" || fail "API responses must not be cached"

echo "--- the dashboard is served with its own policy"
[ "$(code "$base/app/")" = 200 ] || fail "/app/ should serve the dashboard"
page_headers="$(curl -sSI -m 5 "$base/app/")"
grep -qi "^content-security-policy: default-src 'none'; script-src 'self'" <<<"$page_headers" \
    || fail "the dashboard's CSP is missing"
script="$(curl -sS -m 5 "$base/app/" | grep -o 'assets/[^"]*\.js' | head -1)"
[ -n "$script" ] || fail "the page names no script"
[ "$(code "$base/app/$script")" = 200 ] || fail "the dashboard's script is not served"

echo "--- shared token: asks for it"
start -e ONTHECLOCK_API_TOKEN=ci-only-token-0123456789-abcdefghijklmnop
[ "$(code "$context")" = 401 ] || fail "token set, none sent: expected 401"

echo "--- accounts on a root-owned volume, as on Railway"
start -v "$data:/data" \
    -e ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3 \
    -e ONTHECLOCK_ADMIN_TOKEN="$admin"
uid="$(docker exec api sh -c "awk '/^Uid:/ {print \$2}' /proc/1/status")"
[ "$uid" = 10001 ] || fail "the server runs as uid $uid, not the app user"
docker exec -u app api sh -c 'touch /app/dashboard/x 2>/dev/null' && fail "the app user can change the image's files"
[ "$(code "$context")" = 401 ] || fail "accounts set, no key: expected 401"
[ "$(code "$base/api/v1/admin/accounts" -H "Authorization: Bearer wrong")" = 401 ] \
    || fail "wrong admin token: expected 401"
made="$(curl -sS -m 10 -X POST "$base/api/v1/admin/accounts" \
    -H "Authorization: Bearer $admin" -H 'Content-Type: application/json' -d '{"name":"ci"}')"
key="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["key"])' <<<"$made")"
[[ "$key" == otc_* ]] || fail "no key in the admin answer"
# Past the key check (the draft itself is Sleeper's business: 404, or 503 offline).
got="$(code "$context" -H "Authorization: Bearer $key")"
[ "$got" != 401 ] && [ "$got" != 000 ] || fail "the account's key was refused ($got)"

echo "--- the account survives a restart"
start -v "$data:/data" -e ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3
got="$(code "$context" -H "Authorization: Bearer $key")"
[ "$got" != 401 ] && [ "$got" != 000 ] || fail "the key was forgotten on restart ($got)"
[ "$(code "$base/api/v1/admin/accounts" -H "Authorization: Bearer $admin")" = 404 ] \
    || fail "admin routes must not exist without ONTHECLOCK_ADMIN_TOKEN"

echo "all smoke checks passed"
