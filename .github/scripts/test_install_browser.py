"""Tests for install-browser.sh: python3 .github/scripts/test_install_browser.py

The script runs with stand-ins for node, sudo and ldd first on PATH, so nothing is
installed and nothing outside a temporary folder changes."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("install-browser.sh")

# Installing packages ("install-deps", and apt-get for Chromium's font) reads the first
# package source: "hangs" never answers and leaves
# a package half unpacked, "broken" fails. Like apt, it refuses to go on after a half
# unpacked package until "dpkg --configure -a" has run.
PACKAGES = """
[ -e "$HOME/half-unpacked" ] && exit 100
case "$(head -1 "$APT_MIRRORS")" in
    hangs*) touch "$HOME/half-unpacked"; sleep 60 ;;
    broken*) exit 100 ;;
esac
"""
NODE = f"""#!/bin/bash
echo "node $*" >> "$CALLS"
if [ "$2" = install-deps ]; then
{PACKAGES}
fi
[ "$1" = tests/e2e/phone-font.mjs ] && [ -e "$HOME/wrong-font" ] && exit 1
exit 0
"""
APT = f"""#!/bin/bash
[ "$1" = update ] || {{ echo "cli.js apt $*" >> "$CALLS"; exit 0; }}
echo "cli.js apt update" >> "$CALLS"
{PACKAGES}
"""
DPKG = """#!/bin/bash
if [ -e "$HOME/locked" ]; then
    rm "$HOME/locked"
    echo "dpkg: error: dpkg database lock was locked by /usr/bin/dpkg process" >&2
    exit 2
fi
[ "$*" = "--configure -a" ] && rm -f "$HOME/half-unpacked"
"""
# The stand-in runs commands as this user, and leaves the machine's own apt files alone.
SUDO = """#!/bin/bash
case "$1" in grep|rm) exit 0 ;; esac
exec "$@"
"""
FONT = "apt install -y --no-install-recommends fonts-inter"
CHECK = "phone-font.mjs"


class InstallBrowser(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.stand_in("node", NODE)
        self.stand_in("sudo", SUDO)
        self.stand_in("dpkg", DPKG)
        self.stand_in("apt-get", APT)
        self.stand_in("ldd", "#!/bin/bash\necho 'libnss3.so => /lib/libnss3.so (0x1)'\n")
        self.browser = self.root / "browsers/chromium-1/chrome"
        self.browser.parent.mkdir(parents=True)
        self.browser.write_text("")

    def stand_in(self, name: str, text: str) -> None:
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)

    def run_script(self, engine: str, *sources: str) -> tuple[int, list[str], str]:
        mirrors, calls = self.root / "mirrors.txt", self.root / "calls.txt"
        mirrors.write_text("".join(f"{source}\n" for source in sources))
        calls.write_text("")
        done = subprocess.run(
            [str(SCRIPT), engine],
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "HOME": str(self.root),
                "CALLS": str(calls),
                "APT_MIRRORS": str(mirrors),
                "FONT_RULES": str(self.root),
                "APT_LIMIT_SECONDS": "1",
                "PLAYWRIGHT_BROWSERS_PATH": str(self.root / "browsers"),
            },
            capture_output=True,
            text=True,
            timeout=50,
        )
        asked = [re.sub(r"^.*(cli\.js |/)", "", line) for line in calls.read_text().splitlines()]
        return done.returncode, asked, done.stdout + done.stderr

    def test_chromium_gets_a_phone_like_font_first(self) -> None:
        code, asked, _ = self.run_script("chromium", "good")
        self.assertEqual((code, asked), (0, ["apt update", FONT, "install chromium", CHECK]))
        self.assertIn("Inter", (self.root / "56-phone-font.conf").read_text())

    def test_another_font_in_its_place_fails(self) -> None:
        (self.root / "wrong-font").touch()
        self.assertEqual(self.run_script("chromium", "good")[0], 1)

    def test_a_library_the_image_lacks_is_named(self) -> None:
        self.stand_in("ldd", "#!/bin/bash\necho 'libnss3.so => not found'\n")
        code, _, said = self.run_script("chromium", "good")
        self.assertEqual(code, 1)
        self.assertIn("libnss3.so => not found", said)

    def test_a_chromium_that_cannot_be_checked_fails(self) -> None:
        self.browser.unlink()
        code, _, said = self.run_script("chromium", "good")
        self.assertEqual(code, 1)
        self.assertIn("no Chromium program found", said)

    def test_webkit_takes_the_first_source_that_works(self) -> None:
        code, asked, _ = self.run_script("webkit", "good", "good")
        self.assertEqual((code, asked), (0, ["install-deps webkit", "install webkit"]))

    def test_a_source_that_hangs_or_fails_is_left_for_the_next(self) -> None:
        webkit = ["install-deps webkit"] * 2 + ["install webkit"]
        chromium = ["apt update"] * 2 + [FONT, "install chromium", CHECK]
        for engine, first, expected in (
            ("webkit", "hangs", webkit),
            ("webkit", "broken", webkit),
            ("chromium", "hangs", chromium),
        ):
            with self.subTest(engine=engine, first=first):
                began = time.monotonic()
                code, asked, _ = self.run_script(engine, first, "good")
                self.assertEqual(code, 0)
                self.assertEqual(asked, expected)
                self.assertLess(time.monotonic() - began, 30)

    def test_a_dpkg_still_at_work_is_waited_for(self) -> None:
        (self.root / "locked").touch()
        code, asked, _ = self.run_script("webkit", "hangs", "good")
        self.assertEqual((code, asked[-1]), (0, "install webkit"))

    def test_no_source_that_works_fails_the_job(self) -> None:
        for sources in (("hangs", "broken"), ("broken",)):
            with self.subTest(sources=sources):
                code, asked, _ = self.run_script("webkit", *sources)
                self.assertNotEqual(code, 0)
                self.assertNotIn("install webkit", asked)

    def test_an_unknown_browser_is_refused(self) -> None:
        self.assertEqual(self.run_script("firefox")[0], 2)


if __name__ == "__main__":
    unittest.main()
