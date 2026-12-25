#!/bin/sh
# Runs the image's command as the unprivileged "app" user, with defaults for what a
# deploy brought along (docs/DEPLOY.md, "What a deploy brings along").
set -eu

if [ "$(id -u)" = "0" ]; then
    # Railway mounts volumes as root: give the data folder to the app user, then drop
    # root for good (no-new-privs: nothing it runs can gain privileges back).
    data="${ONTHECLOCK_DATA_DIR:-/data}"
    if [ -d "$data" ]; then
        chown -R app:app "$data"
        chmod 700 "$data"
    fi
    export HOME=/home/app
    exec setpriv --reuid=app --regid=app --init-groups --no-new-privs -- "$0" "$@"
fi

# What a deploy brought along (models, research, the profile exclusion list) lives in
# the image at /app/bundle. A deploy from the operator's PC brings them, with a MANIFEST
# and a DEPLOY_ID; an automatic deploy from CI brings none (they are never committed).
# The server keeps the bundle on the volume and always serves the kept copy, so a deploy
# that brings none keeps it, and new models can replace it there without a deploy
# (/api/v1/admin/models). docs/DEPLOY.md, "What a deploy brings along".
bundle="${ONTHECLOCK_BUNDLE_DIR:-/app/bundle}"
kept="${ONTHECLOCK_DATA_DIR:-/data}/bundle"
volume="$(dirname "$kept")"

keep_bundle() {  # copy the image's bundle to the volume, replacing the kept one whole
    tmp="$kept.new"
    rm -rf "$tmp" "$kept.old" &&
        cp -R "$bundle" "$tmp" &&
        { [ ! -e "$kept" ] || mv "$kept" "$kept.old"; } &&
        mv "$tmp" "$kept" &&
        { rm -rf "$kept.old" 2>/dev/null || true; }
}

# Whether this image's bundle is already the kept one. A restart or a redeploy of the
# same image must not copy it again: models uploaded since then would be lost. A bundle
# without a DEPLOY_ID (an older deploy script) is copied every time, as before.
already_kept() {
    [ -f "$bundle/DEPLOY_ID" ] && [ -f "$kept/DEPLOY_ID" ] &&
        [ "$(cat "$bundle/DEPLOY_ID")" = "$(cat "$kept/DEPLOY_ID")" ]
}

source_dir=$bundle
if [ -d "$volume" ] && [ -w "$volume" ]; then
    if [ ! -e "$kept" ] && [ -f "$kept.old/MANIFEST" ]; then
        # A start that stopped between the two renames in keep_bundle left it here.
        if mv "$kept.old" "$kept"; then echo "deploy bundle restored from an interrupted swap"; fi
    fi
    source_dir=$kept
    if [ -f "$bundle/MANIFEST" ] && ! already_kept; then
        # A failed copy (a full volume, say) must not stop the server: it serves the
        # image's own bundle, and the next start tries again.
        if keep_bundle; then
            echo "deploy bundle kept on the volume ($(tr '\n' ' ' <"$bundle/MANIFEST"))"
        else
            echo "WARNING: could not keep the deploy bundle on the volume" >&2
            rm -rf "$kept.new"
            [ -e "$kept" ] || [ ! -e "$kept.old" ] || mv "$kept.old" "$kept" || true
            source_dir=$bundle
        fi
    elif [ -f "$kept/MANIFEST" ]; then
        echo "using the deploy bundle kept on the volume ($(tr '\n' ' ' <"$kept/MANIFEST"))"
    fi
elif [ -d "$volume" ]; then
    echo "WARNING: the volume is not writable: the deploy bundle is not kept" >&2
fi

if [ -z "${ONTHECLOCK_MODELS_DIR:-}" ]; then
    if [ "$source_dir" = "$kept" ]; then
        # Even before it exists: an upload through the API creates it.
        export ONTHECLOCK_MODELS_DIR="$kept/models"
        export ONTHECLOCK_MODEL_UPLOADS=1
    elif [ -d "$source_dir/models" ]; then
        export ONTHECLOCK_MODELS_DIR="$source_dir/models"
    fi
fi
if [ -z "${ONTHECLOCK_RESEARCH_DIR:-}" ] && [ -d "$source_dir/research" ]; then
    export ONTHECLOCK_RESEARCH_DIR="$source_dir/research"
fi
if [ -z "${ONTHECLOCK_PROFILE_EXCLUSIONS_FILE:-}" ]; then
    if [ -f "$source_dir/profile_exclusions" ]; then
        export ONTHECLOCK_PROFILE_EXCLUSIONS_FILE="$source_dir/profile_exclusions"
    else
        # No list was deployed: the volume's own (an empty list until someone asks to
        # be left out), so managers' past drafts are used. Without any list the server
        # would read nobody's past drafts (sessions/history.py). Its salt goes beside it
        # and is made only when the first entry is added.
        export ONTHECLOCK_PROFILE_EXCLUSIONS_FILE="${ONTHECLOCK_DATA_DIR:-/data}/profile_exclusions"
        if [ -z "${ONTHECLOCK_PROFILE_SALT_FILE:-}" ] && [ -z "${ONTHECLOCK_PROFILE_SALT:-}" ]; then
            export ONTHECLOCK_PROFILE_SALT_FILE="${ONTHECLOCK_DATA_DIR:-/data}/profile_salt"
        fi
    fi
fi
# Draft rewinds keep each season's Sleeper stats and the operator's packs on the
# volume (docs/REWIND.md).
if [ -z "${ONTHECLOCK_REWIND_DIR:-}" ] && [ -d "$volume" ] && [ -w "$volume" ]; then
    export ONTHECLOCK_REWIND_DIR="$volume/rewind"
fi
# In-season captures of Sleeper (docs/CAPTURES.md) are kept on the volume, so they
# outlive deploys; without a writable volume nothing is captured.
if [ -z "${ONTHECLOCK_CAPTURES_DIR:-}" ] && [ -d "$volume" ] && [ -w "$volume" ]; then
    export ONTHECLOCK_CAPTURES_DIR="$volume/captures"
fi
# Copies of Sleeper's projections and player list, so a restart while Sleeper is down
# still has them (docs/DEPLOY.md).
if [ -z "${ONTHECLOCK_KEPT_DIR:-}" ] && [ -d "$volume" ] && [ -w "$volume" ]; then
    export ONTHECLOCK_KEPT_DIR="$volume/kept"
fi
# The dashboard's scripts of earlier versions, so pages opened before an update go on
# working (docs/DEPLOY.md).
if [ -z "${ONTHECLOCK_EARLIER_ASSETS_DIR:-}" ] && [ -d "$volume" ] && [ -w "$volume" ]; then
    export ONTHECLOCK_EARLIER_ASSETS_DIR="$volume/earlier_assets"
fi
# The files behind the stand-in for Sleeper's weekly numbers (docs/WAIVERS.md).
if [ -z "${ONTHECLOCK_OWN_WEEK_DIR:-}" ] && [ -d "$volume" ] && [ -w "$volume" ]; then
    export ONTHECLOCK_OWN_WEEK_DIR="$volume/own_week"
fi
# The commit is the image's own, never the volume's: it says which code is running.
if [ -z "${ONTHECLOCK_DEPLOYED_COMMIT:-}" ] && [ -f "$bundle/commit" ]; then
    ONTHECLOCK_DEPLOYED_COMMIT="$(head -c 64 "$bundle/commit")"
    export ONTHECLOCK_DEPLOYED_COMMIT
fi

exec "$@"
