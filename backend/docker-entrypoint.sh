#!/bin/sh
# Runs the image's command as the unprivileged "app" user, with defaults for what a
# deploy brought along in /app/bundle (docs/DEPLOY.md).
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

bundle=/app/bundle
if [ -z "${ONTHECLOCK_MODELS_DIR:-}" ] && [ -d "$bundle/models" ]; then
    export ONTHECLOCK_MODELS_DIR="$bundle/models"
fi
if [ -z "${ONTHECLOCK_RESEARCH_DIR:-}" ] && [ -d "$bundle/research" ]; then
    export ONTHECLOCK_RESEARCH_DIR="$bundle/research"
fi
if [ -z "${ONTHECLOCK_PROFILE_EXCLUSIONS_FILE:-}" ] && [ -f "$bundle/profile_exclusions" ]; then
    export ONTHECLOCK_PROFILE_EXCLUSIONS_FILE="$bundle/profile_exclusions"
fi

exec "$@"
