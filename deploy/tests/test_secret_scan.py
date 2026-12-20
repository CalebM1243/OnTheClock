"""Tests for deploy/secret_scan.py: real-looking secrets are found, listed fakes pass,
and a finding never prints the text.

    python3 deploy/tests/test_secret_scan.py
"""

from __future__ import annotations

import os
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
FAKE = "{00000000-0000-4000-8000-000000000001}"


class SecretScan(unittest.TestCase):
    def test_every_shape_is_found(self) -> None:
        for kind, text in SHAPES.items():
            with self.subTest(kind):
                self.assertEqual(secret_scan.scan_text("f.txt", text), [f"f.txt:1: {kind}"])

    def test_findings_name_the_place_not_the_text(self) -> None:
        for text in SHAPES.values():
            self.assertNotIn(text, "".join(secret_scan.scan_text("f.txt", text)))

    def test_listed_fakes_pass_with_quotes_and_spaces(self) -> None:
        self.assertEqual(secret_scan.scan_text("f.mjs", f'const OWNER_SWID = "{FAKE}";'), [])
        self.assertEqual(secret_scan.scan_text("f.mjs", f"SWID={FAKE}"), [])

    def test_an_unlisted_cookie_next_to_a_fake_is_still_found(self) -> None:
        text = f"SWID={FAKE} SWID={{12345678-9ABC-4DEF-8123-456789ABCDEF}}"
        self.assertEqual(secret_scan.scan_text("f.txt", text), ["f.txt:1: ESPN SWID cookie"])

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
