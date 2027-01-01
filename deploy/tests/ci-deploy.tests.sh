#!/usr/bin/env bash
# Runs deploy/ci-deploy.sh against a stand-in Railway CLI and a stand-in server (a local
# /healthz that the stand-in's "up" and "rollback" change), and checks what it does:
# deploys, skips what is already live, rolls back a server that lost its models or does
# not answer, never rolls back when the old server is still live, and stops on bad
# settings before uploading. Nothing here reaches Railway. Exits 1 on any failed check.
set -euo pipefail

script="$(cd "$(dirname "$0")/.." && pwd)/ci-deploy.sh"
work="$(mktemp -d)"
server_pid=""
cleanup() {
    [ -z "$server_pid" ] || kill "$server_pid" 2>/dev/null || true
    rm -rf "$work"
}
trap cleanup EXIT
failures=0

# --- a repository with two commits: c1 (live) and c2 (to deploy) ---------------------
repo="$work/repo"
git init -q "$repo"
git -C "$repo" -c user.name=t -c user.email=t@example.invalid commit -q --allow-empty -m one
c1="$(git -C "$repo" rev-parse HEAD)"
mkdir -p "$repo/backend"
echo code >"$repo/backend/app.txt"
git -C "$repo" add -A
git -C "$repo" -c user.name=t -c user.email=t@example.invalid commit -q -m two
c2="$(git -C "$repo" rev-parse HEAD)"

# --- the stand-in server: answers /healthz with the file "health", 503 without it ---
state="$work/state"
mkdir -p "$state"
cat >"$work/server.py" <<'PY'
import http.server, sys, pathlib
health = pathlib.Path(sys.argv[2])
token = health.with_name("status-token")
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz" and health.is_file():
            body = health.read_bytes()
            # Like ONTHECLOCK_STATUS_TOKEN: the details only for the right token.
            if token.is_file() and self.headers.get("Authorization") != "Bearer " + token.read_text():
                body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(503)
            self.end_headers()
    def log_message(self, *args):
        pass
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
PY
port="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
python3 "$work/server.py" "$port" "$state/health" &
server_pid=$!
for _ in $(seq 1 50); do
    curl -s -o /dev/null -m 1 "http://127.0.0.1:$port/" && break
    sleep 0.1
done

# --- the stand-in Railway CLI ---------------------------------------------------------
# Scenario knobs (files in $state): plan-exit, up-exit, new-health (what the server
# answers after "up"; "none" for nothing, "old" to keep the old answer), list.
cat >"$work/railway" <<SH
#!/usr/bin/env bash
invoked_as="\$_"
echo "railway \$*" >>"$state/calls"
case "\$1 \$2" in
  "config plan") echo "\$invoked_as" >"$state/plan-underscore"; echo "Plan: (stand-in)"; exit "\$(cat "$state/plan-exit")" ;;
  "deployment list") cat "$state/list"; exit 0 ;;
  "api "*) cp "$state/before-health" "$state/health"; echo '{"data":{"deploymentRollback":true}}'; exit 0 ;;
esac
if [ "\$1" = up ]; then
  rm -rf "$state/uploaded"; cp -r "\$2/deploy/bundle" "$state/uploaded"
  case "\$(cat "$state/new-health")" in
    none) rm -f "$state/health" ;;
    old) ;;
    *) sed "s/NEW/\$(cat "\$2/deploy/bundle/commit")/" "$state/new-health" >"$state/health" ;;
  esac
  exit "\$(cat "$state/up-exit")"
fi
exit 0
SH
chmod +x "$work/railway"

# scenario BEFORE_HEALTH NEW_HEALTH [up-exit] [plan-exit]: sets the stage.
scenario() {
    rm -f "$state/calls" "$state/health" "$state/status-token"
    rm -rf "$state/uploaded"
    printf '%s' "$1" >"$state/before-health"
    [ "$1" = none ] || printf '%s' "$1" >"$state/health"
    printf '%s' "$2" >"$state/new-health"
    echo "${3:-0}" >"$state/up-exit"
    echo "${4:-0}" >"$state/plan-exit"
    echo '[{"id":"dep-building","status":"BUILDING"},{"id":"dep-live","status":"SUCCESS"},{"id":"dep-old","status":"SUCCESS"}]' >"$state/list"
}

# run COMMIT [VAR=value...]: runs the script; sets $code and $out.
run() {
    local commit="$1"
    shift
    set +e
    out="$(cd "$repo" && env RAILWAY_TOKEN=test-token OTC_URL="http://127.0.0.1:$port/" \
        OTC_COMMIT="$commit" RAILWAY_BIN="$work/railway" OTC_HEALTH_TIMEOUT=2 \
        OTC_POLL_SECONDS=0.2 OTC_UP_TIMEOUT=20 OTC_BEFORE_WAIT=0.1 "$@" timeout 60 bash "$script" 2>&1)"
    code=$?
    set -e
}

calls() {  # calls PATTERN: how many stand-in calls match
    [ -f "$state/calls" ] || { echo 0; return; }
    grep -c -- "$1" "$state/calls" || true
}
live_commit() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("commit"))' "$state/health" 2>/dev/null || echo none; }

check() {  # check NAME CONDITION-DESCRIPTION... (conditions evaluated by the caller)
    if [ "$#" -gt 1 ]; then
        failures=$((failures + 1))
        echo "FAIL $1"
        shift
        printf '  %s\n' "$@"
        echo "  calls: $(cat "$state/calls" 2>/dev/null | tr '\n' '|')"
        echo "$out" | sed 's/^/  | /'
    else
        echo "ok   $1"
    fi
}

h() { printf '{"status":"ok","commit":"%s","models":"%s","liveDrafts":0}' "$1" "$2"; }

# --------------------------------------------------------------------------------------
scenario "$(h "$c1" present)" "$(h NEW present)"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload")
grep -q -- "--ci --service OnTheClock" "$state/calls" || p+=("upload must wait for the build (--ci) and name the service")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back a healthy deploy")
[ "$(cat "$state/uploaded/commit" 2>/dev/null)" = "$c2" ] || p+=("the bundle must carry the commit")
[ ! -e "$state/uploaded/MANIFEST" ] || p+=("a CI deploy must not bring a MANIFEST (it would replace the kept models)")
[ ! -e "$state/uploaded/models" ] || p+=("a CI deploy brings no models")
check "healthy deploy: uploads the code only, checks /healthz, no rollback" "${p[@]}"

# The railway SDK runs "$_ --version" to check the CLI; under timeout, $_ would be
# timeout itself (a real deploy log showed "could not check the service's settings").
p=()
[ "$(cat "$state/plan-underscore" 2>/dev/null)" = "$work/railway" ] ||
    p+=("config plan saw \$_='$(cat "$state/plan-underscore" 2>/dev/null)', expected the railway CLI's path")
check "settings check: the CLI sees itself in \$_ (the SDK's version check)" "${p[@]}"

scenario "$(h "$c2" present)" "$(h NEW present)"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway up ')" = 0 ] || p+=("uploaded a commit that is already live")
check "already live: nothing to do" "${p[@]}"

scenario "$(h "$c2" present)" "$(h NEW present)"
run "$c1"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway up ')" = 0 ] || p+=("replaced a newer live commit with an older one")
check "a newer commit is live: does not go back" "${p[@]}"

scenario "$(h "$c1" present)" "$(h NEW missing)"
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
grep -q 'railway api .*deploymentRollback.*id=dep-live' "$state/calls" || p+=("expected a rollback to the live deployment (dep-live)")
[ "$(live_commit)" = "$c1" ] || p+=("the old commit should answer again")
echo "$out" | grep -q "NOT deployed" || p+=("the message must say the commit was not deployed")
check "new server lost its models: rolls back to the live deployment" "${p[@]}"

scenario "$(h "$c1" present)" "$(h NEW unreadable)"
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 1 ] || p+=("expected a rollback")
check "new code cannot read the kept models: rolls back" "${p[@]}"

scenario '{"status":"ok","version":"0.1.0","environment":"production"}' "$(h NEW missing)"
run "$c2" OTC_FORCE=1  # predates liveDrafts too: not about waiting
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 1 ] || p+=("expected a rollback")
check "old server that does not report models: taken to have them, rolls back" "${p[@]}"

scenario "$(h "$c1" missing)" "$(h NEW missing)"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back although the live server had no models either")
echo "$out" | grep -q "railway-deploy.ps1 -Models" || p+=("should say how to deploy the models")
check "no models before or after: deploys, warns" "${p[@]}"

scenario "$(h "$c1" present)" old 1
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back although Railway kept the old server live")
echo "$out" | grep -q "still answering" || p+=("should say the previous server is still live")
check "build or health check failed: old server still live, no rollback" "${p[@]}"

scenario "$(h "$c1" present)" none
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 1 ] || p+=("expected a rollback")
[ "$(live_commit)" = "$c1" ] || p+=("the old commit should answer again")
check "new server does not answer: rolls back" "${p[@]}"

scenario "$(h "$c1" present)" none
echo '[{"id":"dep-x","status":"FAILED"}]' >"$state/list"
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back to a deployment that never ran")
echo "$out" | grep -q "Deployments" || p+=("should say how to roll back by hand")
check "nothing to roll back to: fails with the manual steps" "${p[@]}"

scenario "$(h "$c1" present)" "$(h NEW present)" 0 2
run "$c2"
p=()
[ "$code" = 2 ] || p+=("exit $code, expected 2")
[ "$(calls 'railway up ')" = 0 ] || p+=("uploaded although the settings differ")
check "settings differ from .railway/railway.ts: stops before uploading" "${p[@]}"

scenario "$(h "$c1" present)" "$(h NEW present)" 0 1
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
echo "$out" | grep -q "could not check" || p+=("should warn that the settings were not checked")
check "settings check errors: warns and deploys" "${p[@]}"

scenario "$(h "$c1" present)" "$(h NEW present)"
run "$c2" OTC_CONFIG_CHECK=0
p=()
[ "$(calls 'config plan')" = 0 ] || p+=("checked the settings although told not to")
check "OTC_CONFIG_CHECK=0: no settings check" "${p[@]}"

scenario "$(h "$c1" present)" "$(h NEW present)"
run "$c2" RAILWAY_TOKEN=
p=()
[ "$code" = 2 ] || p+=("exit $code, expected 2")
[ ! -e "$state/calls" ] || p+=("called Railway without a token")
check "no token: stops before anything" "${p[@]}"

# Mid-draft: waits for the draft to end, then deploys.
live() { printf '{"status":"ok","commit":"%s","models":"present","liveDrafts":%s}' "$1" "$2"; }
scenario "$(live "$c1" 2)" "$(h NEW present)"
(sleep 1.5; live "$c1" 0 >"$state/health.tmp"; mv "$state/health.tmp" "$state/health") &
ender=$!
run "$c2" OTC_DRAFT_POLL=0.2
wait "$ender"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
echo "$out" | grep -q "2 draft(s) under way" || p+=("should say it waits for the drafts under way")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload once the draft ended")
[ "$(echo "$out" | grep -n "under way" | tail -1 | cut -d: -f1)" -lt \
  "$(echo "$out" | grep -n "uploading" | cut -d: -f1)" ] || p+=("uploaded before the draft ended")
check "a draft under way: waits for it to end, then deploys" "${p[@]}"

# After the wait, a push-triggered run leaves the commit to the quiet-hour run (exit 3).
scenario "$(live "$c1" 1)" "$(h NEW present)"
run "$c2" OTC_DRAFT_POLL=0.2 OTC_DRAFT_WAIT=1
p=()
[ "$code" = 3 ] || p+=("exit $code, expected 3 (waiting for a quiet hour)")
echo "$out" | grep -q "quiet-hour run" || p+=("should say the quiet-hour run deploys it")
[ "$(calls 'railway up ')" = 0 ] || p+=("uploaded mid-draft")
check "a draft that never ends: a push run does not deploy, exit 3" "${p[@]}"

# The quiet-hour run (OTC_NIGHT=1).
scenario "$(live "$c1" 0)" "$(h NEW present)"
run "$c2" OTC_NIGHT=1 OTC_NIGHT_WAIT=1 OTC_DRAFT_POLL=0.2
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload")
check "quiet hour, zero drafts: deploys at once" "${p[@]}"

scenario "$(live "$c1" 3)" "$(h NEW present)"
run "$c2" OTC_NIGHT=1 OTC_NIGHT_WAIT=1 OTC_DRAFT_POLL=0.2
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
echo "$out" | grep -q "3 draft(s) still under way" || p+=("should say it goes ahead with 3")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload")
check "quiet hour, always 3 drafts: deploys after the short wait" "${p[@]}"

scenario "$(live "$c1" 5)" "$(h NEW present)"
run "$c2" OTC_NIGHT=1 OTC_NIGHT_WAIT=1 OTC_DRAFT_POLL=0.2
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0 (five is still allowed)")
check "quiet hour, exactly 5 drafts: deploys" "${p[@]}"

scenario "$(live "$c1" 50)" "$(h NEW present)"
run "$c2" OTC_NIGHT=1 OTC_NIGHT_WAIT=1 OTC_DRAFT_POLL=0.2
p=()
[ "$code" = 3 ] || p+=("exit $code, expected 3")
echo "$out" | grep -q "next night" || p+=("should say it tries again the next night")
[ "$(calls 'railway up ')" = 0 ] || p+=("uploaded with 50 drafts under way")
check "quiet hour, always 50 drafts: never deploys, exit 3" "${p[@]}"

scenario "$(live "$c1" 2)" "$(h NEW present)"
(sleep 1.5; live "$c1" 0 >"$state/health.tmp"; mv "$state/health.tmp" "$state/health") &
ender=$!
run "$c2" OTC_NIGHT=1 OTC_NIGHT_WAIT=30 OTC_DRAFT_POLL=0.2
wait "$ender"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(echo "$out" | grep -c "not deploying")" = 0 ] || p+=("should have deployed once the drafts ended")
check "quiet hour: drafts that end during the wait: deploys without going over the limit" "${p[@]}"

scenario "$(printf '{"status":"ok","commit":"%s","models":"present"}' "$c1")" "$(h NEW present)"
run "$c2" OTC_NIGHT=1 OTC_NIGHT_WAIT=1 OTC_DRAFT_POLL=0.2
p=()
[ "$code" = 3 ] || p+=("exit $code, expected 3: an unreadable count is not 'five or fewer'")
[ "$(calls 'railway up ')" = 0 ] || p+=("uploaded without knowing the count")
check "quiet hour, count not readable: does not deploy" "${p[@]}"

scenario "$(live "$c1" 1)" "$(h NEW present)"
run "$c2" OTC_FORCE=1 OTC_DRAFT_POLL=30
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
echo "$out" | grep -q "not waiting" || p+=("should say it does not wait")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload")
check "OTC_FORCE=1: deploys at once, even mid-draft" "${p[@]}"

for nonsense in '"two"' '-3' 'null' '1.5' 'true'; do
    scenario "$(live "$c1" "$nonsense")" "$(h NEW present)"
    run "$c2" OTC_DRAFT_POLL=0.2 OTC_DRAFT_WAIT=1
    p=()
    [ "$code" = 3 ] || p+=("exit $code, expected 3")
    echo "$out" | grep -q "doesn't say how many drafts" || p+=("should wait as for a draft")
    [ "$(calls 'railway up ')" = 0 ] || p+=("uploaded without knowing the count")
    check "liveDrafts $nonsense: waited on like a draft, then left to the quiet hour (issue #225)" "${p[@]}"
done

scenario "$(printf '{"status":"ok","commit":"%s","models":"present"}' "$c1")" "$(h NEW present)"
run "$c2" OTC_DRAFT_POLL=0.2 OTC_DRAFT_WAIT=1
p=()
echo "$out" | grep -q "doesn't say how many drafts" || p+=("a missing count should be waited on")
[ "$code" = 3 ] || p+=("exit $code, expected 3")
[ "$(calls 'railway up ')" = 0 ] || p+=("uploaded without knowing the count")
check "no liveDrafts at all: waited on like a draft" "${p[@]}"

# A server with a status token (issue #225).
scenario "$(live "$c1" 0)" "$(h NEW present)"
printf 'right-token' >"$state/status-token"
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
echo "$out" | grep -q "OTC_STATUS_TOKEN" || p+=("should name the missing secret")
[ ! -e "$state/calls" ] || p+=("called Railway")
check "details hidden and no status token: stops before uploading" "${p[@]}"

scenario "$(live "$c1" 0)" "$(h NEW present)"
printf 'right-token' >"$state/status-token"
run "$c2" OTC_STATUS_TOKEN=wrong-token
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ ! -e "$state/calls" ] || p+=("called Railway")
check "a wrong status token: stops before uploading" "${p[@]}"

scenario "$(live "$c1" 0)" "$(h NEW present)"
printf 'right-token' >"$state/status-token"
run "$c2" OTC_STATUS_TOKEN=right-token
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload")
echo "$out" | grep -q "right-token" && p+=("printed the token")
check "the right status token: deploys and checks the new server" "${p[@]}"

for bad in main "${c2:0:12}" "$(printf 'f%.0s' $(seq 1 40))"; do
    scenario "$(h "$c1" present)" "$(h NEW present)"
    run "$bad"
    p=()
    [ "$code" = 2 ] || p+=("exit $code, expected 2")
    [ ! -e "$state/calls" ] || p+=("called Railway")
    check "commit '$bad' (not a full id in this checkout): stops" "${p[@]}"
done

# --- a stopped server (Railway trial ended) brought back: #1021 ---------------------
# Nothing answers before the deploy; "none" makes the stand-in's server answer 503.
scenario none "$(h NEW missing)"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back a healthy restart with an empty disk")
[ "$(calls 'railway up ')" = 1 ] || p+=("expected one upload")
echo "$out" | grep -q "::warning::" || p+=("should print a GitHub warning")
echo "$out" | grep -q "railway-deploy.ps1 -Models" || p+=("should say how to load the models")
check "stopped server, empty disk: accepted without models, warns, no rollback" "${p[@]}"

scenario none "$(h NEW present)"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back")
echo "$out" | grep -q "::warning::" && p+=("warned although the models are there")
check "stopped server, disk kept: deployed as before, no warning" "${p[@]}"

scenario none "$(h NEW unreadable)"
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 1 ] || p+=("expected a rollback for unreadable models")
check "stopped server, models unreadable: still rolls back" "${p[@]}"

for disk in missing present; do
    scenario none "$(h NEW $disk)" 1
    run "$c2"
    p=()
    [ "$code" = 0 ] || p+=("exit $code, expected 0")
    [ "$(calls 'railway api')" = 0 ] || p+=("rolled back a server that answers")
    echo "$out" | grep -q "railway up exited 1" || p+=("should name the exit code of railway up")
    check "stopped server, models $disk, railway up exits 1: kept with a warning" "${p[@]}"
done

# Only a REMOVED deployment in the list: nothing to roll back to, exit must still be 0.
scenario none "$(h NEW missing)"
echo '[{"id":"dep-removed","status":"REMOVED"}]' >"$state/list"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway api')" = 0 ] || p+=("tried a rollback")
check "stopped server, empty disk, list holds only a REMOVED deployment: exit 0" "${p[@]}"

scenario none "$(h NEW missing)"
echo '[{"id":"dep-removed","status":"REMOVED"},{"id":"dep-old","status":"SUCCESS"}]' >"$state/list"
run "$c2"
p=()
[ "$code" = 0 ] || p+=("exit $code, expected 0")
[ "$(calls 'railway api')" = 0 ] || p+=("rolled back")
check "stopped server, empty disk, list holds REMOVED and SUCCESS: exit 0, no rollback" "${p[@]}"

# A live server before: a failed up still rolls back.
scenario "$(h "$c1" present)" "$(h NEW present)" 1
run "$c2"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 1 ] || p+=("expected a rollback when a server was live and up failed")
check "live server before, railway up failed: rolls back as today" "${p[@]}"

# Live with models then new without: rolls back (see above); same when it answered
# without saying ("unknown", the old-server test above). One failed request before a
# live server that had models must not switch the guard off:
scenario "$(h "$c1" present)" "$(h NEW missing)"
rm -f "$state/health"
(sleep 0.25; cp "$state/before-health" "$state/health") &
blip=$!
run "$c2"
wait "$blip"
p=()
[ "$code" = 1 ] || p+=("exit $code, expected 1")
[ "$(calls 'railway api')" = 1 ] || p+=("a failed first request switched the models guard off")
check "one failed health request, then a live server with models: still live, rolls back" "${p[@]}"

echo
if [ "$failures" -gt 0 ]; then
    echo "$failures ci-deploy check(s) failed"
    exit 1
fi
echo "all ci-deploy checks passed"
