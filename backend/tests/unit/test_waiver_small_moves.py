"""The lower floor and the Wednesday forecast on the owner's Sleeper leagues (#724)."""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.main import create_app
from ontheclock.waivers import service as service_module
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.live import (
    HELPER,
    SMALL_MOVES_HELPER,
    LiveAdvice,
    LivePlayer,
    advise,
)
from ontheclock.waivers.live_form import LiveForm, form_stats
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.replay import NOT_ROSTER, SeatView, lineup_seats
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.small_moves import (
    GAME_LENGTH,
    WednesdayOutlook,
    Window,
    week_window,
)
from ontheclock.waivers.stand_in import StandIn
from ontheclock.waivers.wednesday import Forecast
from tests.conftest import FakeSleeperAPI
from tests.unit.test_waiver_stand_in import _Store

ANSWERS = Path(__file__).parent.parent / "fixtures/waivers/small_moves_looks.json"


def _player(
    pid: str,
    position: Position = Position.RB,
    *,
    injury: str | None = None,
    this_week: float = 8.0,
) -> LivePlayer:
    return LivePlayer(pid, pid, position, "KC", injury, this_week, 8.0)


# ------------------------------------------------- the forecast, worked by hand


def made_of(points: Mapping[str, Any], app: Mapping[str, Any]) -> Forecast:
    return Forecast(2026, 5, points, app, datetime(2026, 9, 30, tzinfo=UTC))


@dataclass(frozen=True)
class Today:
    """Today's numbers: 7 a game, 5 this week (``now``), 6 later."""

    healed: frozenset[str] = frozenset()
    now: float = 5.0

    def per_game(self, player_id: str, week: int) -> float:
        return 7.0

    def expected(self, player_id: str, week: int) -> float:
        return self.now

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.now if week <= now else 6.0

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> Today:
        return replace(self, healed=self.healed | {player_id})


@dataclass(frozen=True)
class Stats:
    positions: Mapping[str, Position]


@dataclass(frozen=True)
class Form:
    """Form points per game by player, the same whatever the week."""

    points: Mapping[str, float]

    @property
    def stats(self) -> Stats:
        return Stats(dict.fromkeys(self.points, Position.RB))

    def per_game(self, player_id: str, week: int) -> float:
        return self.points.get(player_id, 0.0)


# Half PPR: "a" scores as the position does; "low" is under 2 PPR points; "up" and
# "down" are far outside the position's factor.
PPR = {"a": 20.0, "b": 10.0, "low": 1.5, "up": 4.0, "down": 4.0}
LEAGUE = {"a": 16.0, "b": 8.0, "low": 0.0, "up": 12.0, "down": 0.4}
# The position's factor: (16 + 8 + 0 + 12 + 0.4) / (20 + 10 + 1.5 + 4 + 4).
LEVEL = 36.4 / 39.5


def _outlook(
    points: Mapping[str, tuple[float | None, ...]] | None = None,
    app: Mapping[str, tuple[float | None, ...]] | None = None,
    **tags: str,
) -> WednesdayOutlook:
    four: tuple[float | None, ...] = (10.0, 12.0, None, 8.0)
    points = points if points is not None else dict.fromkeys(("a", "low", "up", "down"), four)
    app = app if app is not None else dict.fromkeys(points, (10.0, 10.0, None, 10.0))
    players = {p: _player(p, injury=tags.get(p)) for p in (*PPR, "def")}
    players["def"] = replace(players["def"], position=Position.DEF)
    return WednesdayOutlook(
        Today(),
        5,
        players,
        made_of(points, app),
        Form(LEAGUE),  # type: ignore[arg-type]
        Form(PPR),  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("pid", "factor"),
    [
        ("a", 0.8),  # his own: 16 / 20
        ("low", LEVEL),  # under 2 PPR points: the position's
        ("up", 2.0 * LEVEL),  # 12 / 4 is over twice the position's
        ("down", 0.5 * LEVEL),  # 0.4 / 4 is under half of it
    ],
)
def test_the_forecast_is_turned_into_the_leagues_scoring(pid: str, factor: float) -> None:
    outlook = _outlook()
    # This week is today's number (#1881); the next three are the forecast's.
    assert outlook.expected(pid, 5) == 5.0
    assert outlook.outlook(pid, 5, 5) == 5.0
    assert outlook.outlook(pid, 6, 5) == pytest.approx(12.0 * factor)
    assert outlook.outlook(pid, 8, 5) == pytest.approx(8.0 * factor)
    # Without a number from Sleeper this week, the forecast's stands in.
    unlisted = replace(outlook, inner=Today(now=0.0))
    assert unlisted.expected(pid, 5) == pytest.approx(10.0 * factor)
    assert unlisted.outlook(pid, 5, 5) == pytest.approx(10.0 * factor)
    assert unlisted.outlook(pid, 6, 5) == pytest.approx(12.0 * factor)


def test_later_weeks_and_points_per_game_move_as_the_forecast_did() -> None:
    outlook = _outlook()  # 30 forecast against the app's 30
    assert outlook.outlook("a", 9, 5) == pytest.approx(6.0)
    assert outlook.per_game("a", 5) == pytest.approx(7.0)
    up = _outlook({"a": (20.0, 20.0, None, 5.0)}, {"a": (10.0, 10.0, None, 10.0)})
    assert up.outlook("a", 9, 5) == pytest.approx(6.0 * 1.5)
    assert up.per_game("a", 5) == pytest.approx(7.0 * 1.5)
    # The week without a number (a bye) is today's.
    assert up.outlook("a", 7, 5) == 6.0


@pytest.mark.parametrize(
    ("points", "app", "ratio"),
    [(100.0, 1.0, 3.0), (1.0, 10.0, 0.33), (9.0, 0.125, 1.0)],
)
def test_the_later_weeks_ratio_is_capped(points: float, app: float, ratio: float) -> None:
    outlook = _outlook({"a": (points,) * 4}, {"a": (app,) * 4})
    assert outlook.per_game("a", 5) == pytest.approx(7.0 * ratio)


def test_who_keeps_todays_numbers() -> None:
    four: tuple[float | None, ...] = (30.0,) * 4
    empty: tuple[float | None, ...] = (None,) * 4
    outlook = _outlook(
        {"a": four, "up": four, "down": empty, "def": four},
        {"a": four, "up": four, "down": empty, "def": four},
        a="Out",
        up="Questionable",
    )
    # Ruled out today, none for him, no number at all, a defense: today's.
    for pid in ("a", "b", "down", "def"):
        assert outlook.expected(pid, 5) == 5.0, pid
        assert outlook.outlook(pid, 6, 5) == 6.0, pid
        assert outlook.per_game(pid, 5) == 7.0, pid
    assert outlook.used == {"up"}
    assert outlook.ruled_out == {"a"}


@pytest.mark.parametrize("tag", ["Out", "Doubtful", "IR", "PUP", "Sus", "NA"])
def test_every_tag_that_rules_him_out_overrides_the_forecast(tag: str) -> None:
    assert _outlook(a=tag).expected("a", 5) == 5.0


# ------------------------- this week is Sleeper's number, read now (issue #1881)


@dataclass(frozen=True)
class Now:
    """Today's numbers as the live page has them: this week is Sleeper's current
    projection times its doubt share, 0 for a player who is ruled out; later weeks 6."""

    players: Mapping[str, LivePlayer]

    def per_game(self, player_id: str, week: int) -> float:
        return 7.0

    def expected(self, player_id: str, week: int) -> float:
        player = self.players[player_id]
        return 0.0 if player.chance == 0.0 else player.counted

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.expected(player_id, now) if week <= now else 6.0

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> Now:
        return Now(players)


def _now(**players: LivePlayer) -> WednesdayOutlook:
    """Everyone has the forecast 10, 12, a bye, 8 in PPR, and scores as PPR does."""
    four: tuple[float | None, ...] = (10.0, 12.0, None, 8.0)
    form = Form(dict.fromkeys(players, 10.0))
    made = made_of(dict.fromkeys(players, four), dict.fromkeys(players, (10.0, 10.0, None, 10.0)))
    return WednesdayOutlook(Now(players), 5, players, made, form, form)  # type: ignore[arg-type]


def test_a_forecast_player_is_sleepers_number_this_week_and_the_forecast_later() -> None:
    # A fill-in: 3 by the forecast's last games, 17 since his starter was hurt.
    outlook = _now(fill=_player("fill", this_week=17.0), same=_player("same", this_week=10.0))
    assert outlook.used == {"fill", "same"}
    assert outlook.expected("fill", 5) == outlook.outlook("fill", 5, 5) == 17.0
    assert outlook.outlook("fill", 4, 5) == 17.0  # a week already past reads as this one
    assert outlook.outlook("fill", 6, 5) == pytest.approx(12.0)
    assert outlook.outlook("fill", 7, 5) == 6.0  # the forecast's bye: today's
    assert outlook.outlook("fill", 8, 5) == pytest.approx(8.0)
    assert outlook.outlook("fill", 9, 5) == pytest.approx(6.0)  # 30 against the app's 30
    assert outlook.per_game("fill", 5) == pytest.approx(7.0)
    assert outlook.expected("same", 5) == 10.0


def test_a_questionable_player_is_marked_down_this_week() -> None:
    hurt = replace(_player("hurt", injury="Questionable", this_week=12.0), share=0.75)
    outlook = _now(hurt=hurt)
    assert outlook.used == {"hurt"}
    assert outlook.expected("hurt", 5) == pytest.approx(9.0)
    assert outlook.outlook("hurt", 6, 5) == pytest.approx(12.0)


@pytest.mark.parametrize("tag", ["Out", "Doubtful", "IR", "PUP", "Sus", "NA"])
def test_a_ruled_out_player_is_worth_nothing_this_week_as_before(tag: str) -> None:
    outlook = _now(gone=_player("gone", injury=tag, this_week=9.0))
    assert outlook.ruled_out == {"gone"}
    assert not outlook.used
    assert outlook.expected("gone", 5) == 0.0
    assert outlook.outlook("gone", 6, 5) == 6.0  # today's, not the forecast's


def test_without_a_number_from_sleeper_the_forecast_stands_in_this_week() -> None:
    # His team plays (the forecast has a row for the week) and he isn't ruled out.
    outlook = _now(blank=_player("blank", this_week=0.0))
    assert outlook.expected("blank", 5) == pytest.approx(10.0)
    assert outlook.outlook("blank", 6, 5) == pytest.approx(12.0)
    # Questionable with no number: still the forecast's, never a made-up 0.
    doubt = _now(blank=_player("blank", injury="Questionable", this_week=0.0))
    assert doubt.expected("blank", 5) == pytest.approx(10.0)


def test_a_forecast_bye_this_week_is_todays_number_even_at_nothing() -> None:
    players = {"off": _player("off", this_week=0.0)}
    form = Form({"off": 10.0})
    made = made_of({"off": (None, 12.0, 9.0, 8.0)}, {"off": (None, 10.0, 10.0, 10.0)})
    outlook = WednesdayOutlook(Now(players), 5, players, made, form, form)  # type: ignore[arg-type]
    assert outlook.expected("off", 5) == 0.0
    assert outlook.outlook("off", 6, 5) == pytest.approx(12.0)


def test_a_player_without_a_forecast_is_unchanged() -> None:
    players = {"new": _player("new", this_week=11.0), "has": _player("has", this_week=4.0)}
    form = Form(dict.fromkeys(players, 10.0))
    four: tuple[float | None, ...] = (10.0,) * 4
    made = made_of({"has": four}, {"has": four})
    outlook = WednesdayOutlook(Now(players), 5, players, made, form, form)  # type: ignore[arg-type]
    assert outlook.used == {"has"}
    assert outlook.expected("new", 5) == 11.0
    assert outlook.outlook("new", 6, 5) == 6.0
    assert outlook.per_game("new", 5) == 7.0


def test_a_kicker_and_a_defense_are_unchanged() -> None:
    outlook = _now(
        k=_player("k", Position.K, this_week=9.0), d=_player("d", Position.DEF, this_week=0.0)
    )
    assert not outlook.used
    assert (outlook.expected("k", 5), outlook.expected("d", 5)) == (9.0, 0.0)
    assert outlook.outlook("k", 6, 5) == outlook.outlook("d", 6, 5) == 6.0


def test_a_healed_player_reads_his_cleared_number_this_week() -> None:
    outlook = _now(hurt=_player("hurt", injury="Out", this_week=9.0))
    cleared = {"hurt": _player("hurt", this_week=9.0)}
    healed = outlook.healthy(cleared, "hurt")
    assert healed.expected("hurt", 5) == 9.0
    assert healed.outlook("hurt", 6, 5) == 6.0


def test_this_weeks_number_never_moves_the_later_weeks_ratio() -> None:
    low = _now(p=_player("p", this_week=1.0))
    high = _now(p=_player("p", this_week=30.0))
    assert low.per_game("p", 5) == high.per_game("p", 5)
    for week in range(6, 12):
        assert low.outlook("p", week, 5) == high.outlook("p", week, 5), week


@dataclass(frozen=True)
class Weekly:
    """Form points per game by player, different in each week, over several positions."""

    points: Mapping[int, Mapping[str, float]]
    positions: Mapping[str, Position]

    @property
    def stats(self) -> Stats:
        return Stats(self.positions)

    def per_game(self, player_id: str, week: int) -> float:
        return self.points.get(week, {}).get(player_id, 0.0)


def test_the_positions_factor_is_its_best_thirty_by_their_form_deciding_week_two() -> None:
    # 30 good receivers, 5 poor ones listed first, and backs that must not count.
    poor = {f"poor{i}": 3.0 for i in range(5)}
    good = {f"good{i:02d}": 10.0 for i in range(30)}
    backs = {f"back{i}": 50.0 for i in range(3)}
    mine = {"edge": 2.0, "own": 10.0}
    ppr_two = {**poor, **good, **backs, "own": 4.0, "edge": 1.0}
    league_two = {
        **dict.fromkeys(poor, 3.0),
        **dict.fromkeys(good, 7.0),
        **dict.fromkeys(backs, 50.0),
    }
    positions = {p: Position.WR for p in (*poor, *good, *mine)}
    positions |= dict.fromkeys(backs, Position.RB)
    # In week 5, the deciding one, "own" and "edge" score half of their PPR form.
    ppr = Weekly({2: ppr_two, 5: {"own": 10.0, "edge": 2.0}}, positions)
    league = Weekly({2: league_two, 5: {"own": 5.0, "edge": 1.0}}, positions)
    players = {p: _player(p, Position.WR) for p in ("own", "edge", "good00")}
    four: tuple[float | None, ...] = (10.0,) * 4
    made = made_of(dict.fromkeys(players, four), dict.fromkeys(players, four))
    outlook = WednesdayOutlook(Today(), 5, players, made, league, ppr)  # type: ignore[arg-type]
    level = 0.7
    assert outlook.outlook("good00", 6, 5) == pytest.approx(10.0 * level)  # no PPR form now
    assert outlook.outlook("own", 6, 5) == pytest.approx(10.0 * 0.5)  # this week's form
    assert outlook.outlook("edge", 6, 5) == pytest.approx(10.0 * 0.5)  # 2.0 is enough


def test_only_the_four_forecast_positions_use_it() -> None:
    players = {p.value: _player(p.value, p) for p in Position}
    four: tuple[float | None, ...] = (30.0,) * 4
    made = made_of(dict.fromkeys(players, four), dict.fromkeys(players, four))
    form = Form(dict.fromkeys(players, 10.0))
    outlook = WednesdayOutlook(Today(), 5, players, made, form, form)  # type: ignore[arg-type]
    assert outlook.used == {"QB", "RB", "WR", "TE"}


def test_each_healed_player_stays_healed() -> None:
    outlook = _outlook()
    healed = outlook.healthy(outlook.players, "a").healthy(outlook.players, "up")
    assert healed.expected("a", 5) == healed.expected("up", 5) == 5.0


def test_another_deciding_week_and_a_healed_player_are_todays() -> None:
    outlook = _outlook()
    assert outlook.outlook("a", 7, 6) == 6.0
    healed = outlook.healthy(outlook.players, "a")
    assert healed.expected("a", 5) == 5.0
    assert healed.inner == Today(frozenset({"a"}))
    assert healed.outlook("a", 6, 5) == 6.0
    assert outlook.outlook("a", 6, 5) == pytest.approx(12.0 * 0.8)


# ----------------------------------------------- the advice on made-up looks

LINEUP = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", "BN", "BN", "BN", "BN"]
COUNTS = {Position.QB: 6, Position.RB: 14, Position.WR: 14, Position.TE: 6,
          Position.K: 4, Position.DEF: 4}  # fmt: skip


@dataclass(frozen=True)
class Table:
    """One made-up look's numbers, as the saved looks hold them."""

    week: int
    values: Mapping[str, tuple[float, float, tuple[float, ...]]]

    def per_game(self, player_id: str, week: int) -> float:
        return self.values[player_id][0] if player_id in self.values else 0.0

    def expected(self, player_id: str, week: int) -> float:
        return self.values[player_id][1] if player_id in self.values else 0.0

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.values[player_id][2][week - now] if player_id in self.values else 0.0

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> Table:
        return self


@dataclass(frozen=True)
class Look:
    week: int
    players: Mapping[str, LivePlayer]
    table: Table
    roster: tuple[str, ...]
    rostered: frozenset[str]
    budget: int | None
    locked: Mapping[str, RosterSlot]


def _look(number: int) -> Look:
    """Look ``number``: odd ones are Sunday's, and every other one of those has two
    starters whose games have started."""
    rng = random.Random(724_000 + number)  # noqa: S311 - made-up data
    week = rng.randint(2, 16)
    weeks = 18 - week
    players: dict[str, LivePlayer] = {}
    values: dict[str, tuple[float, float, tuple[float, ...]]] = {}
    for position, count in COUNTS.items():
        for i in range(count):
            pid = f"{position.value}{i:02d}"
            level = rng.uniform(2.0, 18.0)
            now = level * rng.uniform(0.6, 1.4)
            later = tuple(level * rng.uniform(0.7, 1.3) for _ in range(weeks - 1))
            players[pid] = _player(pid, position, this_week=now)
            values[pid] = (level, now, (now, *later))
    mine: list[str] = []
    for slot in ("QB", "QB", "RB", "RB", "RB", "RB", "WR", "WR", "WR", "WR", "TE", "K", "DEF"):
        mine.append(rng.choice([p for p in players if p.startswith(slot) and p not in mine]))
    others = [p for p in players if p not in mine]
    theirs = rng.sample(others, len(others) // 2)
    locked: dict[str, RosterSlot] = {}
    if number % 4 == 1:
        starters = {"RB": RosterSlot.RB, "WR": RosterSlot.WR}
        for kind, slot in starters.items():
            locked[next(p for p in mine if p.startswith(kind))] = slot
    budget = rng.randint(0, 100) if number % 3 else None
    return Look(week, players, Table(week, values), tuple(mine),
                frozenset(mine) | frozenset(theirs), budget, locked)  # fmt: skip


def _frozen(look: Look) -> list[list[object]]:
    """The tested version's answer: the repo's helper on a view built here, apart from
    the live path."""
    view = SeatView(
        week=look.week,
        remaining=tuple(range(look.week, 18)),
        roster=frozenset(look.roster),
        free=frozenset(look.players) - look.rostered,
        budget=look.budget,
        roster_cap=sum(1 for s in LINEUP if s not in NOT_ROSTER),
        seats=lineup_seats(LINEUP),
        positions={p: x.position for p, x in look.players.items() if x.position is not None},
        knowledge=look.table,
        locked=look.locked,
    )
    claims = Helper(min_gain=2.0, max_moves=4).claims(view)
    return [
        [c.add, c.drop, None if look.budget is None else c.bid, round(c.gain, 6)] for c in claims
    ]


def _live(look: Look, helper: Helper = SMALL_MOVES_HELPER) -> LiveAdvice:
    return advise(
        week=look.week,
        roster_positions=LINEUP,
        roster=look.roster,
        rostered=look.rostered,
        players=look.players,
        budget_left=look.budget,
        projections_at=None,
        knowledge=look.table,
        helper=helper,
        season_end=17,
        started=frozenset(look.locked),
        locked=look.locked,
    )


LOOKS = range(48)


def test_the_live_path_answers_as_the_tested_version() -> None:
    saved = json.loads(ANSWERS.read_text(encoding="utf-8"))
    answers = []
    for number in LOOKS:
        look = _look(number)
        got = [
            [m.add.player_id, None if m.drop is None else m.drop.player_id, m.bid,
             round(m.gain, 6)]
            for m in _live(look).moves
        ]  # fmt: skip
        assert got == _frozen(look), number
        answers.append(got)
    assert answers == saved
    # The looks reach what differs from the usual helper.
    moves = [m for answer in answers for m in answer]
    assert any(len(a) == 4 for a in answers)
    assert any(float(str(m[3])) < 6.0 for m in moves)
    assert any(len(_live(_look(n), HELPER).moves) < len(answers[n]) for n in LOOKS)


def test_the_usual_helper_still_shows_up_to_five() -> None:
    assert max(len(_live(_look(n), Helper(min_gain=0.1)).moves) for n in LOOKS) == 5


# -------------------------------------------------------------- the clock

LEAGUE_ID = "1180000000000000724"
ME = "100000000000000001"
KICKOFF = datetime(2026, 10, 2, 0, 15, tzinfo=UTC)  # a Thursday night
LAST_KICKOFF = KICKOFF + timedelta(days=4)


def _projection(pid: str, pos: str, pts: float) -> dict[str, Any]:
    player = {"first_name": "P", "last_name": pid, "position": pos, "team": "KC"}
    return {"player_id": pid, "stats": {"pts_std": pts, "pts_ppr": pts}, "player": player}


PROJECTED = [
    _projection("q1", "QB", 20), _projection("r1", "RB", 9), _projection("w1", "WR", 9),
    _projection("fa", "RB", 8), _projection("x", "RB", 11),
]  # fmt: skip


class Lines:
    def __init__(self, at: datetime, kickoffs: tuple[datetime, ...] | None) -> None:
        self.at = at
        self.kickoffs = kickoffs

    def now(self) -> datetime:
        return self.at

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines | None:
        if self.kickoffs is None:
            return None
        teams = ("BUF", "MIA", "NYJ")
        games = {t: Game(None, None, True, k) for t, k in zip(teams, self.kickoffs, strict=False)}
        return WeekLines(games, self.at)


class Reader:
    def __init__(self, made: Forecast | None) -> None:
        self.made = made
        self.asked: list[tuple[str, int]] = []

    def use_weekly(self, weekly: object) -> None:
        self.weekly = weekly

    async def week(self, season: str, week: int) -> Forecast | None:
        self.asked.append((season, week))
        return self.made


FORECAST = made_of({"fa": (20.0,) * 4}, {"fa": (8.0,) * 4})
BENCH = made_of({"fa": (20.0,) * 4, "bench": (60.0,) * 4}, {"fa": (8.0,) * 4, "bench": (2.0,) * 4})


def _sleeper(
    fake: FakeSleeperAPI,
    week: int,
    kind: int = 0,
    *,
    mine: tuple[str, ...] = ("q1", "r1", "w1"),
    extra: list[dict[str, Any]] | None = None,
    rec: float = 1.0,
) -> None:
    projected = [*PROJECTED, *(extra or [])]
    fake.responses.update({
        f"/league/{LEAGUE_ID}": {
            "league_id": LEAGUE_ID, "season": "2026",
            "roster_positions": ["QB", "RB", "WR", "FLEX", "BN"],
            "scoring_settings": {"rec": rec}, "settings": {"type": kind},
        },
        f"/league/{LEAGUE_ID}/rosters": [
            {"roster_id": 1, "owner_id": ME, "players": list(mine)},
            {"roster_id": 2, "owner_id": "2", "players": ["x"]},
        ],
        f"/league/{LEAGUE_ID}/users": [],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": week},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip
    season = [{**p, "stats": {k: 17 * v for k, v in p["stats"].items()}} for p in projected]
    for base, payload in (
        (DEFAULT_WEEKLY_PROJECTIONS_URL, projected),
        (DEFAULT_PROJECTIONS_URL, season),
    ):
        fake.router.get(url__startswith=f"{base}/projections/").mock(
            return_value=httpx.Response(200, json=payload)
        )

    def stats(request: httpx.Request) -> httpx.Response:
        number = int(request.url.path.rsplit("/", 1)[1])
        rows = [
            {**p, "week": number, "stats": {**p["stats"], "rec": _catches(p["player_id"])}}
            for p in projected
        ]
        return httpx.Response(200, json=rows)

    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/").mock(side_effect=stats)


def _catches(player_id: str) -> float:
    """Receptions a week, unlike from player to player, so scorings differ."""
    return {"fa": 8.0, "r1": 1.0, "x": 3.0}.get(player_id, 2.0)


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    real = advise

    def spy(**kwargs: Any) -> LiveAdvice:
        calls.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(service_module, "advise", spy)
    return calls


def _ask(
    lines: Lines | None,
    reader: Reader | None,
    *,
    owner: bool = True,
    form: bool = True,
    stand_in: Path | None = None,
) -> LiveAdvice:
    async def run() -> LiveAdvice:
        async with SleeperClient() as client:
            standing = None
            if stand_in is not None:
                standing = StandIn(stand_in, client, mode="own", store=_Store())  # type: ignore[arg-type]
            service = WaiverService(
                client,
                wednesday=reader,  # type: ignore[arg-type]
                in_season_form=form,
                stand_in=standing,
            )
            return await service.advice(LEAGUE_ID, "me_user", lines=lines, owner=owner)  # type: ignore[arg-type]

    return asyncio.run(run())


HOUR = timedelta(hours=1)
SMALL, USUAL = SMALL_MOVES_HELPER, None
ROWS = [
    # (name, week, when, forecast, helper, forecast used)
    ("Tuesday, stats not all in", 4, KICKOFF - 48 * HOUR, None, USUAL, False),
    ("week 1", 1, KICKOFF - 24 * HOUR, None, USUAL, False),
    ("Wednesday", 4, KICKOFF - 24 * HOUR, FORECAST, SMALL, True),
    ("a minute before the first kickoff", 4, KICKOFF - timedelta(minutes=1), FORECAST, SMALL, True),
    ("the first kickoff", 4, KICKOFF, FORECAST, SMALL, False),
    ("Sunday without a forecast", 4, KICKOFF + 65 * HOUR, None, SMALL, False),
    ("the last game on", 4, LAST_KICKOFF + HOUR, FORECAST, SMALL, False),
    ("the last game over", 4, LAST_KICKOFF + GAME_LENGTH, FORECAST, USUAL, False),
    ("week 17", 17, KICKOFF - 24 * HOUR, FORECAST, SMALL, True),
]


@pytest.mark.parametrize(
    ("week", "when", "made", "helper", "used"), [r[1:] for r in ROWS], ids=[r[0] for r in ROWS]
)
def test_numbers_and_floor_by_the_time_of_the_week(
    fake_sleeper: FakeSleeperAPI,
    seen: list[dict[str, Any]],
    week: int,
    when: datetime,
    made: Forecast | None,
    helper: Helper | None,
    used: bool,
) -> None:
    _sleeper(fake_sleeper, week)
    advice = _ask(Lines(when, (KICKOFF, KICKOFF + 65 * HOUR, LAST_KICKOFF)), Reader(made))
    (call,) = seen
    assert call["helper"] == helper
    assert isinstance(call["knowledge"], WednesdayOutlook) == used
    assert (advice.small_moves, advice.wednesday_forecast) == (helper is SMALL, used)
    assert isinstance(call["lineup"], LiveForm)


@pytest.mark.parametrize("first", [-24, -48], ids=["a Wednesday", "a Friday after Thursday off"])
def test_an_early_first_game_ends_the_forecasts_time(
    fake_sleeper: FakeSleeperAPI, seen: list[dict[str, Any]], first: int
) -> None:
    _sleeper(fake_sleeper, 4)
    opener = KICKOFF + first * HOUR
    reader = Reader(FORECAST)
    before = _ask(Lines(opener - HOUR, (opener, LAST_KICKOFF)), reader)
    after = _ask(Lines(opener + HOUR, (opener, LAST_KICKOFF)), reader)
    assert (before.wednesday_forecast, before.small_moves) == (True, True)
    assert (after.wednesday_forecast, after.small_moves) == (False, True)


def test_the_outlook_reads_this_leagues_scoring_and_ppr(
    fake_sleeper: FakeSleeperAPI, seen: list[dict[str, Any]]
) -> None:
    _sleeper(fake_sleeper, 4, rec=0.5)
    _ask(Lines(KICKOFF - HOUR, (KICKOFF,)), Reader(FORECAST))
    outlook = seen[0]["knowledge"]
    assert isinstance(outlook, WednesdayOutlook)
    rows = [
        SleeperStatRow.model_validate(
            {**p, "week": w, "stats": {**p["stats"], "rec": _catches(p["player_id"])}}
        )
        for w in (1, 2, 3)
        for p in PROJECTED
    ]
    weekly = [rows[i : i + len(PROJECTED)] for i in range(0, len(rows), len(PROJECTED))]
    season = [
        SleeperStatRow.model_validate({**p, "stats": {k: 17 * v for k, v in p["stats"].items()}})
        for p in PROJECTED
    ]
    half, full = (
        Knowledge(
            form_stats(4, weekly, season, league_scoring(rec)),
            News.RESULTS,
            estimate=Estimate.FORM,
        )
        for rec in (0.5, 1.0)
    )
    own = half.per_game("fa", 4) / full.per_game("fa", 4)
    best = sorted(("fa", "r1", "x"), key=lambda p: -full.per_game(p, 2))
    level = sum(half.per_game(p, 2) for p in best) / sum(full.per_game(p, 2) for p in best)
    factor = min(2.0 * level, max(0.5 * level, own))
    assert factor < 0.9  # half PPR scores a catching back clearly lower
    assert outlook.outlook("fa", 5, 4) == pytest.approx(20.0 * factor)
    # This week is Sleeper's number in the league's own scoring, as the lineup reads it.
    assert outlook.expected("fa", 4) == seen[0]["lineup"].expected("fa", 4) > 0


def test_the_top_move_follows_a_free_players_number_read_now(
    fake_sleeper: FakeSleeperAPI, seen: list[dict[str, Any]]
) -> None:
    """Issue #1881. "hot" did little in the games the forecast knows (2 a week) and
    Sleeper now projects 30 for him this week; "fa" is the forecast's favourite."""
    extra = [_projection("hot", "RB", 30)]
    made = made_of({"fa": (12.0,) * 4, "hot": (2.0,) * 4}, {"fa": (8.0,) * 4, "hot": (2.0,) * 4})
    lines = Lines(KICKOFF - 24 * HOUR, (KICKOFF,))
    _sleeper(fake_sleeper, 4, extra=extra)
    advice = _ask(lines, Reader(made))
    assert advice.wednesday_forecast
    outlook = seen[0]["knowledge"]
    assert isinstance(outlook, WednesdayOutlook)
    assert {"fa", "hot"} <= outlook.used
    assert outlook.expected("hot", 4) == pytest.approx(30.0)
    assert outlook.outlook("hot", 5, 4) == pytest.approx(2.0)
    assert advice.moves[0].add.player_id == "hot"
    assert advice.moves[0].gain > 15
    # The same league with "hot" at the 2 the forecast expected: the favourite leads.
    seen.clear()
    _sleeper(fake_sleeper, 4, extra=[_projection("hot", "RB", 2)])
    calm = _ask(lines, Reader(made))
    assert calm.moves[0].add.player_id == "fa"


def test_the_forecast_values_the_move_but_not_the_lineup(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    mine = ("q1", "r1", "w1", "w2", "bench")
    extra = [_projection("w2", "WR", 7), _projection("bench", "RB", 2)]
    _sleeper(fake_sleeper, 4, mine=mine, extra=extra)
    lines = Lines(KICKOFF - 24 * HOUR, (KICKOFF,))
    without = _ask(lines, Reader(None))
    with_it = _ask(lines, Reader(BENCH))
    gain = {m.add.player_id: m.gain for m in with_it.moves}["fa"]
    assert gain > 20
    assert gain > max((m.gain for m in without.moves if m.add.player_id == "fa"), default=0.0)
    assert "bench" not in without.starters
    assert with_it.starters == without.starters
    assert with_it.roster == without.roster


@pytest.mark.parametrize(
    ("owner", "kind", "form", "lines"),
    [
        (False, 0, True, True),  # another account
        (True, 3, True, True),  # a guillotine league
        (True, 0, False, True),  # no games of this season: season projections
        (True, 0, True, False),  # no schedule
    ],
    ids=["another account", "guillotine", "no form", "no schedule"],
)
@pytest.mark.parametrize("when", [KICKOFF - 24 * HOUR, KICKOFF + HOUR], ids=["before", "after"])
def test_everyone_and_everything_else_is_as_before(
    fake_sleeper: FakeSleeperAPI,
    seen: list[dict[str, Any]],
    owner: bool,
    kind: int,
    form: bool,
    lines: bool,
    when: datetime,
) -> None:
    _sleeper(fake_sleeper, 4, kind)
    reader = Reader(FORECAST)
    advice = _ask(
        Lines(when, (KICKOFF, LAST_KICKOFF)) if lines else None, reader, owner=owner, form=form
    )
    (call,) = seen
    assert call["helper"] is None
    assert call["knowledge"] is call["lineup"]
    assert (advice.small_moves, advice.wednesday_forecast, reader.asked) == (False, False, [])


def test_stand_in_numbers_keep_the_usual_floor(
    fake_sleeper: FakeSleeperAPI, seen: list[dict[str, Any]], tmp_path: Path
) -> None:
    _sleeper(fake_sleeper, 4)
    fake_sleeper.responses["/players/nfl"] = {p["player_id"]: p["player"] for p in PROJECTED}
    reader = Reader(FORECAST)
    advice = _ask(Lines(KICKOFF - HOUR, (KICKOFF,)), reader, stand_in=tmp_path)
    assert advice.weekly_source != "sleeper"
    assert seen[0]["helper"] is None
    assert (advice.small_moves, reader.asked) == (False, [])


def test_the_reader_shares_the_services_weekly_stats() -> None:
    reader = Reader(None)
    service = WaiverService(SleeperClient(), wednesday=reader)  # type: ignore[arg-type]
    assert reader.weekly is service._weekly is not None


def test_the_route_reads_the_apps_forecast_and_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    _sleeper(fake_sleeper, 4)
    reader = Reader(FORECAST)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        app.state.wednesday = reader
        app.state.game_lines = Lines(KICKOFF - HOUR, (KICKOFF,))
        response = api.get(
            f"/api/v1/sleeper/leagues/{LEAGUE_ID}/waivers", params={"user": "me_user"}
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["smallMoves"], body["wednesdayForecast"]) == (True, True)
    assert reader.asked == [("2026", 4)]


def test_a_forecast_for_nobody_here_changes_nothing(
    fake_sleeper: FakeSleeperAPI, seen: list[dict[str, Any]]
) -> None:
    _sleeper(fake_sleeper, 4)
    advice = _ask(Lines(KICKOFF - HOUR, (KICKOFF,)), Reader(made_of({}, {})))
    assert seen[0]["helper"] is None
    assert not advice.small_moves


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (KICKOFF - HOUR, Window.BEFORE_KICKOFF),
        (KICKOFF, Window.GAMES_ON),
        (LAST_KICKOFF + GAME_LENGTH - HOUR, Window.GAMES_ON),
        (LAST_KICKOFF + GAME_LENGTH, Window.OTHER),
    ],
)
def test_the_window(now: datetime, expected: Window) -> None:
    games = {t: Game(None, None, True, k) for t, k in (("BUF", KICKOFF), ("MIA", LAST_KICKOFF))}
    assert week_window(WeekLines(games, now), now) is expected
    assert week_window(None, now) is Window.OTHER
    assert week_window(WeekLines({}, now), now) is Window.OTHER
