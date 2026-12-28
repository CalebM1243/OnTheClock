"""The browser checks' ESPN answers still have what the server answers (#2052)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.espn_e2e_league import OUT


def fields(value: Any, path: str = "") -> set[str]:
    """Every field an answer has, by its path; a list's items share one. Numbers and words
    are left out, so a change of advice asks for nothing."""
    if isinstance(value, dict):
        return {path} | {f for k, v in value.items() for f in fields(v, f"{path}/{k}")}
    if isinstance(value, list):
        return {path} | {f for item in value for f in fields(item, f"{path}[]")}
    return {path}


def generate(out: Path) -> Any:
    """The generator as a person runs it: none of the settings the tests give a server."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ONTHECLOCK_")}
    command = [sys.executable, "-m", "tests.espn_e2e_league", str(out)]
    subprocess.run(  # noqa: S603 - our own module
        command, cwd=Path(__file__).parents[2], env=env, check=True, timeout=600
    )
    return json.loads(out.read_text("utf-8"))


def test_the_committed_answers_have_the_fields_the_server_answers(tmp_path: Path) -> None:
    committed = fields(json.loads(OUT.read_text("utf-8")))
    made = fields(generate(tmp_path / "espn-league.json"))

    again = "run `cd backend && uv run python -m tests.espn_e2e_league`"
    assert sorted(made - committed) == [], f"new in the server's answers: {again}"
    assert sorted(committed - made) == [], f"gone from the server's answers: {again}"
    # The browser check opens a game day with our own count on it.
    assert "/answers/lineup/live/countedSince" in made
