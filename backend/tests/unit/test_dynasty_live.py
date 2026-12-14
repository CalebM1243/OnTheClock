"""Telling dynasty startups and rookie drafts apart in a live room."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.projections import (
    STAT_ROWS,
    SleeperStatMetadata,
    SleeperStatRow,
    rookie_season,
)
from ontheclock.domain import (
    DraftContext,
    DraftSettings,
    DraftType,
    LeagueKind,
    Position,
    RosterSlot,
    ScoringSettings,
)
from ontheclock.domain.enums import DynastyDraftKind, PlayerPool
from ontheclock.dynasty.live import LIVE_CURVES, dynasty_view, pool_baselines, room_pool
from ontheclock.dynasty.value import Prospect, project
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import AdviceService, ProjectionStore
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.valuation.value import Baseline
from tests.conftest import load_sleeper
from tests.factories import STANDARD_LINEUP, make_context
from tests.unit.test_sessions_advice import (
    QUICK,
    Clock,
    Followed,
    Odds,
    Sleeper,
    draft_season,
    made_up_rows,
    service_with,
)
from tests.unit.test_sleeper_mapping import context_for


def settings(rounds: int, pool: PlayerPool = PlayerPool.ALL) -> DraftSettings:
    return DraftSettings(draft_type=DraftType.SNAKE, teams=4, rounds=rounds, player_pool=pool)


@pytest.mark.parametrize(
    ("kind", "label", "rounds", "pool", "expected"),
    [
        (LeagueKind.REDRAFT, "ppr", 15, PlayerPool.ALL, None),
        (LeagueKind.DYNASTY, "ppr", 25, PlayerPool.ALL, DynastyDraftKind.STARTUP),
        (LeagueKind.DYNASTY, "dynasty_ppr", 25, PlayerPool.VETERANS, DynastyDraftKind.STARTUP),
        # A room on dynasty rankings outside a dynasty league: a startup set up as a mock.
        (LeagueKind.MOCK, "dynasty_2qb", 25, PlayerPool.ALL, DynastyDraftKind.STARTUP),
        (LeagueKind.DYNASTY, "dynasty_ppr", 4, PlayerPool.ALL, DynastyDraftKind.ROOKIE),
        (LeagueKind.DYNASTY, "ppr", 25, PlayerPool.ROOKIES, DynastyDraftKind.ROOKIE),
        (LeagueKind.MOCK, "ppr", 5, PlayerPool.ROOKIES, DynastyDraftKind.ROOKIE),
        # Short, but not a dynasty league: not a rookie draft.
        (LeagueKind.MOCK, "dynasty_ppr", 4, PlayerPool.ALL, DynastyDraftKind.STARTUP),
    ],
)
def test_dynasty_kind(
    kind: LeagueKind,
    label: str,
    rounds: int,
    pool: PlayerPool,
    expected: DynastyDraftKind | None,
) -> None:
    context = make_context(
        rounds=rounds,
        lineup=STANDARD_LINEUP,
        league_kind=kind,
        settings=settings(rounds, pool),
        scoring=ScoringSettings(platform_label=label),
    )
    assert context.roster.starters == len([s for s in STANDARD_LINEUP if s is not RosterSlot.BENCH])
    assert context.dynasty_kind is expected


@pytest.mark.parametrize(
    ("player_type", "pool"),
    [
        (None, PlayerPool.ALL),
        (0, PlayerPool.ALL),
        (1, PlayerPool.ROOKIES),
        (2, PlayerPool.VETERANS),
    ],
)
def test_sleeper_player_type_sets_the_pool(player_type: int | None, pool: PlayerPool) -> None:
    raw = load_sleeper("league_snake_3rr", "draft")
    draft_settings = dict(raw["settings"]) | {"player_type": player_type}
    context = context_for("league_snake_3rr", settings=draft_settings)
    assert context.settings.player_pool is pool


# ------------------------------------------------------------- rows and the pool

ROOKIE_EVERY = 4


def rows_with_rookies(players: int = 40) -> list[SleeperStatRow]:
    """``made_up_rows`` where every 4th player is a 2027 rookie and the rest are older."""
    rows = made_up_rows(players)
    out = []
    for n, row in enumerate(rows):
        assert row.player is not None
        year = "2027" if n % ROOKIE_EVERY == 0 else "2020"
        player = row.player.model_copy(
            update={"metadata": SleeperStatMetadata(rookie_year=year), "years_exp": None}
        )
        out.append(row.model_copy(update={"player": player}))
    return out


def test_rookie_season_from_the_list_then_from_experience() -> None:
    raw = {"player_id": "1", "season": "2027", "player": {"years_exp": 2}}
    assert rookie_season(STAT_ROWS.validate_python([raw])[0]) == 2025
    listed = raw | {"player": {"years_exp": 2, "metadata": {"rookie_year": "2024"}}}
    assert rookie_season(STAT_ROWS.validate_python([listed])[0]) == 2024
    odd = raw | {"player": {"years_exp": -1, "metadata": "x"}}
    assert rookie_season(STAT_ROWS.validate_python([odd])[0]) is None
    assert rookie_season(STAT_ROWS.validate_python([{"player_id": "2"}])[0]) is None


def test_the_pool_keeps_rookies_or_everyone_else() -> None:
    rows = rows_with_rookies(8)
    baselines = [
        Baseline(player_id=f"sleeper:{n}", position=Position.RB, points=100.0) for n in range(8)
    ]
    rookies = pool_baselines(baselines, rows, PlayerPool.ROOKIES, 2027)
    assert [b.player_id for b in rookies] == ["sleeper:0", "sleeper:4"]
    veterans = pool_baselines(baselines, rows, PlayerPool.VETERANS, 2027)
    assert len(veterans) == 6
    assert "sleeper:0" not in {b.player_id for b in veterans}
    assert pool_baselines(baselines, rows, PlayerPool.ALL, 2027) == baselines
    # Next season's rookies are not this season's.
    assert pool_baselines(baselines, rows, PlayerPool.ROOKIES, 2028) == []


# ------------------------------------------------------------- the view


def dynasty_context(rounds: int = 4, pool: PlayerPool = PlayerPool.ALL) -> DraftContext:
    return make_context(
        teams=2,
        rounds=rounds,
        lineup=[RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH],
        league_kind=LeagueKind.DYNASTY,
        settings=DraftSettings(
            draft_type=DraftType.SNAKE, teams=2, rounds=rounds, player_pool=pool
        ),
    )


def test_the_view_gives_ages_and_seasons_on_the_curves() -> None:
    context = dynasty_context(rounds=10)
    baselines = {
        "sleeper:1": Baseline(player_id="sleeper:1", position=Position.RB, points=200.0),
        "sleeper:2": Baseline(player_id="sleeper:2", position=None, points=50.0),
    }
    births = {"1": date(2003, 9, 1)}
    view = dynasty_view(context, ["sleeper:1", "sleeper:2", "sleeper:3"], baselines, births)
    assert view is not None
    assert (view.kind, view.pool, view.calibrated) == (
        DynastyDraftKind.STARTUP,
        PlayerPool.ALL,
        False,
    )
    first, unknown, missing = view.players
    assert first.age == 24.0
    expected = project(Prospect("sleeper:1", "RB", 200.0, 24.0), LIVE_CURVES, view.horizon)
    assert first.seasons == pytest.approx(expected, abs=0.05)
    assert len(first.seasons) == view.horizon
    assert first.seasons[1] < 200.0
    assert (unknown.age, unknown.seasons) == (None, ())
    assert (missing.player_id, missing.seasons) == ("sleeper:3", ())
    assert dynasty_view(make_context(), ["sleeper:1"], baselines, births) is None


def test_a_short_dynasty_board_is_advised_on_rookies_only() -> None:
    assert room_pool(dynasty_context(rounds=2)) is PlayerPool.ROOKIES
    assert room_pool(dynasty_context(rounds=10)) is PlayerPool.ALL
    assert room_pool(dynasty_context(rounds=10, pool=PlayerPool.VETERANS)) is PlayerPool.VETERANS


# ------------------------------------------------------------- the advice service


class RookieDraft(Followed):
    def __init__(self, pool: PlayerPool = PlayerPool.ROOKIES, rounds: int = 4) -> None:
        self.draft_id = "d1"
        self.context = dynasty_context(rounds=rounds, pool=pool)
        self.engine = DraftEngine(self.context)
        self.made = 0


async def test_rookie_draft_advice_offers_rookies_only_with_their_view() -> None:
    sleeper = Sleeper()
    sleeper.rows = rows_with_rookies()
    service = service_with(sleeper)
    try:
        served = await service.advice(RookieDraft().session, "m1")
        options = [o.player_id for o in served.advice.advice.options]
        assert options
        assert all(int(o.split(":")[1]) % ROOKIE_EVERY == 0 for o in options)
        assert served.dynasty is not None
        assert served.dynasty.kind is DynastyDraftKind.ROOKIE
        assert [p.player_id for p in served.dynasty.players] == options
        # No player list on this server: no ages, but the seasons are there.
        assert all(p.age is None and p.seasons for p in served.dynasty.players)
    finally:
        await service.close()


async def test_a_rookie_draft_before_its_rookies_are_projected_says_so() -> None:
    sleeper = Sleeper()  # nobody's rookie season is given: no rookies
    service = service_with(sleeper)
    try:
        with pytest.raises(AdviceUnavailableError, match="2027 rookies"):
            await service.advice(RookieDraft().session, "m1")
    finally:
        await service.close()


async def test_a_veterans_startup_leaves_the_rookies_out() -> None:
    sleeper = Sleeper()
    sleeper.rows = rows_with_rookies()
    service = service_with(sleeper)
    try:
        served = await service.advice(RookieDraft(PlayerPool.VETERANS, rounds=4).session, "m1")
        options = [o.player_id for o in served.advice.advice.options]
        assert options
        assert all(int(o.split(":")[1]) % ROOKIE_EVERY for o in options)
        assert served.dynasty is not None
        assert served.dynasty.kind is DynastyDraftKind.STARTUP
    finally:
        await service.close()


async def test_ages_come_from_the_player_list_once_it_is_read() -> None:
    sleeper = Sleeper()
    sleeper.rows = rows_with_rookies()
    reads = 0

    async def fetch() -> object:
        nonlocal reads
        reads += 1
        return {"0": {"full_name": "A", "position": "RB", "birth_date": "2005-03-01"}}

    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())
    service = AdviceService(
        store, Odds().service, QUICK, today=draft_season, players=SleeperPlayerList(fetch)
    )
    try:
        first = await service.advice(RookieDraft().session, "m1")
        assert first.dynasty is not None
        # The list is read in the background, not waited for.
        assert all(p.age is None for p in first.dynasty.players)
        for _ in range(20):
            await asyncio.sleep(0)
        assert reads == 1
        assert service._birth_dates() == {"0": date(2005, 3, 1)}
    finally:
        await service.close()
        await service.players.close()


def test_the_player_list_keeps_birth_dates() -> None:
    index = SleeperIndex.from_payload(
        {
            "1": {"full_name": "A", "position": "WR", "birth_date": "2001-02-03"},
            "2": {"full_name": "B", "position": "WR", "birth_date": "2001-13-40"},
            "3": {"full_name": "C", "position": "WR", "birth_date": 2001},
        }
    )
    assert index.players["1"].birth_date == date(2001, 2, 3)
    assert index.players["2"].birth_date is None
    assert index.players["3"].birth_date is None
