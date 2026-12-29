"""The scheduled quiet-hour deploy (.github/workflows/deploy.yml) runs at 4:17 AM
Central, all year, exactly once a day, including the days the clocks change.

    python3 deploy/tests/test_quiet_hour.py

The workflow lists two crons (UTC has no daylight time) and its first step lets through
only the run for which `TZ=America/Chicago date +%H` says 04. This checks both against
every day of 2027 and 2028.
"""

from __future__ import annotations

import re
import subprocess
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml"


def crons() -> list[tuple[int, int]]:
    found = re.findall(r'cron:\s*"(\d+) (\d+) \* \* \*"', WORKFLOW.read_text())
    return [(int(h), int(m)) for m, h in found]


def central_hour(moment: datetime) -> str:
    out = subprocess.run(
        ["date", "-d", f"@{int(moment.timestamp())}", "+%H:%M"],
        env={"TZ": "America/Chicago", "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


class QuietHour(unittest.TestCase):
    def test_two_crons_both_at_17_past(self) -> None:
        self.assertEqual(sorted(crons()), [(9, 17), (10, 17)])

    def test_exactly_one_run_a_day_at_417_central(self) -> None:
        day = date(2027, 1, 1)
        while day < date(2029, 1, 1):
            passed = []
            for hour, minute in crons():
                moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)
                if central_hour(moment).startswith("04"):
                    passed.append(central_hour(moment))
            self.assertEqual(passed, ["04:17"], f"{day}: {passed}")
            day += timedelta(days=1)

    def test_the_workflow_uses_the_same_rule(self) -> None:
        text = WORKFLOW.read_text()
        self.assertIn('TZ=America/Chicago date +%H)" != 04', text)


if __name__ == "__main__":
    unittest.main()
