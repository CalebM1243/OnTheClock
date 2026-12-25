"""The cases the public guillotine calculator is held to (#1379): the server's own
``out_chances``. ``clients/tests/guillotine-math.test.ts`` reads the same file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontheclock.lineups.odds import Spread
from ontheclock.lineups.survive import out_chances

FILE = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "guillotine_cases.json").read_text("utf-8")
)


@pytest.mark.parametrize("case", FILE["cases"])
def test_the_shared_cases_are_the_servers_answers(case: dict[str, float]) -> None:
    teams = int(case["teams"])
    mine, average, lowest = case["mine"], case["average"], case["lowest"]
    rest = [] if teams == 2 else [(average * teams - mine - lowest) / (teams - 2)] * (teams - 2)
    field = [Spread(mean, FILE["variance"]) for mean in (mine, lowest, *rest)]
    assert out_chances(field)[0] == pytest.approx(case["out"], abs=1e-4)


def test_they_cover_the_smallest_and_largest_fields() -> None:
    teams = {case["teams"] for case in FILE["cases"]}
    assert len(FILE["cases"]) >= 30
    assert {2, 18} <= teams
