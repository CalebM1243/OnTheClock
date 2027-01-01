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

echo "--- the whole-draft planner loads the compiled code built into the image"
for _ in $(seq 1 30); do
    docker logs api 2>&1 | grep -q 'whole-draft planner ready\|no whole-draft plans' && break
    sleep 1
done
docker logs api 2>&1 | grep -q 'whole-draft planner ready in .*(compiled code from the cache)' \
    || fail "the planner did not load its compiled code from the image's cache"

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
script="$(curl -sS -m 5 "$base/app/" | grep -o 'assets/[^" ]*\.js' | head -1)"
[ -n "$script" ] || fail "the page names no script"
[ "$(code "$base/app/$script")" = 200 ] || fail "the dashboard's script is not served"

echo "--- scripts go out packed to a browser that takes brotli, and as built to one that doesn't"
packed=""
for name in $(curl -sS -m 5 "$base/app/league/" | grep -o 'assets/[^" ]*\.js'); do
    name_headers="$(curl -sSI -m 5 -H 'Accept-Encoding: gzip, br' "$base/app/$name")"
    if grep -qi '^content-encoding: br' <<<"$name_headers"; then
        packed="$name"
        break
    fi
done
[ -n "$packed" ] || fail "no script of the League page goes out packed: the build left no .br copies"
plain_headers="$(curl -sSI -m 5 -H 'Accept-Encoding: gzip' "$base/app/$packed")"
grep -qi '^content-encoding:' <<<"$plain_headers" && fail "a browser without brotli got a packed script"
grep -qi '^vary: accept-encoding' <<<"$plain_headers" || fail "a script's answer does not say it varies"

echo "--- the extension page and the zip are served, and the zip is the one extension.json describes"
[ "$(code "$base/app/extension/")" = 200 ] || fail "/app/extension/ should serve the extension page"
info="$(curl -sS -m 10 "$base/app/extension/extension.json")"
want="$(sed -n 's/.*"sha256": "\([0-9a-f]\{64\}\)".*/\1/p' <<<"$info")"
[ -n "$want" ] || fail "extension.json has no sha256"
got="$(curl -sS -m 30 "$base/app/extension/ontheclock-extension.zip" | sha256sum | cut -d' ' -f1)"
[ "$got" = "$want" ] || fail "the served zip ($got) is not the one extension.json describes ($want)"
grep -q '"extension": "[0-9a-f]\{64\}"' <<<"$(curl -sS -m 5 "$base/app/build-id.json" | sed 's/,/,\n/g; s/":"/": "/g')" \
    || fail "build-id.json has no extension fingerprint"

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

health() {  # health FIELD: one field of /healthz
    curl -fsS -m 5 "$base/healthz" | python3 -c "import json,sys; print(json.load(sys.stdin)['$1'])"
}

echo "--- a damaged side file does not stop the server (#860)"
stop
docker run --rm -u root -v "$data:/data" --entrypoint sh "$image" \
    -c 'head -c 8000 /dev/urandom >/data/notes.sqlite3' || fail "could not damage the notes file"
start -v "$data:/data" -e ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3
[ "$(health data)" = damaged ] || fail "a junk notes file should be moved aside and reported"
[ "$(health accounts)" = present ] || fail "the accounts must survive a damaged notes file"
docker exec api sh -c 'ls /data | grep -q "^notes.sqlite3.damaged-"' \
    || fail "the damaged notes file was not kept aside"

echo "--- past drafts are on without a deployed exclusion list (the volume's own)"
start -v "$data:/data"
[ "$(health history)" = on ] || fail "past drafts should be on by default"
docker exec api sh -c 'test ! -e /data/profile_salt' || fail "no salt may be made for an empty list"

echo "--- a deploy's bundle is kept on the volume for the deploys that bring none"
[ "$(health models)" = missing ] || fail "models reported without any"
pc="$(mktemp -d)"
mkdir "$pc/models"
echo '{}' >"$pc/models/archetypes.json"
echo '{}' >"$pc/models/adp.json"
printf 'models\n' >"$pc/MANIFEST"
commit_pc="$(printf 'a%.0s' $(seq 1 64))"
echo "$commit_pc" >"$pc/commit"
chmod -R a+rX "$pc"
# As deploy/railway-deploy.ps1 brings it: the bundle in the image, with a MANIFEST.
# These made-up files are found but are not models, and a deployed server reads its
# models at startup: "unreadable" (not "missing") shows the bundle was used. Real models
# loading as "present" is checked by the unit tests.
start -v "$data:/data" -v "$pc:/app/bundle:ro"
[ "$(health models)" = unreadable ] || fail "the bundle's models were not used, or not read at startup"
[ "$(health commit)" = "$commit_pc" ] || fail "/healthz does not say which commit runs"
# As deploy/ci-deploy.sh brings it: only the commit, no models.
ci="$(mktemp -d)"
commit_ci="$(printf 'b%.0s' $(seq 1 64))"
echo "$commit_ci" >"$ci/commit"
chmod -R a+rX "$ci"
start -v "$data:/data" -v "$ci:/app/bundle:ro"
[ "$(health models)" = unreadable ] || fail "a code-only deploy lost the models kept on the volume"
[ "$(health commit)" = "$commit_ci" ] || fail "the commit must be the image's own, not the volume's"
docker exec -u app api sh -c 'test -f /data/bundle/models/adp.json' || fail "no bundle on the volume"
# A later PC deploy replaces the kept bundle whole (here: without models).
rm -r "$pc/models"
printf 'research\n' >"$pc/MANIFEST"
mkdir "$pc/research"
chmod -R a+rX "$pc"
start -v "$data:/data" -v "$pc:/app/bundle:ro"
[ "$(health models)" = missing ] || fail "a new PC bundle must replace the kept one whole"
start -v "$data:/data" -v "$ci:/app/bundle:ro"
[ "$(health models)" = missing ] || fail "the replaced models came back"

echo "--- new models through the API: token-only, checked before they are used"
models_token="ci-models-token-0123456789-abcdefghijklmno"
models="$base/api/v1/admin/models"
start -v "$data:/data" -v "$ci:/app/bundle:ro" -e ONTHECLOCK_MODELS_TOKEN="$models_token"
[ "$(code "$models")" = 401 ] || fail "the models routes must need the token"
[ "$(code "$models" -H "Authorization: Bearer $models_token")" = 200 ] || fail "the models token was refused"
[ "$(code "$base/api/v1/admin/accounts" -H "Authorization: Bearer $models_token")" = 404 ] \
    || fail "the models token must not open the accounts routes"
junk="$(mktemp -d)/junk.zip"
python3 -c 'import sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w") as z:
    z.writestr("archetypes.json", "[]")
    z.writestr("adp.json", "{}")' "$junk"
[ "$(code "$models" -X POST -H "Authorization: Bearer $models_token" \
    -H 'Content-Type: application/zip' --data-binary "@$junk")" = 422 ] \
    || fail "models that do not load must be refused"
[ "$(health models)" = missing ] || fail "a refused upload changed the models"

echo "all smoke checks passed"
