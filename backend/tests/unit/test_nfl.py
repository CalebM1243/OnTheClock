from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import NFL_TEAMS, normalize_position, normalize_team, team_code


def test_there_are_32_teams() -> None:
    assert len(NFL_TEAMS) == 32


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("LAR", "LAR"),
        ("lar", "LAR"),
        (" Wsh ", "WAS"),
        ("JAC", "JAX"),
        ("OAK", "LV"),
        ("", None),
        ("FA", None),
        (None, None),
        ("XYZ", "XYZ"),  # unknown values are kept, not dropped
    ],
)
def test_normalize_team(raw: str | None, expected: str | None) -> None:
    assert normalize_team(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("WR", Position.WR),
        ("def", Position.DEF),
        ("DST", Position.DEF),
        ("D/ST", Position.DEF),
        ("PK", Position.K),
        ("CB", Position.DB),
        ("OLB", Position.LB),
        ("DE", Position.DL),
        ("", None),
        (None, None),
        ("LS", None),
    ],
)
def test_normalize_position(raw: str | None, expected: Position | None) -> None:
    assert normalize_position(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("KC", "KC"), (" wsh ", "WAS"), ("FA", None), (None, None), ("XYZ", None), ("<b>", None)],
)
def test_a_team_code_is_a_real_team_or_nothing(raw: str | None, expected: str | None) -> None:
    assert team_code(raw) == expected
