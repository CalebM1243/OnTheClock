import json
from pathlib import Path

import pytest

from ontheclock.waivers.own_week import league_points, model

ROWS = json.loads(
    (Path(__file__).parents[2] / "fixtures" / "own_week" / "lin_check_rows.json").read_text()
)


def test_the_port_gives_the_research_answers() -> None:
    assert len(ROWS) == 60
    for row in ROWS:
        features = {k: v for k, v in row.items() if k not in ("pos", "answer")}
        assert model.predict(row["pos"], features) == pytest.approx(row["answer"], abs=1e-6)


def test_missing_features_take_neutral_values() -> None:
    bare = model.predict("WR", {"rk": None})
    assert bare >= 0
    assert model.predict("WR", {"rk": None, "wind": None, "temp": None, "imp": 22.5}) == bare


@pytest.mark.parametrize(
    ("features", "full", "tag", "key"),
    [
        ({}, False, None, "clear"),
        ({"streak": 1}, False, None, "missed 1-2"),
        ({"streak": 3}, False, None, "missed 3+"),
        ({"q": 1, "dnp": 1}, False, None, "Q none"),
        ({"q": 1}, True, None, "Q full"),
        ({"q": 1}, False, "Questionable", "Q limited"),
        ({"out": 1}, False, None, "out"),
        ({}, False, "IR", "out"),
        ({}, False, "PUP", "out"),
        ({}, False, "Sus", "out"),
        ({}, False, "Out", "out"),
    ],
)
def test_chance_to_play(features: dict[str, float], full: bool, tag: str | None, key: str) -> None:
    assert model.chance_to_play(features, full=full, tag=tag) == model.constants()["chance"][key]


def test_league_scoring_is_a_bounded_ratio_of_form() -> None:
    assert league_points(10, 8, 10) == pytest.approx(8)
    assert league_points(10, 1, 10) == 5
    assert league_points(10, 50, 10) == 20
    assert league_points(10, 5, 0) == 10
    assert league_points(10, float("nan"), 10) == 10
