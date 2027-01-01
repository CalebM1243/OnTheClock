#!/usr/bin/env bash
# Deploys one commit's code to Railway from CI, checks that the new server answers, and
# rolls back to the deployment that was live before if it does not.
#
# Code only: the models and research findings are never committed, so this uploads no
# bundle. The server serves the ones the last deploy from the PC
# (deploy/railway-deploy.ps1) kept on its volume (docs/DEPLOY.md, "Automatic deploys").
#
#   RAILWAY_TOKEN=<project token> OTC_URL=https://<domain> OTC_COMMIT=<full sha> \
#       deploy/ci-deploy.sh
#
# Settings (environment):
#   RAILWAY_TOKEN        a Railway project token for the production environment (required)
#   OTC_URL              the server's address, for /healthz (required)
#   OTC_COMMIT           the full commit id to deploy; it must be in this checkout (required)
#   OTC_SERVICE          the Railway service (default OnTheClock)
#   OTC_UP_TIMEOUT       seconds for the upload and build (default 1200)
#   OTC_HEALTH_TIMEOUT   seconds for the new server to answer /healthz (default 300)
#   OTC_POLL_SECONDS     seconds between /healthz looks (default 5)
#   OTC_DRAFT_WAIT       seconds to wait at most while the live server says drafts are
#                        under way (default 900: 15 minutes, short so that a waiting push run does not hold
#                        the quiet-hour run back in the workflow's one queue). Then it does NOT deploy:
#                        it exits 3 and leaves the commit to the quiet-hour run (OTC_NIGHT),
#                        so an update never lands at a random hour in a busy season.
#   OTC_DRAFT_POLL       seconds between those looks (default 60)
#   OTC_BEFORE_TRIES     how many times to ask /healthz before the deploy, while nothing
#                        answers, before believing that nothing was running (default 6)
#   OTC_BEFORE_WAIT      seconds between those looks (default 12: about a minute in all)
#   OTC_NIGHT            1: this is the scheduled quiet-hour run (4:17 AM Central,
#                        .github/workflows/deploy.yml). It waits OTC_NIGHT_WAIT for zero
#                        drafts, then deploys anyway if OTC_NIGHT_MAX or fewer are under
#                        way (a count it cannot read never counts), else exits 3 to try
#                        again the next night (default 0)
#   OTC_NIGHT_WAIT       seconds the quiet-hour run waits for zero drafts (default 1200)
#   OTC_NIGHT_MAX        most drafts the quiet-hour run deploys over (default 5)
#   OTC_FORCE            1: deploy at once, even mid-draft (default 0)
#   OTC_CONFIG_CHECK     1: stop if the service's settings differ from .railway/railway.ts
#                        (needs `npm ci --prefix .railway` first); 0: skip (default 1)
#   OTC_STATUS_TOKEN     the server's ONTHECLOCK_STATUS_TOKEN, sent to /healthz for its
#                        details (commit, models, drafts under way). Needed once the
#                        server has one: without it the deploy stops before uploading.
#   RAILWAY_BIN          the Railway CLI (default railway; the tests use a stand-in)
#
# Exit status: 0 deployed and healthy (or nothing to do), 1 failed (rolled back when the
# new server was the one answering), 2 bad settings, 3 not deployed: drafts are still under
# way (wait for the quiet-hour run; in that run itself, for the next night). Every wait
# is bounded.
set -euo pipefail

railway="${RAILWAY_BIN:-railway}"
service="${OTC_SERVICE:-OnTheClock}"
up_timeout="${OTC_UP_TIMEOUT:-1200}"
health_timeout="${OTC_HEALTH_TIMEOUT:-300}"
poll="${OTC_POLL_SECONDS:-5}"
config_check="${OTC_CONFIG_CHECK:-1}"
draft_wait="${OTC_DRAFT_WAIT:-900}"
draft_poll="${OTC_DRAFT_POLL:-60}"
before_tries="${OTC_BEFORE_TRIES:-6}"
before_wait="${OTC_BEFORE_WAIT:-12}"
night="${OTC_NIGHT:-0}"
night_wait="${OTC_NIGHT_WAIT:-1200}"
night_max="${OTC_NIGHT_MAX:-5}"

say() { echo "ci-deploy: $*"; }
die() { echo "ci-deploy: $*" >&2; exit "${2:-1}"; }

[ -n "${RAILWAY_TOKEN:-}" ] || die "RAILWAY_TOKEN is not set" 2
[ -n "${OTC_URL:-}" ] || die "OTC_URL is not set" 2
url="${OTC_URL%/}"
commit="$(printf '%s' "${OTC_COMMIT:-}" | tr 'A-F' 'a-f')"
[[ "$commit" =~ ^[0-9a-f]{40,64}$ ]] || die "OTC_COMMIT must be a full commit id" 2
git cat-file -e "$commit^{commit}" 2>/dev/null || die "commit $commit is not in this checkout" 2
short="${commit:0:12}"

# The status token goes in a header file, so it never shows in a process list.
auth_file="$(mktemp)"
chmod 600 "$auth_file"
trap 'rm -f "$auth_file"' EXIT
if [ -n "${OTC_STATUS_TOKEN:-}" ]; then
    printf 'Authorization: Bearer %s\n' "$OTC_STATUS_TOKEN" >"$auth_file"
fi
healthz() { curl -fsS -m 10 -H @"$auth_file" "$url/healthz" 2>/dev/null; }

# health: "<commit> <models> <status>" from /healthz, or nothing if it does not answer.
# "hidden" for the commit: the server shows its details only with a status token.
health() {
    healthz | python3 -c '
import json, sys
try:
    body = json.load(sys.stdin)
    # Only a status: the details are hidden (an old server without "commit" says more).
    commit = body.get("commit", "hidden" if set(body) == {"status"} else "unknown")
    print(commit, body.get("models", "unknown"), body.get("status", "?"))
except Exception:
    pass
' || true
}

# live_drafts: how many drafts under way the live server follows; "unknown" when it
# answers but doesn't say (the count hidden, or not a count): then the deploy waits, as
# for a draft (issue #225). 0 when it doesn't answer at all: nothing to interrupt.
live_drafts() {
    local body
    body="$(healthz)" || { echo 0; return; }
    printf '%s' "$body" | python3 -c '
import json, sys
try:
    count = json.load(sys.stdin).get("liveDrafts")
except Exception:
    count = None
ok = isinstance(count, int) and not isinstance(count, bool) and count >= 0
print(count if ok else "unknown")
'
}

# wait_for COMMIT SECONDS: until /healthz says COMMIT runs and is ok; prints its line.
wait_for() {
    local want="$1" deadline=$((SECONDS + $2)) line=""
    while :; do
        line="$(health)"
        if [ "${line%% *}" = "$want" ] && [ "${line##* }" = ok ]; then
            echo "$line"
            return 0
        fi
        [ "$SECONDS" -lt "$deadline" ] || break
        sleep "$poll"
    done
    echo "$line"
    return 1
}

# --- 1. what is live now ------------------------------------------------------------
# One failed request must not pass for "nothing was running" (that would switch the
# models guard in step 5 off), so ask a few times over about a minute first.
before=""
for ((try = 1; try <= before_tries; try++)); do
    before="$(health)"
    [ -z "$before" ] || break
    [ "$try" -ge "$before_tries" ] || sleep "$before_wait"
done
before_commit="${before%% *}"
before_models="$(echo "$before" | awk '{print $2}')"
if [ -z "$before" ]; then
    say "the live server did not answer /healthz in $before_tries looks (stopped?); deploying anyway (nothing to roll back to that works)"
else
    say "live now: commit ${before_commit:0:12}, models $before_models"
fi
if [ "$before_commit" = hidden ]; then
    die "the live server shows its /healthz details only with its status token: set the GitHub secret OTC_STATUS_TOKEN to its ONTHECLOCK_STATUS_TOKEN (docs/MONITORING.md); nothing was deployed"
fi
if [ "$before_commit" = "$commit" ]; then
    say "commit $short is already live; nothing to do"
    exit 0
fi
if [[ "$before_commit" =~ ^[0-9a-f]{40,64}$ ]] && git cat-file -e "$before_commit^{commit}" 2>/dev/null \
    && git merge-base --is-ancestor "$commit" "$before_commit"; then
    say "the live commit ${before_commit:0:12} is newer than $short; not going back"
    exit 0
fi

# --- 1b. not mid-draft ---------------------------------------------------------------
# A deploy restarts the server (and with a volume, Railway stops the old one before the
# new one starts): everyone drafting loses their board and advice until it is back. So
# wait while the live server says a draft is under way. After the wait, a push-triggered
# run does not deploy (exit 3): the quiet-hour run does, at 4:17 AM Central.
if [ "${OTC_FORCE:-0}" = 1 ]; then
    say "OTC_FORCE=1: not waiting for drafts under way"
else
    if [ "$night" = 1 ]; then limit="$night_wait"; else limit="$draft_wait"; fi
    draft_deadline=$((SECONDS + limit))
    while :; do
        drafting="$(live_drafts)"
        [ "$drafting" = unknown ] || [ "$drafting" -gt 0 ] || break
        if [ "$SECONDS" -ge "$draft_deadline" ]; then
            if [ "$night" = 1 ]; then
                if [ "$drafting" != unknown ] && [ "$drafting" -le "$night_max" ]; then
                    say "quiet-hour run: $drafting draft(s) still under way after ${limit}s, at most $night_max: deploying"
                    break
                fi
                say "quiet-hour run: $drafting draft(s) still under way after ${limit}s (more than $night_max, or not counted); not deploying, the next night's run tries again"
            else
                say "$drafting draft(s) still under way after ${limit}s; not deploying now, the quiet-hour run (4:17 AM Central) deploys the newest commit. For an urgent fix: Actions, deploy, Run workflow, tick the force box"
            fi
            exit 3
        fi
        if [ "$drafting" = unknown ]; then
            say "the live server doesn't say how many drafts are under way (is OTC_STATUS_TOKEN right?); waiting as for a draft (a look every ${draft_poll}s, ${limit}s at most)"
        else
            say "$drafting draft(s) under way on the live server; waiting for them to end (a look every ${draft_poll}s, ${limit}s at most)"
        fi
        sleep "$draft_poll"
    done
fi

# --- 2. the service's settings ------------------------------------------------------
if [ "$config_check" = 1 ]; then
    set +e
    # The railway SDK checks the CLI's version by running "$_ --version", and under
    # timeout $_ would be timeout itself, so the plan always failed. env sets it.
    railway_path="$(command -v "$railway" || echo "$railway")"
    timeout 180 env _="$railway_path" "$railway_path" config plan --detailed-exit-code
    plan=$?
    set -e
    case "$plan" in
        0) say "service settings match .railway/railway.ts" ;;
        2) die "the service's settings differ from .railway/railway.ts (plan above). Apply them from the PC (deploy/railway-deploy.ps1 -ApplyConfig), then re-run this job." 2 ;;
        *) say "WARNING: could not check the service's settings (railway config plan exit $plan); deploying anyway" ;;
    esac
fi

# --- 3. the deployment to roll back to ----------------------------------------------
previous="$(timeout 60 "$railway" deployment list --service "$service" --json --limit 20 2>/dev/null | python3 -c '
import json, sys
try:
    for d in json.load(sys.stdin):
        if d.get("status") == "SUCCESS":
            print(d["id"])
            break
except Exception:
    pass
' || true)"
if [ -n "$previous" ]; then
    say "deployment to roll back to if needed: $previous"
else
    say "WARNING: found no live deployment to roll back to"
fi

# --- 4. upload the commit's code ----------------------------------------------------
staging="$(mktemp -d)"
trap 'rm -rf "$staging" "$auth_file"' EXIT
git -c core.autocrlf=false archive --format=tar "$commit" | tar -xf - -C "$staging"
mkdir -p "$staging/deploy/bundle"
# Only the commit: no MANIFEST, so the server keeps the bundle on its volume.
echo "$commit" >"$staging/deploy/bundle/commit"
say "uploading commit $short to service $service"
set +e
timeout "$up_timeout" "$railway" up "$staging" --path-as-root --no-gitignore --ci \
    --service "$service" --message "CI deploy of commit $short"
up=$?
set -e
[ "$up" = 0 ] || say "railway up failed (exit $up)"

# --- 5. is the new server the one answering, and healthy? ---------------------------
problem=""
if after="$(wait_for "$commit" "$health_timeout")"; then
    after_models="$(echo "$after" | awk '{print $2}')"
    # No models is only accepted when the live server had none either (a new service);
    # an older server that does not say ("unknown") is taken to have had them. It is
    # also accepted when nothing answered before the deploy (a stopped server, e.g. a
    # Railway trial that ended, brought back with an empty disk): rolling that back
    # would take the site down again. Only "missing" counts: "unreadable" is still a fault.
    # The same goes for a failing exit of "railway up" (a dropped log stream, say) when
    # nothing was running before: the wanted commit answers, and a rollback has nothing
    # better to go back to.
    if [ -z "$before" ] && { [ "$after_models" = missing ] || [ "$after_models" = present ]; }; then
        if [ "$up" != 0 ]; then
            echo "::warning::railway up exited $up, but nothing was running before and the new server answers /healthz on commit $short, so it is kept."
            say "WARNING: railway up exited $up, but the new server answers as commit $short and nothing was running before; keeping it"
        fi
        if [ "$after_models" = missing ]; then
            echo "::warning::The server is back, but its disk looks new (no models). Load the models once from the PC: deploy/railway-deploy.ps1 -Models <folder>. Then sign in again, turn phone alerts on again, and open each ESPN league once (docs/DEPLOY.md, 'Server back with an empty disk')."
            say "WARNING: nothing answered before this deploy and the new server is healthy on commit $short, but has no models (a new disk?). Accepted, no rollback. Load them once from the PC: deploy/railway-deploy.ps1 -Models <folder>"
        fi
        say "deployed commit $short: /healthz ok, models $after_models"
        exit 0
    elif [ "$after_models" != present ] && [ "$before_models" != missing ]; then
        problem="the new server has no models (the live one had them). Deploy from the PC once with -Models to keep them on the volume (docs/DEPLOY.md, 'Automatic deploys')"
    elif [ "$up" != 0 ]; then
        problem="railway up failed although the new server answers"
    else
        if [ "$after_models" != present ]; then
            say "WARNING: the server has no models. Deploy them once from the PC: deploy/railway-deploy.ps1 -Models <folder>"
        fi
        say "deployed commit $short: /healthz ok, models $after_models"
        exit 0
    fi
elif [ "${after%% *}" = "$before_commit" ] && [ -n "$before" ]; then
    # Railway keeps the old deployment live when the new one fails its build or its
    # health check: nothing to roll back.
    die "commit $short did not go live; the previous server (${before_commit:0:12}) is still answering. See the build log above."
else
    problem="the server does not answer /healthz as commit $short (last answer: '${after:-none}')"
fi

# --- 6. roll back ----------------------------------------------------------------
say "PROBLEM: $problem"
[ -n "$previous" ] || die "no earlier deployment to roll back to: roll back in Railway (service, Deployments, an earlier one, Redeploy)"
say "rolling back to deployment $previous"
# shellcheck disable=SC2016 # GraphQL variables, not shell ones
if ! timeout 60 "$railway" api 'mutation Rollback($id: String!) { deploymentRollback(id: $id) }' \
    --raw-var "id=$previous" --compact; then
    die "the rollback request failed: roll back in Railway (service, Deployments, $previous, Redeploy)"
fi
if [ -n "$before" ] && back="$(wait_for "$before_commit" "$health_timeout")"; then
    die "rolled back: commit ${before_commit:0:12} answers again ($back). Commit $short was NOT deployed."
fi
die "rolled back to $previous, but /healthz has not confirmed it yet: check the service in Railway"
