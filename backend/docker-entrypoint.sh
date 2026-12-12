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
# the image at /app/bundle. A deploy from the operator's PC brings them, with a MANIFEST;
# an automatic deploy from CI brings none (they are never committed). So the server keeps
# the last PC deploy's bundle on the volume and uses it whenever the image has none.
bundle="${ONTHECLOCK_BUNDLE_DIR:-/app/bundle}"
kept="${ONTHECLOCK_DATA_DIR:-/data}/bundle"

keep_bundle() {  # copy the image's bundle to the volume, replacing the kept one whole
    tmp="$kept.new"
    rm -rf "$tmp" "$kept.old" &&
        cp -R "$bundle" "$tmp" &&
        { [ ! -e "$kept" ] || mv "$kept" "$kept.old"; } &&
        mv "$tmp" "$kept" &&
        { rm -rf "$kept.old" 2>/dev/null || true; }
}

source_dir=$bundle
if [ -f "$bundle/MANIFEST" ]; then
    if [ -d "$(dirname "$kept")" ] && [ -w "$(dirname "$kept")" ]; then
        # A failed copy (a full volume, say) must not stop the server: it still serves
        # the image's own bundle, and the next deploy tries again.
        if keep_bundle; then
            echo "deploy bundle kept on the volume ($(tr '\n' ' ' <"$bundle/MANIFEST"))"
        else
            echo "WARNING: could not keep the deploy bundle on the volume" >&2
            rm -rf "$kept.new"
            [ -e "$kept" ] || [ ! -e "$kept.old" ] || mv "$kept.old" "$kept" || true
        fi
    elif [ -d "$(dirname "$kept")" ]; then
        echo "WARNING: the volume is not writable: the deploy bundle is not kept" >&2
    fi
elif [ -f "$kept/MANIFEST" ]; then
    source_dir=$kept
    echo "using the deploy bundle kept on the volume ($(tr '\n' ' ' <"$kept/MANIFEST"))"
elif [ -f "$kept.old/MANIFEST" ]; then
    # A start that stopped between the two renames above left the bundle here.
    source_dir="$kept.old"
    echo "using the deploy bundle kept on the volume, from an interrupted swap"
fi

if [ -z "${ONTHECLOCK_MODELS_DIR:-}" ] && [ -d "$source_dir/models" ]; then
    export ONTHECLOCK_MODELS_DIR="$source_dir/models"
fi
if [ -z "${ONTHECLOCK_RESEARCH_DIR:-}" ] && [ -d "$source_dir/research" ]; then
    export ONTHECLOCK_RESEARCH_DIR="$source_dir/research"
fi
if [ -z "${ONTHECLOCK_PROFILE_EXCLUSIONS_FILE:-}" ] && [ -f "$source_dir/profile_exclusions" ]; then
    export ONTHECLOCK_PROFILE_EXCLUSIONS_FILE="$source_dir/profile_exclusions"
fi
# The commit is the image's own, never the volume's: it says which code is running.
if [ -z "${ONTHECLOCK_DEPLOYED_COMMIT:-}" ] && [ -f "$bundle/commit" ]; then
    ONTHECLOCK_DEPLOYED_COMMIT="$(head -c 64 "$bundle/commit")"
    export ONTHECLOCK_DEPLOYED_COMMIT
fi

exec "$@"
