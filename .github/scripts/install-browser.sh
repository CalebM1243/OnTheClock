#!/usr/bin/env bash
# Installs the browser a job's checks run in: install-browser.sh chromium|webkit
# (from clients/, after npm ci).
#
# "playwright-core install --with-deps" runs "apt-get update" first. The package mirror
# next to GitHub's runners sometimes stops answering in the middle of a file, and apt then
# waits without an end: 12 jobs in three days (22-25 December) sat there until their time
# limit and failed, though nothing was wrong with the commit.
#
# Each package source gets a time limit, and a source that passes it is left for the next
# one in the image's own list.
#
# Chromium: every library it needs is on the runner image already, but not its fonts. Our
# text is in the device's own font, and without them the image draws it wider than phones
# do: team names were cut and pages ran off the side on GitHub only. A library that a
# later image lacks is named here, not left to a browser that won't start.
#
# WebKit needs about 200 packages.
set -euo pipefail

engine="${1:?usage: install-browser.sh chromium|webkit}"
limit="${APT_LIMIT_SECONDS:-100}"
mirrors="${APT_MIRRORS:-/etc/apt/apt-mirrors.txt}"
cli="node_modules/playwright-core/cli.js"

packages_from_one() {
    # As root, so that "timeout" can end apt too: a package manager left running would
    # hold the lock the second go needs.
    sudo env "PATH=$PATH" timeout -k 10 "$limit" node "$cli" install-deps "$engine"
}

packages() {
    # packages.microsoft.com has answered 403, and nothing here comes from it.
    sudo grep -rl packages.microsoft.com /etc/apt/sources.list.d 2>/dev/null \
        | xargs -r sudo rm -f || true
    if ! packages_from_one; then
        if [ "$(cat "$mirrors" 2>/dev/null | wc -l)" -lt 2 ]; then
            echo "::error::the packages could not be installed, and there is no other source"
            exit 1
        fi
        echo "The nearest package source failed or stopped answering; on to the next one:"
        sudo sed -i 1d "$mirrors"
        cat "$mirrors"
        # A time limit that ran out while packages were being unpacked leaves them half
        # done, and apt then refuses to install anything until they are finished.
        sudo env DEBIAN_FRONTEND=noninteractive timeout -k 10 60 dpkg --configure -a || true
        packages_from_one
    fi
}

case "$engine" in
    chromium)
        packages
        node "$cli" install chromium
        programs=$(find "${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}" -type f \
            \( -name chrome -o -name chrome-headless-shell \))
        if [ -z "$programs" ]; then
            echo "::error::no Chromium program found after the install: was it renamed?"
            exit 1
        fi
        missing=$(xargs -d '\n' ldd <<<"$programs" | grep "not found" | sort -u || true)
        if [ -n "$missing" ]; then
            echo "::error::Chromium needs libraries this runner image lacks: install them here"
            echo "$missing"
            exit 1
        fi
        ;;
    webkit)
        packages
        node "$cli" install webkit
        ;;
    *)
        echo "unknown browser: $engine" >&2
        exit 2
        ;;
esac
