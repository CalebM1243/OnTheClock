#!/usr/bin/env python3
"""Fails when a tracked file holds something that looks like a real secret.

    secret_scan.py [PATH ...]            # every tracked file (or the paths given)
    secret_scan.py --history BASE HEAD   # every line the commits in BASE..HEAD added

.github/workflows/secret-scan.yml runs both on every pull request, the first on pushes to main.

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

UUID = r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
COOKIE_VALUE = r"[A-Za-z0-9%+/_=-]{60,}"
# A name, then "=" or ":" (JSON, Python dict, env and Cookie header forms), optional quotes.
NAMED = r"[\"']?\s*[=:]\s*[\"']?"
# A Chrome cookie object: {"name":"espn_s2", ..., "value":"..."}, the value within 200 characters.
PAIRED = r"[\"']name[\"']\s*:\s*[\"']{name}[\"'][^}}]{{0,300}}?[\"']value[\"']\s*:\s*[\"']"
# The same with the value first (a text, not a line: pretty-printed exports put them apart).
FLIPPED = r"[\"']value[\"']\s*:\s*[\"']{value}[\"'][^{{}}]{{0,300}}?[\"']name[\"']\s*:\s*[\"']{name}[\"']"
BRACED = rf"(?:\{{|%7B)(?P<v>{UUID})(?:\}}|%7D)"

# kind -> pattern. The text a fake is listed by is the named group "v" if there is one,
# else the whole match.
PATTERNS: dict[str, re.Pattern[str]] = {
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    "this server's account key": re.compile(r"\bot[cs]_[A-Za-z0-9_-]{30,}"),
    "GitHub token": re.compile(
        r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    ),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "ESPN espn_s2 cookie": re.compile(
        rf"(?:espn_s2{NAMED}|{PAIRED.format(name='espn_s2')})(?P<v>{COOKIE_VALUE})"
        rf"|{FLIPPED.format(value=f'(?P<w>{COOKIE_VALUE})', name='espn_s2')}",
        re.IGNORECASE,
    ),
    "ESPN SWID cookie": re.compile(
        rf"(?:SWID{NAMED}|{PAIRED.format(name='SWID')})(?:\{{|%7B)(?P<v>{UUID})(?:\}}|%7D)"
        rf"|{FLIPPED.format(value=f'(?:\\{{|%7B)(?P<w>{UUID})(?:\\}}|%7D)', name='SWID')}",
        re.IGNORECASE,
    ),
    "Google OAuth client id": re.compile(
        r"\b[0-9]{8,}-[0-9a-z]{20,}\.apps\.googleusercontent\.com"
    ),
}

# Fakes in tests: the exact secret text -> the files that may hold it (nowhere else).
KNOWN_FAKES: dict[str, tuple[str, ...]] = {
    "sk-ant-api03-SECRETSECRETSECRET": ("backend/tests/unit/test_live_news.py",),
    "otc_live_0123456789abcdef0123456789abcdef": ("clients/tests/diagnostics.test.ts",),
    "11111111-1111-4111-8111-111111111111": (
        "clients/tests/espn-history.test.ts",
        "backend/tests/unit/test_scouting_espn.py",
    ),
    "11111111-0000-4000-8000-ABCDEFABCDEF": (
        "clients/tests/espn-waivers.test.ts",
        "clients/tests/espn-league-note.test.ts",
    ),
    "1A2B3C4D-1111-2222-3333-444455556666": (
        "clients/tests/espn-live-checks.test.ts",
        "backend/tests/unit/test_log_privacy.py",
    ),
    "0A1B2C3D-0000-4000-8000-ABCDEFABCDEF": (
        "clients/tests/espn-background.test.ts",
        "clients/tests/e2e/espn-background.e2e.mjs",
        "clients/tests/e2e/espn-league-note.e2e.mjs",
        "clients/tests/espn-league-note.test.ts",
        "clients/tests/e2e/consent.e2e.mjs",
        "clients/tests/e2e/espn-access.e2e.mjs",
    ),
    "00000000-0000-4000-8000-000000000001": ("clients/scripts/espn-league-capture.mjs",),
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
    """Findings in one file's text, as ``path:line: kind`` (never the secret itself).

    The whole text is matched, not line by line: a pretty-printed cookie export has the
    name and the value on lines of their own."""
    found = []
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            groups = match.groupdict()
            secret = groups.get("v") or groups.get("w") or match.group(0)
            if name in KNOWN_FAKES.get(secret, ()):
                continue
            found.append(f"{name}:{text.count(chr(10), 0, match.start()) + 1}: {kind}")
    return sorted(found, key=lambda f: int(f.split(":")[1]))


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


def scan_history(base: str, head: str) -> list[str]:
    """Findings in the lines every commit in ``base..head`` added, even if a later commit
    removed them: a secret pushed once stays in the public history after a merge."""
    out = subprocess.run(
        ["git", "log", "-p", "--no-color", "--format=commit %h", f"{base}..{head}"],
        check=True, capture_output=True, timeout=300,
    ).stdout.decode("utf-8", "replace")
    return scan_log(out)


def scan_log(log: str) -> list[str]:
    """Findings in ``git log -p`` text: the lines added to one file by one commit are
    scanned together, so a cookie split over lines is found."""
    added: dict[tuple[str, str], list[str]] = {}
    commit = name = ""
    for line in log.splitlines():
        if line.startswith("commit "):
            commit = line[7:]
        elif line.startswith("+++ "):
            name = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and name and name not in SELF and not name.endswith(SKIP_SUFFIXES):
            added.setdefault((commit, name), []).append(line[1:])
    found: list[str] = []
    for (commit, name), lines in added.items():
        for finding in scan_text(name, "\n".join(lines)):
            found.append(f"{name}:{commit}: {finding.split(': ', 1)[1]}")
    return found


def main(argv: list[str]) -> int:
    if argv[:1] == ["--history"]:
        findings = scan_history(argv[1], argv[2])
        paths = []
    else:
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
    print(f"secret scan: {f'{len(paths)} files' if paths else 'history ' + '..'.join(argv[1:])}, nothing found")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
