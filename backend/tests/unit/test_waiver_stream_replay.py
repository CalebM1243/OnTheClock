"""The stream in the waiver backtest."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers import cli
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.replay import Claim, SeatView
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.stream_replay import StreamingHelper, season_lines

KICKOFF = datetime(2025, 9, 14, 17, 0, tzinfo=UTC)


class Fixed(Helper):
    def claims(self, view: SeatView) -> Sequence[Claim]:
        return ()


def test_the_streams_swap_is_a_free_claim() -> None:
    stats = SeasonStats(
        points=({}, {}),
        positions={"KC": Position.DEF, "BUF": Position.DEF},
        teams_playing=(frozenset({"KC", "BUF"}),) * 2,
        teams_seen={"KC": ((0, "KC"),), "BUF": ((0, "BUF"),)},
        preseason={},
    )
    mine, other = "KC", "BUF"
    games = {mine: Game(-10, 44, True, KICKOFF), other: Game(10, 44, True, KICKOFF)}
    view = SeatView(
        week=2, remaining=(2, 3), roster=frozenset({mine}), free=frozenset({other}), budget=100,
        roster_cap=5, seats=(RosterSlot.DEF,), positions=stats.positions,
        knowledge=Knowledge(stats),
    )  # fmt: skip
    [claim] = StreamingHelper({2: games}, Fixed()).claims(view)
    assert (claim.add, claim.drop, claim.bid) == (other, mine, 0)
    assert claim.gain > 1
    assert list(StreamingHelper({}, Fixed()).claims(view)) == []


class Claims(Helper):
    def __init__(self, *claims: Claim) -> None:
        super().__init__()
        object.__setattr__(self, "made", claims)

    def claims(self, view: SeatView) -> Sequence[Claim]:
        made: Sequence[Claim] = self.__dict__["made"]
        return made


def _view(roster: set[str], free: set[str]) -> tuple[SeatView, dict[str, Game]]:
    teams = ("KC", "BUF", "ARI")
    stats = SeasonStats(
        points=({}, {}),
        positions={t: Position.DEF for t in teams} | {"rb": Position.RB},
        teams_playing=(frozenset(teams),) * 2,
        teams_seen={t: ((0, t),) for t in teams},
        preseason={},
    )
    games = {
        "KC": Game(-10, 44, True, KICKOFF),
        "BUF": Game(10, 44, True, KICKOFF),
        "ARI": Game(0, 44, True, KICKOFF),
    }
    view = SeatView(
        week=2, remaining=(2, 3), roster=frozenset(roster), free=frozenset(free), budget=100,
        roster_cap=5, seats=(RosterSlot.DEF,), positions=stats.positions,
        knowledge=Knowledge(stats),
    )  # fmt: skip
    return view, games


def test_the_stream_sees_the_roster_after_the_helpers_claims() -> None:
    view, games = _view({"KC"}, {"rb", "ARI"})
    made = Claim("rb", "KC", 0, 20.0)
    [first, swap] = StreamingHelper({2: games}, Claims(made)).claims(view)
    assert first == made
    assert (swap.add, swap.drop) == ("ARI", None)  # KC is already gone


def test_a_defense_the_helper_dropped_again_is_not_streamed_back() -> None:
    view, games = _view(set(), {"BUF", "ARI", "rb"})
    made = (Claim("BUF", None, 0, 20.0), Claim("rb", "BUF", 0, 20.0))
    [*_, swap] = StreamingHelper({2: games}, Claims(*made)).claims(view)
    assert swap.add == "ARI"


def test_the_schedule_file_by_week() -> None:
    assert season_lines([{"season": "2024", "week": "1"}], 2025) == {}


def test_the_backtest_needs_the_schedule_file(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="needs --games"):
        cli._strategies("stream", None, "2025")
    games = tmp_path / "games.csv"
    games.write_text("season,week\n2024,1\n")
    with pytest.raises(SystemExit, match="no 2025 weeks"):
        cli._strategies("helper,stream", games, "2025")
