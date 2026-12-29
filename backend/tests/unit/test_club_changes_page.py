"""``GET /api/v1/club-changes`` (issue #2209): the rows with last season's real numbers."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import cast

from ontheclock.api.club_changes import answer, season_totals
from ontheclock.club_changes import Change
from ontheclock.nflverse.cache import Cache


def stat(
    player: str, club: str, position: str, ppr: str, targets: str, carries: str
) -> dict[str, str]:
    return {
        "season_type": "REG",
        "player_id": player,
        "team": club,
        "position": position,
        "fantasy_points_ppr": ppr,
        "targets": targets,
        "carries": carries,
    }


ROWS = [
    stat("a", "NYJ", "WR", "100", "30", "0"),
    stat("a", "NYJ", "WR", "80", "20", "NA"),
    stat("b", "NYJ", "WR", "250", "50", "0"),
    stat("c", "NYJ", "RB", "10", "0", "25"),
    stat("nobody", "NYJ", "WR", "1", "0", "75"),
    {**stat("a", "NYJ", "WR", "99", "99", "99"), "season_type": "POST"},
]


def numbers() -> object:
    cache = SimpleNamespace(rows=lambda dataset, season: iter(ROWS))
    return season_totals(cast(Cache, cache), 2026, {"a": "1", "b": "2", "c": "3"})


def change(player: str, before: str | None, after: str | None, day: str) -> Change:
    return Change(player, f"Player {player}", "WR", before, after, day)


def test_newest_first_with_points_place_and_the_share_he_leaves() -> None:
    rows = [change("1", "NYJ", "KC", "2027-03-01"), change("9", None, "SF", "2027-03-14")]

    out = answer(rows, numbers(), date(2027, 3, 20))  # type: ignore[arg-type]

    assert [c.player_id for c in out] == ["9", "1"]
    assert (out[0].points, out[0].place, out[0].target_share) == (None, None, None)
    assert (out[1].points, out[1].place) == (180.0, 2)
    assert out[1].target_share == 0.5
    assert out[1].carry_share == 0.0


def test_in_the_season_only_players_who_have_scored_are_listed() -> None:
    rows = [change("3", "NYJ", None, "2026-10-01"), change("1", "NYJ", "KC", "2026-10-02")]

    assert [c.player_id for c in answer(rows, numbers(), date(2026, 10, 3))] == ["1"]  # type: ignore[arg-type]
    assert len(answer(rows, None, date(2027, 3, 1))) == 2
