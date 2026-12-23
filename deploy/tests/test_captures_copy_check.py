"""The captures-health workflow's check that the PC keeps copying the server's files
(#862): the step's own shell, run on made-up /healthz answers. Needs bash and jq (both
are on the CI runner).

    python3 deploy/tests/test_captures_copy_check.py
"""

from __future__ import annotations

import json
import subprocess
import textwrap
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/captures-health.yml"


def _snippet() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index("# BEGIN copy check")
    end = text.index("# END copy check")
    return textwrap.dedent(text[start:end])


def check(today: str, **health: str) -> tuple[int, str]:
    script = f"set -eu\nbody='{json.dumps(health)}'\n{_snippet()}"
    done = subprocess.run(  # noqa: S603 (bash on a fixed script)
        ["bash", "-c", script],  # noqa: S607
        env={"OTC_TODAY": today, "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return done.returncode, done.stdout


class CopyCheck(unittest.TestCase):
    def test_a_fresh_copy_passes(self) -> None:
        code, out = check(
            "2027-09-20",
            capturesCopiedAt="2027-09-19T11:00:00+00:00",
            capturesWatchedSince="2027-08-01T00:00:00+00:00",
        )
        self.assertEqual(code, 0, out)

    def test_fifteen_days_fails_and_says_what_to_do(self) -> None:
        code, out = check(
            "2027-09-20",
            capturesCopiedAt="2027-09-04T11:00:00+00:00",
            capturesWatchedSince="2027-08-01T00:00:00+00:00",
        )
        self.assertEqual(code, 1)
        self.assertIn("captures-task.ps1 -Action RunNow", out)

    def test_fourteen_days_still_passes(self) -> None:
        code, _ = check(
            "2027-09-20",
            capturesCopiedAt="2027-09-06T11:00:00+00:00",
            capturesWatchedSince="2027-08-01T00:00:00+00:00",
        )
        self.assertEqual(code, 0)

    def test_never_copied_fails_only_14_days_after_the_server_first_looked(self) -> None:
        since = "2027-09-01T00:00:00+00:00"
        self.assertEqual(check("2027-09-10", capturesCopiedAt="", capturesWatchedSince=since)[0], 0)
        self.assertEqual(check("2027-09-20", capturesCopiedAt="", capturesWatchedSince=since)[0], 1)

    def test_an_older_server_without_the_fields_passes(self) -> None:
        self.assertEqual(check("2027-09-20")[0], 0)

    def test_it_is_off_from_february_to_july(self) -> None:
        for day in ("2027-02-20", "2027-04-20", "2027-07-31"):
            code, _ = check(
                day,
                capturesCopiedAt="2026-12-01T00:00:00+00:00",
                capturesWatchedSince="2026-08-01T00:00:00+00:00",
            )
            self.assertEqual(code, 0, day)

    def test_it_is_on_in_august_and_january(self) -> None:
        for day in ("2027-08-20", "2027-01-20"):
            code, _ = check(
                day,
                capturesCopiedAt="2026-05-01T00:00:00+00:00",
                capturesWatchedSince="2026-03-01T00:00:00+00:00",
            )
            self.assertEqual(code, 1, day)


if __name__ == "__main__":
    unittest.main()
