"""Tests for deploy/secret_scan.py: real-looking secrets are found, listed fakes pass,
and a finding never prints the text.

    python3 deploy/tests/test_secret_scan.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import secret_scan  # noqa: E402

SHAPES = {
    "Anthropic key": "key = 'sk-ant-api03-" + "a1B2" * 8 + "'",
    "this server's account key": "otc_" + "x9" * 20,
    "GitHub token": "ghp_" + "a" * 36,
    "AWS access key": "AKIA" + "ABCD" * 4,
    "private key block": "-----BEGIN RSA PRIVATE KEY-----",
    "ESPN espn_s2 cookie": "espn_s2=" + "AbC1%2F" * 15,
    "ESPN SWID cookie": 'SWID = "{12345678-9ABC-4DEF-8123-456789ABCDEF}"',
    "Google OAuth client id": "123456789012-" + "a" * 28 + ".apps.googleusercontent.com",
}
V = "Ab1+/%_-" * 15  # a made-up 120-character cookie value
U = "12345678-9ABC-4DEF-8123-456789ABCDEF"
CAPTURED = {
    "espn_s2 header": f"Cookie: espn_s2={V}; SWID={{{U}}}",
    "espn_s2 json": f'{{"espn_s2": "{V}"}}',
    "espn_s2 json tight": f'{{"espn_s2":"{V}"}}',
    "espn_s2 cookie object": f'{{"name":"espn_s2","value":"{V}"}}',
    "espn_s2 cookie object spaced": f'{{"domain": "x", "name": "espn_s2", "path": "/", "value": "{V}"}}',
    "espn_s2 env": f"ESPN_S2={V}",
    "espn_s2 python": f"'espn_s2': '{V}'",
    "SWID cookie object": f'{{"name":"SWID","value":"{{{U}}}"}}',
    "SWID json lower": f'{{"swid": "{{{U}}}"}}',
    "SWID encoded": f"SWID=%7B{U}%7D",
    "session token": "ots_" + "Ab1_-" * 8 + "xyz",
}
FAKE_ID = "00000000-0000-4000-8000-000000000001"
FAKE = "{00000000-0000-4000-8000-000000000001}"


class SecretScan(unittest.TestCase):
    def test_every_shape_is_found(self) -> None:
        for kind, text in SHAPES.items():
            with self.subTest(kind):
                self.assertEqual(secret_scan.scan_text("f.txt", text), [f"f.txt:1: {kind}"])

    def test_the_shapes_captured_data_has_are_found(self) -> None:
        for label, text in CAPTURED.items():
            with self.subTest(label):
                self.assertEqual(len(secret_scan.scan_text("f.json", text)) >= 1, True, label)

    def test_a_pretty_printed_cookie_export_is_found(self) -> None:
        name_first = f'{{\n  "name": "espn_s2",\n  "path": "/",\n  "value": "{V}"\n}}'
        value_first = f'{{\n  "value": "{V}",\n  "domain": "x",\n  "name": "espn_s2"\n}}'
        swid_first = f'{{\n  "value": "{{{U}}}",\n  "name": "SWID"\n}}'
        for text, kind in ((name_first, "espn_s2"), (value_first, "espn_s2"), (swid_first, "SWID")):
            found = secret_scan.scan_text("f.json", text)
            self.assertEqual(len(found), 1, text)
            self.assertTrue(found[0].endswith(f"ESPN {kind} cookie"), found)
        found = secret_scan.scan_log(f"commit abc\n+++ b/x.json\n" + "".join(f"+{ln}\n" for ln in name_first.splitlines()))
        self.assertEqual(found, ["x.json:abc: ESPN espn_s2 cookie"])

    def test_findings_name_the_place_not_the_text(self) -> None:
        for text in SHAPES.values():
            self.assertNotIn(text, "".join(secret_scan.scan_text("f.txt", text)))

    def test_listed_fakes_pass_in_their_own_file(self) -> None:
        path = "clients/scripts/espn-league-capture.mjs"
        self.assertEqual(secret_scan.scan_text(path, f'const OWNER_SWID = "{FAKE}";'), [])
        self.assertEqual(secret_scan.scan_text(path, f"SWID=%7B{FAKE_ID}%7D"), [])
        self.assertEqual(secret_scan.scan_text(path, f'{{"swid": "{FAKE}"}}'), [])

    def test_a_fake_is_found_in_any_other_file(self) -> None:
        self.assertEqual(
            secret_scan.scan_text("docs/other.md", f"SWID={FAKE}"), ["docs/other.md:1: ESPN SWID cookie"]
        )

    def test_a_near_miss_of_a_fake_is_still_found(self) -> None:
        path = "clients/scripts/espn-league-capture.mjs"
        for near in (FAKE_ID[:-1] + "2", FAKE_ID.replace("4000", "4001")):
            self.assertEqual(secret_scan.scan_text(path, f"SWID={{{near}}}"), [f"{path}:1: ESPN SWID cookie"])
        key = "otc_live_0123456789abcdef0123456789abcdef"
        self.assertEqual(secret_scan.scan_text("clients/tests/diagnostics.test.ts", key), [])
        self.assertEqual(len(secret_scan.scan_text("clients/tests/diagnostics.test.ts", key + "0")), 1)

    def test_history_finds_a_secret_a_later_commit_removed(self) -> None:
        secret = "ghp_" + "a" * 36
        log = (
            "commit abc1234\ndiff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -0,0 +1 @@\n"
            f"+t = '{secret}'\n"
            "commit def5678\ndiff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1 +0,0 @@\n"
            f"-t = '{secret}'\n"
        )
        self.assertEqual(secret_scan.scan_log(log), ["x.py:abc1234: GitHub token"])

    def test_history_of_a_real_repository(self) -> None:
        def run(*args: str) -> None:
            subprocess.run(args, check=True, capture_output=True)

        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                run("git", "init", "-q")
                run("git", "config", "user.email", "t@example.com")
                run("git", "config", "user.name", "t")
                Path("a.txt").write_text("ok\n")
                run("git", "add", "a.txt")
                run("git", "commit", "-qm", "base")
                run("git", "tag", "base")
                Path("a.txt").write_text("ghp_" + "a" * 36 + "\n")
                run("git", "commit", "-qam", "leak")
                Path("a.txt").write_text("ok\n")
                run("git", "commit", "-qam", "remove")
                found = secret_scan.scan_history("base", "HEAD")
            finally:
                os.chdir(old)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("a.txt:") and found[0].endswith(": GitHub token"))

    def test_an_unlisted_cookie_next_to_a_fake_is_still_found(self) -> None:
        text = f"SWID={FAKE} SWID={{12345678-9ABC-4DEF-8123-456789ABCDEF}}"
        path = "clients/scripts/espn-league-capture.mjs"
        self.assertEqual(secret_scan.scan_text(path, text), [f"{path}:1: ESPN SWID cookie"])

    def test_ordinary_text_is_clean(self) -> None:
        self.assertEqual(
            secret_scan.scan_text(
                "f.py", "token = settings.token\nsk-ant is a prefix\nSWID header"
            ),
            [],
        )

    def test_scan_skips_binary_and_lock_files(self) -> None:
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("a.txt").write_text(SHAPES["GitHub token"])
                Path("b.bin").write_bytes(b"\xff\xfe" + b"ghp_" + b"a" * 36)
                Path("uv.lock").write_text(SHAPES["GitHub token"])
                found = secret_scan.scan(["a.txt", "b.bin", "uv.lock", "missing.txt"])
            finally:
                os.chdir(old)
        self.assertEqual(found, ["a.txt:1: GitHub token"])


if __name__ == "__main__":
    unittest.main()
