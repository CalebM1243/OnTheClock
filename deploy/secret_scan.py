#!/usr/bin/env python3
"""Fails when a tracked file holds something that looks like a real secret.

    secret_scan.py [PATH ...]     # .github/workflows/secret-scan.yml, every push and PR

The repository is public and about twenty threads commit to it, some from captured
ESPN pages and real server answers. A key, a token or an ESPN login cookie pasted into
a fixture is public the moment it is pushed, and removing it later leaves it in the
history. This reads every tracked file (or the paths given) for a few high-signal shapes:

- Anthropic, GitHub, AWS, Google API, Slack and Railway keys, private-key blocks;
- this server's own account keys (``otc_`` followed by 30+ characters);
- an ESPN login cookie (``espn_s2`` with a long value, ``SWID`` with a full id);
- a Google OAuth client id.

Fakes in tests are listed in :data:`KNOWN_FAKES` by their exact text: a change that
adds a new fake adds it there, with the test it belongs to, so each one is a decision.
Files that cannot hold text (images, lock files) are skipped. Standard library only.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS: dict[str, re.Pattern[str]] = {
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    "this server's account key": re.compile(r"\botc_[A-Za-z0-9_-]{30,}"),
    "GitHub token": re.compile(
        r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    ),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "ESPN espn_s2 cookie": re.compile(r"espn_s2\s*[=:]\s*[\"']?[A-Za-z0-9%+/]{60,}"),
    "ESPN SWID cookie": re.compile(
        r"SWID\s*[=:]\s*[\"']?\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}"
    ),
    "Google OAuth client id": re.compile(
        r"\b[0-9]{8,}-[0-9a-z]{20,}\.apps\.googleusercontent\.com"
    ),
}

# Exact text of fakes in tests: (matched text) -> where it belongs.
KNOWN_FAKES: dict[str, str] = {
    "sk-ant-api03-SECRETSECRETSECRET": "backend/tests/unit/test_live_news.py (a key that must not be logged)",
    "otc_live_0123456789abcdef0123456789abcdef": "clients/tests/diagnostics.test.ts (a key that must be hidden)",
    "SWID={11111111-1111-4111-8111-111111111111}": "clients/tests/espn-history.test.ts",
    "SWID={11111111-0000-4000-8000-ABCDEFABCDEF}": "clients/tests/espn-waivers.test.ts",
    "SWID={1A2B3C4D-1111-2222-3333-444455556666}": "clients/tests/espn-live-checks.test.ts",
    "SWID={00000000-0000-4000-8000-000000000001}": "clients/scripts/espn-league-capture.mjs (sample owner)",
}
SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".zip", ".lock")
SKIP_NAMES = ("package-lock.json", "uv.lock")
# The scanner and its test hold one made-up example of each shape, on purpose.
SELF = ("deploy/secret_scan.py", "deploy/tests/test_secret_scan.py")
MAX_BYTES = 5_000_000


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], check=True, capture_output=True, timeout=60
    ).stdout
    return [name for name in out.decode().split("\0") if name]


def scan_text(name: str, text: str) -> list[str]:
    """Findings in one file's text, as ``path:line: kind`` (never the secret itself)."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind, pattern in PATTERNS.items():
            for match in pattern.finditer(line):
                if re.sub(r"[\s\"']", "", match.group(0)) in KNOWN_FAKES:
                    continue
                found.append(f"{name}:{number}: {kind}")
    return found


def scan(paths: list[str]) -> list[str]:
    findings = []
    for name in paths:
        base = name.rsplit("/", 1)[-1]
        if name in SELF or name.endswith(SKIP_SUFFIXES) or base in SKIP_NAMES:
            continue
        path = Path(name)
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        findings += scan_text(name, text)
    return findings


def main(argv: list[str]) -> int:
    paths = argv or tracked_files()
    findings = scan(paths)
    if findings:
        print("Something that looks like a real secret is in the repository (the text is")
        print("not shown here). If it is real, rotate it now: it is public once pushed.")
        print("If it is a fake in a test, add its exact text to KNOWN_FAKES in")
        print("deploy/secret_scan.py with the test it belongs to.")
        for finding in findings:
            print(f"::error file={finding.split(':')[0]},line={finding.split(':')[1]}::{finding}")
        return 1
    print(f"secret scan: {len(paths)} files, nothing found")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
