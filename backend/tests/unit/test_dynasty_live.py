"""Telling dynasty startups and rookie drafts apart in a live room."""

from __future__ import annotations

import asyncio
from dataclasses import replace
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
from ontheclock.dynasty import live as dynasty_live
from ontheclock.dynasty.live import (
    LIVE_CURVES,
    dynasty_baselines,
    dynasty_view,
    pool_baselines,
    room_pool,
    season_equivalent,
)
from ontheclock.dynasty.value import Prospect, project
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import AdviceService, ProjectionStore
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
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
    # Sleeper's "0" is no season: the years in the league are used instead.
    zero = raw | {"player": {"years_exp": 0, "metadata": {"rookie_year": "0"}}}
    assert rookie_season(STAT_ROWS.validate_python([zero])[0]) == 2027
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


def births_for(rows: list[SleeperStatRow], born: str = "2005-03-01") -> dict[str, object]:
    return {row.player_id: {"full_name": "X", "position": "RB", "birth_date": born} for row in rows}


async def settle() -> None:
    """Let background reads run (they parse the list on a thread)."""
    for _ in range(50):
        await asyncio.sleep(0.002)


async def test_ages_show_at_the_same_board_once_the_list_is_read() -> None:
    sleeper = Sleeper()
    sleeper.rows = rows_with_rookies()
    reads = 0

    async def fetch() -> object:
        nonlocal reads
        reads += 1
        return births_for(sleeper.rows)

    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())
    service = AdviceService(
        store,
        Odds().service,
        QUICK,
        today=draft_season,
        players=SleeperPlayerList(fetch, PlayerListLimits(min_players=0)),
    )
    draft = RookieDraft()
    try:
        first = await service.advice(draft.session, "m1")
        assert first.dynasty is not None
        # The list is read in the background, not waited for.
        assert all(p.age is None for p in first.dynasty.players)
        await settle()
        assert reads == 1
        # Same board, no pick since: the advice is worked out again, with ages.
        second = await service.advice(draft.session, "m1")
        assert second.dynasty is not None
        assert all(p.age == 22.5 for p in second.dynasty.players)
        # And kept from then on.
        assert await service.advice(draft.session, "m1") is second
        assert reads == 1
    finally:
        await service.close()
        await service.players.close()


async def test_birth_dates_follow_a_new_read_of_the_list() -> None:
    now = [0.0]
    born = ["2005-03-01"]

    async def fetch() -> object:
        return {"1": {"full_name": "A", "position": "RB", "birth_date": born[0]}}

    players = SleeperPlayerList(
        fetch, PlayerListLimits(ttl_seconds=100.0, min_players=0), monotonic=lambda: now[0]
    )
    service = AdviceService(None, Odds().service, players=players)
    try:
        assert service._birth_dates() == {}
        await settle()
        assert service._birth_dates() == {"1": date(2005, 3, 1)}
        born[0] = "2004-01-02"
        now[0] = 200.0  # a day later, as far as the list goes
        service._birth_dates()  # starts the new read
        await settle()
        assert service._birth_dates() == {"1": date(2004, 1, 2)}
    finally:
        await service.close()
        await players.close()


class Fetches:
    """A player-list fetch the test opens and fails at will."""

    def __init__(self) -> None:
        self.calls = 0
        self.gate = asyncio.Event()
        self.fail = False

    async def __call__(self) -> object:
        self.calls += 1
        await self.gate.wait()
        if self.fail:
            raise RuntimeError("no list")
        return {"1": {"full_name": "A", "position": "RB", "birth_date": "2005-03-01"}}


async def test_index_now_starts_one_read_while_one_is_running() -> None:
    fetch = Fetches()
    players = SleeperPlayerList(fetch, PlayerListLimits(min_players=0))
    try:
        assert players.index_now() is None
        await settle()
        assert players.index_now() is None
        await settle()
        assert fetch.calls == 1
    finally:
        fetch.gate.set()
        await players.close()


async def test_index_now_reads_no_more_while_the_list_is_fresh() -> None:
    fetch = Fetches()
    fetch.gate.set()
    players = SleeperPlayerList(fetch, PlayerListLimits(min_players=0))
    try:
        players.index_now()
        await settle()
        assert players.index_now() is not None
        await settle()
        assert fetch.calls == 1
    finally:
        await players.close()


async def test_index_now_rests_after_a_failed_read() -> None:
    fetch = Fetches()
    fetch.gate.set()
    fetch.fail = True
    now = [0.0]
    players = SleeperPlayerList(
        fetch, PlayerListLimits(retry_seconds=60.0, min_players=0), monotonic=lambda: now[0]
    )
    try:
        assert players.index_now() is None
        await settle()
        assert players.index_now() is None
        await settle()
        assert fetch.calls == 1
        now[0] = 61.0
        players.index_now()
        await settle()
        assert fetch.calls == 2
    finally:
        await players.close()


async def test_an_auction_dynasty_draft_shows_its_sheets_players() -> None:
    sleeper = Sleeper()
    # An auction is priced by the room's list (standard scoring: ``adp_std``).
    sleeper.rows = [
        row.model_copy(update={"stats": row.stats | {"adp_std": float(n + 1)}})
        for n, row in enumerate(rows_with_rookies())
    ]
    service = service_with(sleeper)
    draft = RookieDraft(PlayerPool.ALL, rounds=10)
    draft.context = draft.context.model_copy(
        update={
            "settings": DraftSettings(
                draft_type=DraftType.AUCTION, teams=2, rounds=10, auction_budget=200
            )
        }
    )
    draft.engine = DraftEngine(draft.context)
    try:
        served = await service.advice(draft.session, "m1")
        sheet = served.advice.auction
        assert sheet is not None
        assert sheet.options
        assert served.dynasty is not None
        assert [p.player_id for p in served.dynasty.players] == [o.player_id for o in sheet.options]
    finally:
        await service.close()


def test_the_player_list_keeps_birth_dates() -> None:
    index = SleeperIndex.from_payload(
        {
            "1": {"full_name": "A", "position": "WR", "birth_date": "2001-02-03"},
            "2": {"full_name": "B", "position": "WR", "birth_date": "2001-13-40"},
            "3": {"full_name": "C", "position": "WR", "birth_date": 2001},
            "4": {"full_name": "D", "position": "WR", "birth_date": "2001-02-03" * 100},
        }
    )
    assert index.players["1"].birth_date == date(2001, 2, 3)
    assert index.players["2"].birth_date is None
    assert index.players["3"].birth_date is None
    assert index.players["4"].birth_date is None


# ------------------------------------------------------------- ordering by dynasty value


def test_season_equivalent() -> None:
    # Over the bar every season, the same each season: his own points.
    assert season_equivalent(200.0, (200.0, 200.0), 100.0, 0.5) == pytest.approx(200.0)
    # Fading: 100 over now, 0 over next season -> 100 + (100 + 0) / 1.5.
    assert season_equivalent(200.0, (200.0, 100.0), 100.0, 0.5) == pytest.approx(166.667, 1e-3)
    # Rising from under the bar: his own 80, plus the later season's 50 over, weighted.
    assert season_equivalent(80.0, (80.0, 150.0), 100.0, 0.5) == pytest.approx(80 + 25 / 1.5)
    # Under the bar every season: his own points.
    assert season_equivalent(80.0, (80.0, 60.0), 100.0, 0.5) == 80.0
    assert season_equivalent(80.0, (), 100.0, 0.5) == 80.0


def test_dynasty_baselines_lift_the_young_and_lower_the_old() -> None:
    context = dynasty_context(rounds=10)
    # Two backs start (2 teams x 1 slot): the bar is the third best, 140.
    baselines = [
        Baseline(player_id=f"sleeper:{n}", position=Position.RB, points=points)
        for n, points in enumerate((200.0, 195.0, 140.0, 110.0, 80.0, 50.0))
    ] + [Baseline(player_id="sleeper:99", position=None, points=50.0)]
    births = {"0": date(1994, 1, 1), "1": date(2005, 1, 1), "99": date(2000, 1, 1)}
    out = {b.player_id: b.points for b in dynasty_baselines(context, baselines, births)}
    assert out["sleeper:0"] < 200.0  # 33 years old: fades
    assert out["sleeper:1"] > out["sleeper:0"]  # 22, 5 points behind today: passes him
    assert out["sleeper:2"] == 140.0  # no birth date: unchanged
    assert out["sleeper:99"] == 50.0  # no position: unchanged


async def advice_order(
    calibrated: bool,
    monkeypatch: pytest.MonkeyPatch,
    *,
    draft: RookieDraft,
    old: int,
    young: int,
) -> list[str]:
    """Options for ``draft`` where backs ``old`` (34) and ``young`` (22) stand well
    ahead of the other backs, ``old`` a little ahead today."""
    monkeypatch.setattr(dynasty_live, "CALIBRATED", calibrated)
    sleeper = Sleeper()
    # Backs are players 0, 3, 6...
    points = {old: 200.0, young: 195.0}
    sleeper.rows = [
        row.model_copy(update={"stats": row.stats | {"pts_std": points.get(n, 150.0 - n)}})
        if n in points or n % 3 == 0
        else row
        for n, row in enumerate(rows_with_rookies())
    ]
    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())

    async def fetch() -> object:
        return {
            str(old): {"full_name": "Old", "position": "RB", "birth_date": "1993-01-01"},
            str(young): {"full_name": "Young", "position": "RB", "birth_date": "2005-01-01"},
        }

    players = SleeperPlayerList(fetch, PlayerListLimits(min_players=0))
    service = AdviceService(store, Odds().service, QUICK, today=draft_season, players=players)
    try:
        players.index_now()
        await settle()
        served = await service.advice(draft.session, "m1")
        assert served.dynasty is not None
        assert served.dynasty.calibrated is calibrated
        return [o.player_id for o in served.advice.advice.options]
    finally:
        await service.close()
        await players.close()


async def startup_order(calibrated: bool, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    draft = RookieDraft(PlayerPool.ALL, rounds=10)
    return await advice_order(calibrated, monkeypatch, draft=draft, old=0, young=3)


async def test_a_calibrated_startup_is_ordered_by_dynasty_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    today = await startup_order(False, monkeypatch)
    assert today.index("sleeper:0") < today.index("sleeper:3")
    dynasty = await startup_order(True, monkeypatch)
    assert dynasty.index("sleeper:3") < dynasty.index("sleeper:0")


async def test_a_calibrated_rookie_draft_keeps_this_seasons_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Rookies are every 4th player; 0 and 12 are rookie backs. A rookie draft is
    # advised on rookies' own value (the rookie map, once fitted), not reordered by age.
    order = {}
    for calibrated in (False, True):
        options = await advice_order(calibrated, monkeypatch, draft=RookieDraft(), old=0, young=12)
        order[calibrated] = options
        assert options.index("sleeper:0") < options.index("sleeper:12")
    assert order[True] == order[False]


def test_live_order_over_the_bar_is_the_calibrated_rank() -> None:
    from ontheclock.dynasty.aging import age_on
    from ontheclock.dynasty.rank import Candidate, DynastyModel, rank_options
    from ontheclock.valuation.replacement import Demand, replacement_levels

    # Six teams, one back each: the six best backs are all over the bar.
    context = make_context(
        teams=6,
        rounds=10,
        lineup=[RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH],
        league_kind=LeagueKind.DYNASTY,
        settings=DraftSettings(draft_type=DraftType.SNAKE, teams=6, rounds=10),
    )
    births = {str(n): date(1992 + 2 * n, 1, 1) for n in range(6)}  # ages 33 down to 23
    points = (230.0, 225.0, 215.0, 212.0, 205.0, 200.0)
    baselines = [
        Baseline(player_id=f"sleeper:{n}", position=Position.RB, points=p)
        for n, p in enumerate(points)
    ] + [
        Baseline(player_id=f"sleeper:{n}", position=Position.RB, points=100.0 - n)
        for n in range(6, 12)
    ]
    out = dynasty_baselines(context, baselines, births)
    demand = Demand.before_the_draft(context.roster, context.settings.teams)
    bar = replacement_levels(((b.position, b.points) for b in baselines), demand).of(Position.RB)
    assert bar < min(points)
    live = [b.player_id for b in sorted(out[:6], key=lambda b: -b.points)]
    season = int(context.season)
    candidates = [
        Candidate(f"sleeper:{n}", "RB", p, age=age_on(births[str(n)], season))
        for n, p in enumerate(points)
    ]
    model = DynastyModel(dynasty_live.LIVE_CURVES, None, dynasty_live.LIVE_DYNASTY)
    ranked = rank_options(candidates, model, {"RB": bar}, season=season)
    assert live == ranked
    assert live != [f"sleeper:{n}" for n in range(6)]  # age moved someone
    # The spread is in: without it the numbers differ.
    sure = replace(dynasty_live.LIVE_CURVES, spread={})
    assert [b.points for b in dynasty_baselines(context, baselines, births, curves=sure)] != [
        b.points for b in out
    ]


def test_a_later_chance_over_the_bar_raises_the_equivalent() -> None:
    # Over the bar now, under it next season: the spread gives that season a chance.
    sure = season_equivalent(150.0, (150.0, 80.0), 100.0, 1.0)
    unsure = season_equivalent(150.0, (150.0, 80.0), 100.0, 1.0, spread=78.0)
    assert sure == pytest.approx(100.0 + 50.0 / 2)
    assert unsure > sure
