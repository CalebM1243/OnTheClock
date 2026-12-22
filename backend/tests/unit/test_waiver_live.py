"""The waiver helper on a live league: players from projections, knowledge, advice."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.waivers.helper import UNCORRECTED_MIN_GAIN
from ontheclock.waivers.knowledge import PLAYED_LAST
from ontheclock.waivers.live import (
    HELPER,
    PLAIN_HELPER,
    LiveAdvice,
    LiveKnowledge,
    LiveOutlook,
    LivePlayer,
    Trending,
    advise,
    live_players,
    trending_adds,
    with_unlisted,
)
from ontheclock.waivers.live_form import live_form

POSITIONS = ("QB", "RB", "WR", "FLEX", "BN", "BN")


def _rows(
    entries: list[tuple[str, str, str, float, str | None]], week: int | None
) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {"player_id": pid, "week": week, "stats": {"pts_std": pts},
             "player": {"first_name": "First", "last_name": pid, "position": pos, "team": team,
                        "injury_status": status}}
            for pid, pos, team, pts, status in entries
        ]
    )  # fmt: skip


def _player(
    pid: str, pos: Position, week_pts: float, per_game: float, injury: str | None = None
) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", pos, "KC", injury, week_pts, per_game)


def test_players_come_from_this_weeks_projections_in_league_scoring() -> None:
    this_week = _rows([("1", "RB", "KC", 12.0, "Questionable"), ("KC", "DEF", "KC", 7.0, None)], 15)
    next_week = _rows([("1", "RB", "KC", 11.0, None)], 16)
    season = _rows([("1", "RB", "KC", 170.0, None)], None)
    players = live_players(this_week, next_week, season, league_scoring(0.0))
    rb = players["1"]
    assert (rb.name, rb.position, rb.team, rb.injury) == (
        "First 1",
        Position.RB,
        "KC",
        "Questionable",
    )
    assert rb.this_week == 12.0
    assert rb.per_game == 10.0
    assert rb.plays_next_week is True
    assert players["KC"].team == "KC"
    assert live_players(this_week, None, season, league_scoring(0.0))["1"].plays_next_week is None


def test_live_knowledge() -> None:
    players = {
        "out": _player("out", Position.RB, 10.0, 12.0, "Out"),
        "q": _player("q", Position.RB, 8.0, 10.0, "Questionable"),
        "bye": LivePlayer("bye", "B", Position.WR, "KC", None, 9.0, 9.0, plays_next_week=False),
    }
    k = LiveKnowledge(15, players)
    assert k.expected("out", 15) == 0.0
    assert k.expected("q", 15) == 8.0  # Sleeper's projection already weighs the doubt
    assert k.outlook("bye", 16, 15) == 0.0
    assert k.outlook("bye", 17, 15) == PLAYED_LAST * 9.0
    assert 0 < k.outlook("out", 16, 15) < k.outlook("out", 18, 15)
    assert (
        k.expected("nobody", 15) == k.outlook("nobody", 16, 15) == k.per_game("nobody", 15) == 0.0
    )


def test_advice_starts_the_best_lineup_and_offers_a_clear_upgrade() -> None:
    players = {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 14.0, 14.0),
        "r2": _player("r2", Position.RB, 3.0, 3.0),
        "w1": _player("w1", Position.WR, 12.0, 12.0),
        "w2": _player("w2", Position.WR, 2.0, 2.0),
        "r3": _player("r3", Position.RB, 1.0, 1.0, "IR"),
        "fa": _player("fa", Position.RB, 15.0, 15.0),
        "theirs": _player("theirs", Position.RB, 30.0, 30.0),
    }
    roster = ["q1", "r1", "r2", "w1", "w2", "r3"]
    at = datetime(2026, 12, 15, 12, tzinfo=UTC)
    advice = advise(
        week=15, roster_positions=POSITIONS, roster=roster,
        rostered=frozenset([*roster, "theirs"]), players=players, budget_left=40,
        projections_at=at,
    )  # fmt: skip
    assert set(advice.starters) == {"q1", "r1", "w1", "r2"}
    assert advice.roster[0].player_id == "q1"
    first = advice.moves[0]
    assert first.add.player_id == "fa"  # never a player another team holds
    assert first.drop is not None
    assert first.drop.player_id in {"r3", "w2", "r2"}
    assert first.gain > 0
    assert first.bid is not None
    assert 0 <= first.bid <= 20
    assert advice.projections_at == at
    waiver_order = advise(
        week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=None, projections_at=None,
    )  # fmt: skip
    assert all(m.bid is None for m in waiver_order.moves)


def test_trending_adds_are_read_leniently() -> None:
    raw = [
        {"player_id": "1", "count": 50},
        {"player_id": "2", "count": True},
        {"player_id": "3", "count": -1},
        {"player_id": 4, "count": 9},
        "junk",
        {"player_id": "5", "count": 7},
    ]
    assert trending_adds(raw) == {"1": 50, "5": 7}
    assert trending_adds({"1": 50}) == {}


def test_trending_free_agents_with_their_worth_to_this_roster() -> None:
    players = {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 14.0, 14.0),
        "r2": _player("r2", Position.RB, 13.0, 13.0),
        "w1": _player("w1", Position.WR, 12.0, 12.0),
        "w2": _player("w2", Position.WR, 11.0, 11.0),
        "r3": _player("r3", Position.RB, 10.0, 10.0),
        **{f"t{i}": _player(f"t{i}", Position.WR, 1.0 + i, 1.0 + i) for i in range(8)},
        "hot": _player("hot", Position.RB, 25.0, 25.0),
    }
    roster = ["q1", "r1", "r2", "w1", "w2", "r3"]
    at = datetime(2026, 12, 15, 12, tzinfo=UTC)
    counts = {f"t{i}": 100 + i for i in range(8)} | {"hot": 50, "r1": 10_000, "gone": 9_000}
    advice = advise(
        week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=40, projections_at=at,
        trending=Trending(counts, at),
    )  # fmt: skip
    assert advice.trending_at == at
    # Mine and unprojected players are left out; most added first, five at most.
    assert [t.player.player_id for t in advice.trending] == ["t7", "t6", "t5", "t4", "t3"]
    assert [t.adds for t in advice.trending] == [107, 106, 105, 104, 103]
    weak = advice.trending[-1]
    assert weak.gain == 0.0  # a 4-point WR never starts: no worth over a bench player
    assert not weak.worth_claim
    assert weak.drop is not None
    alone = advise(
        week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=40, projections_at=at, trending=Trending({"hot": 5}, at),
    )  # fmt: skip
    hot = alone.trending[0]
    assert hot.gain == alone.moves[0].gain > 0
    assert hot.drop == alone.moves[0].drop
    assert hot.worth_claim
    assert advise(
        week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=40, projections_at=at,
    ).trending == ()  # fmt: skip


def test_a_trend_worth_exactly_the_floor_is_worth_a_claim() -> None:
    from dataclasses import replace as with_

    players = {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 14.0, 14.0),
        "w1": _player("w1", Position.WR, 12.0, 12.0),
        "fa": _player("fa", Position.WR, 1.0, 1.0),
    }
    at = datetime(2026, 12, 15, 12, tzinfo=UTC)
    roster = ["q1", "r1", "w1"]
    base = advise(
        week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=40, projections_at=at, trending=Trending({"fa": 5}, at),
        season_end=18,
    ).trending[0]  # fmt: skip
    assert base.gain > 0
    for floor, worth in ((base.gain, True), (base.gain + 0.01, False)):
        trend = advise(
            week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
            players=players, budget_left=40, projections_at=at, trending=Trending({"fa": 5}, at),
            helper=with_(HELPER, min_gain=floor), season_end=18,  # a full horizon
        ).trending[0]  # fmt: skip
        assert trend.worth_claim is worth


def _upgrade(week: int, better_by: float) -> LiveAdvice:
    """A league ending in week 17 with a free back ``better_by`` points a game better."""
    players = {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 10.0, 10.0),
        "w1": _player("w1", Position.WR, 12.0, 12.0),
        "fa": _player("fa", Position.RB, 10.0 + better_by, 10.0 + better_by),
    }
    roster = ["q1", "r1", "w1"]
    return advise(
        week=week, roster_positions=("QB", "RB", "WR"), roster=roster, rostered=frozenset(roster),
        players=players, budget_left=40, projections_at=None, season_end=17,
        trending=Trending({"fa": 5}, datetime(2026, 12, 15, 12, tzinfo=UTC)),
    )  # fmt: skip


@pytest.mark.parametrize("week", [14, 15, 16, 17])
def test_the_same_weekly_upgrade_is_offered_through_the_final(week: int) -> None:
    advice = _upgrade(week, 5.0)
    assert [(m.add.player_id, m.drop and m.drop.player_id) for m in advice.moves] == [("fa", "r1")]
    assert advice.trending[0].worth_claim
    small = _upgrade(week, 2.0)
    assert small.moves == ()
    assert not small.trending[0].worth_claim


def test_no_move_is_offered_after_the_final() -> None:
    advice = _upgrade(18, 5.0)
    assert advice.moves == ()
    assert not advice.trending[0].worth_claim


# ----------------------------------------------- a hurt or resting star is not the drop

_DEEP = ("QB", "RB", "WR", "BN", "BN")


SCORING = league_scoring(0.0)


def _deep_league() -> dict[str, LivePlayer]:
    """A bench back ("bench", 7 a game) and a hot free receiver worth claiming."""
    return {
        "q": _player("q", Position.QB, 18.0, 18.0),
        "r": _player("r", Position.RB, 15.0, 15.0),
        "w": _player("w", Position.WR, 12.0, 12.0),
        "bench": _player("bench", Position.RB, 7.0, 7.0),
        "f1": _player("f1", Position.RB, 6.0, 6.0),
        "f2": _player("f2", Position.WR, 4.0, 4.0),
        "hot": _player("hot", Position.WR, 17.0, 17.0),
    }


def _drops(players: dict[str, LivePlayer], week: int = 6, **kwargs: object) -> list[str | None]:
    advice = advise(
        week=week,
        roster_positions=_DEEP,
        roster=["q", "r", "w", "bench", "star"],
        rostered=frozenset({"q", "r", "w", "bench", "star"}),
        players=players,
        budget_left=100,
        projections_at=None,
        **kwargs,  # type: ignore[arg-type]
    )
    return [m.drop.player_id if m.drop else None for m in advice.moves]


@pytest.mark.parametrize("week", [6, 9])
@pytest.mark.parametrize("status", ["Out", "IR"])
def test_a_star_who_is_ruled_out_is_not_the_drop(status: str, week: int) -> None:
    """Weeks he misses don't count against him: someone else plays then."""
    players = _deep_league() | {"star": _player("star", Position.RB, 0.0, 17.0, status)}
    assert _drops(players, week=week)[0] == "bench"


def test_a_star_on_a_bye_who_is_not_listed_this_week_is_not_the_drop() -> None:
    star = _player("star", Position.RB, 250.0, 17.0)  # a season row: season points
    assert _drops(_deep_league(), unlisted={"star": star})[0] == "bench"
    # With no season projection either, he stays worth nothing.
    assert _drops(_deep_league())[0] == "star"


def test_a_free_player_missing_from_this_week_is_not_offered() -> None:
    """Only the team's own are filled in from the season rows: someone else on a bye
    can't be claimed as if he were listed."""
    resting = _player("resting", Position.WR, 500.0, 30.0)  # free, and far the best
    advice = advise(
        week=6,
        roster_positions=_DEEP,
        roster=["q", "r", "w", "bench"],
        rostered=frozenset({"q", "r", "w", "bench"}),
        players=_deep_league(),
        unlisted={"resting": resting},
        budget_left=100,
        projections_at=None,
    )
    assert "resting" not in [m.add.player_id for m in advice.moves]
    assert advice.moves  # there is something to claim, just not him


@pytest.mark.parametrize(("status", "listed"), [(None, False), ("Out", True), ("IR", True)])
def test_with_the_form_outlook_a_hurt_or_resting_star_is_still_not_the_drop(
    status: str | None, listed: bool
) -> None:
    """The service builds the outlook from ``players`` before ``advise``, so the team's
    unlisted players must be filled in first or the outlook never sees them."""
    league = _deep_league()
    per_game = {pid: p.per_game for pid, p in league.items()} | {"star": 17.0}
    season = STAT_ROWS.validate_python(
        [
            {"player_id": pid, "stats": {"pts_std": pts * 17},
             "player": {"position": "RB" if pid == "star" else str(league[pid].position),
                        "team": "KC"}}
            for pid, pts in per_game.items()
        ]
    )  # fmt: skip
    star = _player("star", Position.RB, 0.0, 17.0, status)
    unlisted: dict[str, LivePlayer] = {}
    if listed:
        league["star"] = star
    else:
        unlisted["star"] = replace(star, this_week=289.0)  # a season row: season points
    players = with_unlisted(league, unlisted, ["q", "r", "w", "bench", "star"])
    outlook = live_form(week=6, weekly=[], season=season, players=players, scoring=SCORING)
    assert _drops(league, unlisted=unlisted, knowledge=outlook)[0] == "bench"


def test_season_projections_keep_the_old_floor() -> None:
    # 2 points a game over four weeks is 6.4: over the form estimate's floor, under this one.
    assert PLAIN_HELPER.min_gain == UNCORRECTED_MIN_GAIN == 10.0
    assert HELPER.min_gain == 6.0
    players = {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 10.0, 10.0),
        "fa": _player("fa", Position.RB, 12.0, 12.0),
    }
    roster = ["q1", "r1"]

    def moves(knowledge: LiveOutlook | None) -> int:
        return len(
            advise(
                week=5, roster_positions=("QB", "RB"), roster=roster,
                rostered=frozenset(roster), players=players, budget_left=40,
                projections_at=None, season_end=17, knowledge=knowledge,
            ).moves
        )  # fmt: skip

    assert moves(None) == moves(LiveKnowledge(5, players)) == 0
    assert moves(_Corrected(5, players)) == 1


@dataclass(frozen=True)
class _Corrected:
    """The same numbers from another outlook, as the form estimate would be."""

    week: int
    players: Mapping[str, LivePlayer]

    def per_game(self, player_id: str, week: int) -> float:
        return LiveKnowledge(self.week, self.players).per_game(player_id, week)

    def expected(self, player_id: str, week: int) -> float:
        return LiveKnowledge(self.week, self.players).expected(player_id, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return LiveKnowledge(self.week, self.players).outlook(player_id, week, now)

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> _Corrected:
        return _Corrected(self.week, players)
