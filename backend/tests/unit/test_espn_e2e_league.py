"""The made-up ESPN league the browser check draws is one the server can answer (#2052).

The answers themselves are not committed: the check has the server write them each time.
This keeps a server change that breaks the writing from waiting for a browser to say so.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


# Starts a second Python and a whole server: 14 to 30 s alone, over the usual 30 s on a busy runner.
@pytest.mark.timeout(120)
def test_the_server_answers_for_the_made_up_league(tmp_path: Path) -> None:
    # The generator as the browser check runs it: none of the settings the tests give a server.
    env = {k: v for k, v in os.environ.items() if not k.startswith("ONTHECLOCK_")}
    out = tmp_path / "espn-league.json"
    command = [sys.executable, "-m", "tests.espn_e2e_league", str(out)]
    subprocess.run(  # noqa: S603 - our own module
        command, cwd=Path(__file__).parents[2], env=env, check=True, timeout=600
    )

    made = json.loads(out.read_text("utf-8"))
    # The browser check opens a game day with our own count on it.
    assert made["answers"]["lineup"]["live"]["countedSince"]
    assert made["leagues"]
