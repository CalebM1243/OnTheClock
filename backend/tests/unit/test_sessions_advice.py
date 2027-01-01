"""The advice service: projections read rarely, advice worked out off the event loop,
shared, bounded and kept.

The projections are made-up rows; the advice arithmetic is the real one. Where a test
needs a calculation to take its time, the worker waits on an event the test holds.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper.projections import MAX_ROWS, STAT_ROWS, SleeperStatRow
from ontheclock.domain.enums import DraftType, Platform, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import (
    AvailabilityReport,
    PlayerOdds,
    PredictionUnavailableError,
)
from ontheclock.prediction.models import save_model
from ontheclock.recommend.live import AdviceUnavailableError, advise_draft
from ontheclock.research.check import current_findings
from ontheclock.research.store import ResearchStore
from ontheclock.sessions import DraftSession
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.advice import (
    NO_AUCTION_ODDS,
    AdviceBusyError,
    AdviceLimits,
    AdviceNotSetUpError,
    AdviceService,
    ProjectionStore,
    ProjectionsUnavailableError,
    ServedAdvice,
    auction_list,
    seasons_with_projections,
)
from ontheclock.sessions.findings import FindingsLimits, FindingsSource
from ontheclock.sessions.predictions import ModelStore, PredictionBusyError, PredictionService
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import follower
from tests.research_helpers import keep_findings, made_up_finding

LINEUP = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH]
POSITIONS = [Position.RB, Position.WR, Position.QB]
PLAYERS = 40
TEAMS = ("KC", "BUF", "DET", "SF", "PHI")


def position_of(n: int) -> Position:
    return POSITIONS[n % len(POSITIONS)]


def made_up_rows(players: int = PLAYERS, **extra: Any) -> list[SleeperStatRow]:
    """Players ``0`` to ``players - 1``, the lower the number the better."""
    return STAT_ROWS.validate_python(
        [
            {
                "player_id": str(n),
                "player": {
                    "first_name": "Player",
                    "last_name": str(n),
                    "position": position_of(n).value,
                    "team": TEAMS[n % len(TEAMS)],
                },
                "stats": {"pts_std": 300.0 - 5 * n, "rec": 40.0},
                "company": "madeup",
                "season": "2027",
                "week": None,
                "updated_at": 1_800_000_000_000,
            }
            | extra
            for n in range(players)
        ]
    )


class Followed:
    """What the service needs of a session: the draft's id and its live engine."""

    def __init__(self, draft_id: str = "d1", **context: Any) -> None:
        self.draft_id = draft_id
        self.context = make_context(teams=2, rounds=4, lineup=LINEUP, draft_id=draft_id, **context)
        self.engine = DraftEngine(self.context)
        self.made = 0

    def pick(self) -> None:
        """The next pick takes the best player left."""
        player = make_player(str(self.made), position_of(self.made))
        self.made += 1
        self.engine.apply(PickMade(pick=make_pick(self.context, self.made, player)))

    @property
    def session(self) -> DraftSession:
        return cast(DraftSession, self)


class Sleeper:
    """The platform's projections endpoint, as the test wants it to behave."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.rows: list[SleeperStatRow] = made_up_rows()
        self.error: Exception | None = None
        self.gate = asyncio.Event()
        self.gate.set()

    async def fetch(self, season: str) -> list[SleeperStatRow]:
        self.calls.append(season)
        await asyncio.wait_for(self.gate.wait(), 10)  # a forgotten gate fails, not hangs
        if self.error is not None:
            raise self.error
        return self.rows


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Odds:
    """Stands in for the prediction service."""

    def hold_while(self, busy: Callable[[], bool]) -> None:
        pass

    def wake(self) -> None:
        pass

    def __init__(self) -> None:
        self.error: Exception | None = PredictionUnavailableError(
            "dynasty drafts are not predicted"
        )
        self.report: AvailabilityReport | None = None
        self.calls = 0
        self.recent_report: AvailabilityReport | None = None
        """What ``recent`` gives: a report from a few picks ago (none by default)."""
        self.outdated = False
        """True: something the reports were worked out from has changed since."""

    def is_current(
        self, session: DraftSession, report: AvailabilityReport, client: str | None = None
    ) -> bool:
        return not self.outdated and report.engine_version == session.engine.version

    def recent(
        self, session: DraftSession, manager_id: str, client: str | None = None
    ) -> AvailabilityReport | None:
        return self.recent_report

    def words(self, session: DraftSession, client: str | None = None) -> tuple[()]:
        return ()

    async def availability(
        self, session: DraftSession, manager_id: str, *, client: str | None = None
    ) -> AvailabilityReport:
        self.calls += 1
        if self.report is not None:
            return self.report
        assert self.error is not None
        raise self.error

    @property
    def service(self) -> PredictionService:
        return cast(PredictionService, self)


def report_for(followed: Followed, manager_id: str, p_following: float) -> AvailabilityReport:
    engine = followed.engine
    turn = engine.picks_until_next_turn(manager_id)
    return AvailabilityReport(
        draft_id=followed.draft_id,
        engine_version=engine.version,
        manager_id=manager_id,
        model_name="test",
        adp_key="test",
        runs=100,
        on_the_clock=not turn.picks,
        next_pick_no=turn.next_pick_no,
        following_pick_no=None,
        picks_before_next=len(turn.picks),
        picks_before_following=None,
        players=tuple(
            PlayerOdds(
                player_id=str(n),
                name=f"Player {n}",
                position=position_of(n),
                adp=float(n + 1),
                p_next=1.0,
                p_following=p_following,
            )
            for n in range(followed.made, PLAYERS)
        ),
        opponents=(),
    )


class Hold:
    """Lets a test hold the worker thread inside the advice calculation."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.gate.set()
        self.started = threading.Event()
        self.threads: list[str] = []
        self.real = advise_draft
        self.only_version: int | None = None
        """Hold only calculations for this state of the draft; ``None`` holds all."""

    def __call__(self, engine: DraftEngine, *args: Any, **kwargs: Any) -> Any:
        self.threads.append(threading.current_thread().name)
        if self.only_version in (None, engine.version):
            self.started.set()
            if not self.gate.wait(10):
                raise RuntimeError("the test never let the worker go")
        return self.real(engine, *args, **kwargs)

    def hold(self) -> None:
        self.gate.clear()
        self.started.clear()

    async def wait_started(self) -> None:
        for _ in range(500):
            if self.started.is_set():
                return
            await asyncio.sleep(0.005)
        raise AssertionError("no calculation started")


@pytest.fixture
def hold(monkeypatch: pytest.MonkeyPatch) -> Iterator[Hold]:
    held = Hold()
    monkeypatch.setattr(advice_module, "advise_draft", held)
    yield held
    held.gate.set()  # never leave a worker waiting


QUICK = AdviceLimits(timeout_seconds=5.0)


def draft_season() -> date:
    """A day on which the made-up drafts' season (2027) is the one being played: started,
    so its own projections are read without the season before's."""
    return date(2027, 9, 5)


def service_with(
    sleeper: Sleeper,
    odds: Odds | None = None,
    limits: AdviceLimits = QUICK,
    clock: Clock | None = None,
    findings: FindingsSource | None = None,
) -> AdviceService:
    store = ProjectionStore(sleeper.fetch, limits, clock=clock or Clock())
    return AdviceService(
        store, (odds or Odds()).service, limits, today=draft_season, findings=findings
    )


# ------------------------------------------------------------------- the advice


async def test_advice_for_a_team_from_the_draft_and_the_projections(hold: Hold) -> None:
    followed, sleeper = Followed(), Sleeper()
    followed.pick()
    followed.pick()
    service = service_with(sleeper)
    try:
        served = await service.advice(followed.session, "m2", client="a")
        advice = served.advice
        assert (advice.draft_id, advice.manager_id, advice.engine_version) == ("d1", "m2", 2)
        assert (advice.on_the_clock, advice.pick_no) == (True, 3)
        taken = {"sleeper:0", "sleeper:1"}
        assert advice.advice.candidates == PLAYERS - 2
        assert not taken & {option.player_id for option in advice.advice.options}
        # m2 has the receiver (player 1): the best passer or back left is the pick.
        assert advice.advice.options[0].player_id in {"sleeper:2", "sleeper:3"}
        assert advice.roster_without_projection == ()
        # No odds for this draft: it says why, and ranks by today's value.
        assert served.no_odds_because == "dynasty drafts are not predicted"
        assert (advice.odds_engine_version, advice.advice.looked_ahead) == (None, False)
        used = served.projections
        assert (used.season, used.source, used.players) == ("2027", "madeup", PLAYERS)
        assert used.as_of is not None
        assert (used.rules_not_applied, used.standard_stats_unpaid) == ({}, ())
        assert served.research is None  # this server has no research folder
        assert sleeper.calls == ["2027"]
        # Worked out on a worker thread, not on the event loop.
        assert hold.threads
        assert all(name.startswith("advice") for name in hold.threads)
    finally:
        await service.close()


async def test_a_26_round_board_gets_advice_that_looks_ahead(tmp_path: Path) -> None:
    """The whole way, with the server's own models folder reader: pick odds reach the
    advice on a board deeper than the 22 rounds the models were trained on."""
    teams, rounds, players = 10, 26, 300
    lineup = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.SUPER_FLEX]
    table = AdpTable(
        key="2027",
        drafts=50,
        entries=tuple(
            AdpEntry(
                player_id=str(n),
                name=f"Player {n}",
                position=position_of(n),
                adp=float(n + 1),
                sd=3.0,
                drafted_share=1.0,
            )
            for n in range(players)
        ),
    )
    save_model(follower(8.0), tmp_path / "archetypes.json")
    (tmp_path / "adp.json").write_text(json.dumps(AdpBook({"2027": table}).to_dict(history=False)))
    info = {"max_rounds": 22, "min_teams": 8, "max_teams": 16}
    (tmp_path / "report.json").write_text(json.dumps({"info": info}))

    followed, sleeper = Followed(), Sleeper()
    followed.context = make_context(
        teams=teams, rounds=rounds, lineup=lineup + [RosterSlot.BENCH] * (rounds - len(lineup))
    )
    followed.engine = DraftEngine(followed.context)
    followed.pick()
    sleeper.rows = made_up_rows(players)
    odds = PredictionService(ModelStore(tmp_path, runs=200).predictor_for)
    service = AdviceService(
        ProjectionStore(sleeper.fetch, QUICK, clock=Clock()), odds, QUICK, today=draft_season
    )
    try:
        served = await service.advice(followed.session, "m2")
        assert served.no_odds_because is None
        assert served.advice.advice.looked_ahead
        assert served.advice.odds_engine_version == followed.engine.version
    finally:
        await service.close()
        await odds.close()


async def test_the_leagues_scoring_is_applied_to_the_projections() -> None:
    sleeper = Sleeper()
    ppr = Followed(scoring=ScoringSettings(points_per_reception=1.0))
    service = service_with(sleeper)
    try:
        served = await service.advice(ppr.session, "m1")
        best = served.advice.advice.options[0]
        assert best.points == pytest.approx(300.0 + 40.0)  # a point per catch
        standard = Followed("d2", scoring=ScoringSettings(points_per_reception=0.0))
        again = await service.advice(standard.session, "m1")
        assert again.advice.advice.options[0].points == pytest.approx(300.0)
        assert sleeper.calls == ["2027"]  # one payload, scored twice
    finally:
        await service.close()


async def test_odds_are_used_when_the_draft_can_be_predicted() -> None:
    followed, sleeper, odds = Followed(), Sleeper(), Odds()
    followed.pick()
    odds.report = report_for(followed, "m2", p_following=0.5)
    service = service_with(sleeper, odds)
    try:
        served = await service.advice(followed.session, "m2")
        assert served.no_odds_because is None
        assert served.advice.odds_engine_version == followed.engine.version
        assert served.advice.advice.looked_ahead
        assert served.advice.advice.options[0].next_best is not None
    finally:
        await service.close()


async def test_advice_for_a_message_never_asks_the_planner(monkeypatch: pytest.MonkeyPatch) -> None:
    followed, sleeper, asked = Followed(), Sleeper(), list[str]()
    service = service_with(sleeper)

    def apply(session: Any, manager_id: str, served: Any, **how: Any) -> Any:
        asked.append(manager_id)
        return served

    monkeypatch.setattr(service.planning, "apply", apply)
    try:
        first = await service.advice(followed.session, "m2", plan=False)
        assert asked == []
        assert await service.advice(followed.session, "m2") is first
        assert asked == ["m2"]
        assert await service.advice(followed.session, "m2", plan=False) is first  # kept
        assert asked == ["m2"]
    finally:
        await service.close()


async def test_advice_does_not_wait_for_the_odds_of_a_board_a_pick_old() -> None:
    followed, sleeper, odds = Followed(), Sleeper(), Odds()
    followed.pick()
    earlier = report_for(followed, "m2", p_following=0.5)
    followed.pick()  # the board moves on; the odds for it are still being worked out
    odds.recent_report = earlier
    gate = asyncio.Event()

    async def slow(*_args: object, **_kwargs: object) -> AvailabilityReport:
        odds.calls += 1
        await gate.wait()
        return report_for(followed, "m2", p_following=0.5)

    odds.availability = slow  # type: ignore[method-assign]
    service = service_with(sleeper, odds)
    try:
        served = await asyncio.wait_for(service.advice(followed.session, "m2"), 2.0)
        assert served.advice.engine_version == followed.engine.version
        assert served.advice.odds_engine_version == earlier.engine_version
        assert served.no_odds_because is None
        await asyncio.sleep(0)
        assert odds.calls == 1  # the odds for the board as it is now were started
        await service.advice(followed.session, "m2")
        assert odds.calls == 1  # ... once, however often advice is asked for
    finally:
        gate.set()
        await service.close()


async def test_advice_on_the_boards_own_odds_starts_nothing_more() -> None:
    followed, sleeper, odds = Followed(), Sleeper(), Odds()
    followed.pick()
    odds.recent_report = report_for(followed, "m2", p_following=0.5)
    service = service_with(sleeper, odds)
    try:
        served = await service.advice(followed.session, "m2")
        assert served.advice.odds_engine_version == followed.engine.version
        await asyncio.sleep(0)
        assert odds.calls == 0
    finally:
        await service.close()


async def test_odds_from_before_something_changed_are_used_while_new_ones_are_started() -> None:
    """The report is for this very board, but worked out before the user said a team
    is on autopick (or before the managers' past drafts were read). Advice is given on
    it at once, the report that replaces it is started, and once that is there the
    advice is worked out again on it."""
    followed, sleeper, odds = Followed(), Sleeper(), Odds()
    followed.pick()
    before = report_for(followed, "m2", p_following=0.5)
    odds.recent_report, odds.report, odds.outdated = before, before, True
    service = service_with(sleeper, odds)
    try:
        served = await service.advice(followed.session, "m2")
        assert served.advice.odds_engine_version == followed.engine.version
        await asyncio.sleep(0)
        assert odds.calls == 1  # the new report was started without being waited for
        after = report_for(followed, "m2", p_following=0.1)
        odds.recent_report, odds.outdated = after, False
        again = await service.advice(followed.session, "m2")
        assert again is not served
        assert again.advice.engine_version == served.advice.engine_version
        assert odds.calls == 1
        assert await service.advice(followed.session, "m2") is again
    finally:
        await service.close()


async def test_advice_is_kept_until_the_draft_the_odds_or_the_projections_change(
    hold: Hold,
) -> None:
    followed, sleeper, odds, clock = Followed(), Sleeper(), Odds(), Clock()
    service = service_with(sleeper, odds, clock=clock)
    try:
        first = await service.advice(followed.session, "m1")
        assert await service.advice(followed.session, "m1") is first
        assert service.calculations == 1
        # Another team is another calculation; the first is still kept.
        other = await service.advice(followed.session, "m2")
        assert other.advice.manager_id == "m2"
        assert await service.advice(followed.session, "m1") is first
        assert service.calculations == 2

        followed.pick()
        second = await service.advice(followed.session, "m1")
        assert second.advice.engine_version == 1
        assert service.calculations == 3

        odds.report = report_for(followed, "m1", p_following=0.4)
        third = await service.advice(followed.session, "m1")
        assert third.no_odds_because is None
        assert await service.advice(followed.session, "m1") is third
        assert service.calculations == 4

        clock.now += QUICK.projections_ttl_seconds + 1
        fourth = await service.advice(followed.session, "m1")
        assert fourth is not third
        assert (service.calculations, len(sleeper.calls)) == (5, 2)
    finally:
        await service.close()


# ---------------------------------------------------------------- the research


def drafted_in_order(rows: list[SleeperStatRow]) -> list[SleeperStatRow]:
    """The rows with a draft position each: player ``n`` goes ``n + 1``-th. The check
    of the research ranks players by it."""
    return [
        row.model_copy(update={"stats": {**row.stats, "adp_ppr": float(number + 1)}})
        for number, row in enumerate(rows)
    ]


class Research:
    """A research folder, and the server's reader of it."""

    def __init__(self, folder: Path, clock: Clock | None = None, **limits: Any) -> None:
        self.store = ResearchStore(folder)
        self.source = FindingsSource(
            folder, FindingsLimits(**limits), clock=clock or Clock(), today=draft_season
        )

    def found(self, number: int, points_pct: float) -> None:
        keep_findings(self.store, made_up_finding(number, points_pct))


def points_of(served: Any, player_id: str) -> float:
    (option,) = [one for one in served.advice.advice.options if one.player_id == player_id]
    return float(option.points)


async def test_research_findings_change_the_numbers_and_the_answer_says_so(
    tmp_path: Path,
) -> None:
    followed, sleeper = Followed(), Sleeper()
    sleeper.rows = drafted_in_order(made_up_rows())
    research = Research(tmp_path)
    research.found(0, -0.02)
    research.found(3, 0.02)
    service = service_with(sleeper, findings=research.source)
    plain = service_with(sleeper)
    try:
        served = await service.advice(followed.session, "m1")
        without = await plain.advice(followed.session, "m1")
        assert points_of(without, "sleeper:0") == pytest.approx(300.0)
        assert points_of(served, "sleeper:0") == pytest.approx(300.0 * 0.98)
        assert points_of(served, "sleeper:3") == pytest.approx(285.0 * 1.02)
        assert points_of(served, "sleeper:1") == points_of(without, "sleeper:1")
        used = served.research
        assert used is not None
        assert (used.used, used.findings, used.players, used.reason) == (True, 2, 2, None)
        assert used.newest == date(2027, 8, 20)  # the finding's own day
        assert research.source.reads == 1
    finally:
        await service.close()
        await plain.close()


async def test_a_research_folder_that_hangs_does_not_hold_the_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    followed, sleeper = Followed(), Sleeper()
    sleeper.rows = drafted_in_order(made_up_rows())
    research = Research(tmp_path, wait_seconds=0.05)
    research.found(0, -0.02)
    gate = threading.Event()

    def hanging(*args: Any) -> Any:
        if not gate.wait(10):
            raise RuntimeError("the test never let the read go")
        return current_findings(*args)

    monkeypatch.setattr(findings_module, "current_findings", hanging)
    service = service_with(sleeper, findings=research.source)
    try:
        # Well inside the time advice may take, with the read still out.
        served = await asyncio.wait_for(service.advice(followed.session, "m1"), 5)
        assert points_of(served, "sleeper:0") == pytest.approx(300.0)  # the projection
        used = served.research
        assert used is not None
        assert (used.used, used.reason) == (False, "the research is still being read")
        gate.set()
        # Once the folder has been read the advice is worked out again, with it.
        for _ in range(500):
            served = await service.advice(followed.session, "m1")
            if served.research is not None and served.research.used:
                break
            await asyncio.sleep(0.005)
        assert points_of(served, "sleeper:0") == pytest.approx(300.0 * 0.98)
        assert research.source.reads == 1
    finally:
        gate.set()  # the loop waits for its worker threads when it closes
        await service.close()


async def test_research_that_fails_its_check_is_left_out_of_the_advice(tmp_path: Path) -> None:
    followed, sleeper = Followed(), Sleeper()
    sleeper.rows = drafted_in_order(made_up_rows())
    research = Research(tmp_path)
    for number in range(30, 40):  # half as much again for each of the last ten of forty
        research.found(number, 0.5)
    service = service_with(sleeper, findings=research.source)
    try:
        served = await service.advice(followed.session, "m1")
        assert points_of(served, "sleeper:30") == pytest.approx(150.0)  # the projection
        used = served.research
        assert used is not None
        assert (used.used, used.findings) == (False, 0)
        assert used.reason is not None
        assert used.reason.startswith(
            "the research did not pass its check (PPR): 10 of 40 players (25%) have a finding "
            "near the edge"
        )
    finally:
        await service.close()


async def test_advice_is_worked_out_again_when_the_research_changes(tmp_path: Path) -> None:
    followed, sleeper, clock = Followed(), Sleeper(), Clock()
    sleeper.rows = drafted_in_order(made_up_rows())
    research = Research(tmp_path, clock)
    research.found(0, -0.02)
    service = service_with(sleeper, clock=clock, findings=research.source)
    try:
        first = await service.advice(followed.session, "m1")
        assert await service.advice(followed.session, "m1") is first
        # The folder is read again, and nothing in it is new: the advice kept stands.
        clock.now += research.source.limits.ttl_seconds + 1
        assert await service.advice(followed.session, "m1") is first
        assert (research.source.reads, service.calculations) == (2, 1)
        # A run has finished since: the next read brings its findings in.
        research.found(3, 0.02)
        clock.now += research.source.limits.ttl_seconds + 1
        second = await service.advice(followed.session, "m1")
        assert second is not first
        assert (research.source.reads, service.calculations) == (3, 2)
        assert points_of(second, "sleeper:3") == pytest.approx(285.0 * 1.02)
        assert second.research is not None
        assert second.research.findings == 2
        assert len(sleeper.calls) == 1  # the projections were not read again for this
    finally:
        await service.close()


async def test_closing_the_service_closes_its_reader_of_the_research(tmp_path: Path) -> None:
    closed: list[bool] = []

    class Watched(FindingsSource):
        async def close(self) -> None:
            closed.append(True)
            await super().close()

    service = service_with(Sleeper(), findings=Watched(tmp_path))
    await service.close()
    assert closed == [True]


async def test_a_new_session_for_the_same_draft_is_not_served_the_old_ones_advice() -> None:
    sleeper = Sleeper()
    service = service_with(sleeper)
    try:
        old = Followed()
        first = await service.advice(old.session, "m1")
        new = Followed()  # the same draft id, counting versions from zero again
        second = await service.advice(new.session, "m1")
        assert second is not first
        assert service.calculations == 2
    finally:
        await service.close()


async def test_requests_at_once_share_one_calculation(hold: Hold) -> None:
    followed, sleeper = Followed(), Sleeper()
    service = service_with(sleeper)
    try:
        hold.hold()
        asking = [
            asyncio.create_task(service.advice(followed.session, "m1", client=f"c{n}"))
            for n in range(5)
        ]
        await hold.wait_started()
        assert service.pending() == 1
        hold.gate.set()
        answers = await asyncio.gather(*asking)
        assert all(answer is answers[0] for answer in answers)
        assert (service.calculations, sleeper.calls) == (1, ["2027"])
        assert service.pending() == 0
    finally:
        await service.close()


async def test_a_request_just_as_the_calculation_ends_takes_its_result() -> None:
    # A new request every turn of the loop, none of them waiting before it asks: one
    # of them lands in the turn after the calculation finished and before its result
    # is kept. It must get that result, not start the same calculation again.
    followed, sleeper = Followed(), Sleeper()
    service = service_with(sleeper)
    try:
        first = asyncio.create_task(service.advice(followed.session, "m1"))
        asking: list[asyncio.Task[ServedAdvice]] = []
        while not first.done() or len(asking) < 5:
            asking.append(asyncio.create_task(service.advice(followed.session, "m1")))
            await asyncio.sleep(0)
        answers = await asyncio.gather(first, *asking)
        assert all(answer is answers[0] for answer in answers)
        assert (service.calculations, service.pending()) == (1, 0)
    finally:
        await service.close()


async def test_a_request_that_is_cancelled_leaves_the_calculation_for_the_others(
    hold: Hold,
) -> None:
    followed, sleeper = Followed(), Sleeper()
    service = service_with(sleeper)
    try:
        hold.hold()
        impatient = asyncio.create_task(service.advice(followed.session, "m1"))
        patient = asyncio.create_task(service.advice(followed.session, "m1"))
        await hold.wait_started()
        impatient.cancel()
        with pytest.raises(asyncio.CancelledError):
            await impatient
        hold.gate.set()
        assert (await patient).advice.manager_id == "m1"
        assert service.calculations == 1
    finally:
        await service.close()


async def test_an_older_calculation_that_finishes_last_does_not_replace_the_newer_one(
    hold: Hold,
) -> None:
    followed, sleeper = Followed(), Sleeper()
    limits = AdviceLimits(workers=2, processes=False, per_client=2, timeout_seconds=5.0)
    service = service_with(sleeper, limits=limits)
    try:
        hold.only_version = 0
        hold.hold()
        before = asyncio.create_task(service.advice(followed.session, "m1", client="a"))
        await hold.wait_started()
        followed.pick()
        # The draft moved on: a new calculation, not the one still running for the
        # old board. It finishes first.
        after = await service.advice(followed.session, "m1", client="a")
        assert after.advice.engine_version == 1
        assert service.calculations == 2
        hold.gate.set()
        assert (await before).advice.engine_version == 0  # what that request asked about
        assert await service.advice(followed.session, "m1", client="a") is after
        assert (service.calculations, service.pending()) == (2, 0)
    finally:
        await service.close()


# ------------------------------------------------------------------------- limits


async def test_only_so_much_may_wait_and_one_client_only_so_much(hold: Hold) -> None:
    sleeper = Sleeper()
    limits = AdviceLimits(workers=1, max_queued=1, per_client=1, timeout_seconds=5.0)
    service = service_with(sleeper, limits=limits)
    drafts = [Followed(f"d{n}") for n in range(4)]
    try:
        hold.hold()
        first = asyncio.create_task(service.advice(drafts[0].session, "m1", client="a"))
        await hold.wait_started()
        # The same client may not start a second one of its own...
        with pytest.raises(AdviceBusyError, match="your earlier requests"):
            await service.advice(drafts[1].session, "m1", client="a")
        # ...but joins one that is running for free.
        joined = asyncio.create_task(service.advice(drafts[0].session, "m1", client="a"))
        second = asyncio.create_task(service.advice(drafts[1].session, "m1", client="b"))
        await asyncio.sleep(0.05)
        assert service.pending() == 2  # one working, one waiting: full
        with pytest.raises(AdviceBusyError, match="busy with other advice"):
            await service.advice(drafts[2].session, "m1", client="c")
        hold.gate.set()
        answers = await asyncio.gather(first, joined, second)
        assert answers[0] is answers[1]
        assert service.pending() == 0
        # Room again, for everyone.
        assert (await service.advice(drafts[2].session, "m1", client="a")).advice.draft_id == "d2"
    finally:
        await service.close()


async def test_a_request_gives_up_after_a_while_and_the_result_is_there_for_the_retry(
    hold: Hold,
) -> None:
    followed, sleeper = Followed(), Sleeper()
    service = service_with(sleeper, limits=AdviceLimits(timeout_seconds=0.05))
    try:
        hold.hold()
        with pytest.raises(AdviceBusyError, match="still being worked out"):
            await service.advice(followed.session, "m1")
        hold.gate.set()
        for _ in range(200):
            if service.pending() == 0:
                break
            await asyncio.sleep(0.005)
        served = await service.advice(followed.session, "m1")
        assert served.advice.manager_id == "m1"
        assert service.calculations == 1
    finally:
        await service.close()


async def test_a_prediction_that_is_not_ready_means_ask_again() -> None:
    followed, sleeper, odds = Followed(), Sleeper(), Odds()
    odds.error = PredictionBusyError("the prediction is still being worked out")
    service = service_with(sleeper, odds)
    try:
        with pytest.raises(PredictionBusyError):
            await service.advice(followed.session, "m1")
        assert service.calculations == 0
    finally:
        await service.close()


async def test_only_so_much_advice_is_kept() -> None:
    sleeper = Sleeper()
    service = service_with(sleeper, limits=AdviceLimits(max_kept=2, timeout_seconds=5.0))
    drafts = [Followed(f"d{n}") for n in range(3)]
    try:
        for followed in drafts:
            await service.advice(followed.session, "m1")
        assert service.calculations == 3
        await service.advice(drafts[2].session, "m1")
        await service.advice(drafts[1].session, "m1")
        assert service.calculations == 3
        await service.advice(drafts[0].session, "m1")  # the oldest was dropped
        assert service.calculations == 4
    finally:
        await service.close()


@pytest.mark.parametrize(
    "bad",
    [
        {"workers": 0},
        {"per_client": 0},
        {"max_kept": 0},
        {"max_seasons": 0},
        {"max_boards": 0},
        {"max_queued": -1},
        {"timeout_seconds": 0},
        {"projections_ttl_seconds": 0},
        {"projections_retry_seconds": float("nan")},
    ],
)
def test_limits_cannot_be_configured_away(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must"):
        AdviceLimits(**bad)
    assert AdviceLimits(workers=2, max_queued=3).capacity == 5


# ------------------------------------------------------------------ no advice


async def test_a_server_without_a_projection_source_says_so() -> None:
    odds = Odds()
    service = AdviceService(None, odds.service)
    try:
        with pytest.raises(AdviceNotSetUpError, match="not set up"):
            await service.advice(Followed().session, "m1")
        assert odds.calls == 0
    finally:
        await service.close()


async def test_drafts_there_is_no_advice_for_cost_the_platform_nothing() -> None:
    sleeper, odds = Sleeper(), Odds()
    service = service_with(sleeper, odds)
    try:
        espn = Followed(platform=Platform.ESPN)
        # An ESPN league whose scoring could not be translated has no advice.
        with pytest.raises(AdviceUnavailableError, match="scoring could not be read"):
            await service.advice(espn.session, "m1")
        with pytest.raises(KeyError, match="no manager"):
            await service.advice(Followed().session, "m9")
        assert (sleeper.calls, odds.calls, service.calculations) == ([], 0, 0)
    finally:
        await service.close()


async def test_an_auction_is_priced_by_draft_position_and_asks_for_no_odds() -> None:
    sleeper, odds = Sleeper(), Odds()
    # The made-up room drafts the best first, on every format's list.
    sleeper.rows = [
        row.model_copy(
            update={"stats": row.stats | dict.fromkeys(("adp_std", "adp_ppr"), float(n + 1))}
        )
        for n, row in enumerate(made_up_rows())
    ]
    service = service_with(sleeper, odds)
    try:
        followed = Followed(draft_type=DraftType.AUCTION)
        followed.pick()  # player 0 to m1, price unknown
        served = await service.advice(followed.session, "m2")
        advice = served.advice
        assert advice.auction is not None
        assert (advice.on_the_clock, advice.pick_no, advice.advice.options) == (False, None, ())
        assert served.no_odds_because == NO_AUCTION_ODDS
        assert odds.calls == 0  # an auction is never sent to the predictions
        assert advice.auction.prices_missing == 1
        options = advice.auction.options
        assert "sleeper:0" not in {option.player_id for option in options}
        # Priced by the list: the best left goes for the most.
        assert max(options, key=lambda o: o.price).player_id == "sleeper:1"
        top = served.top(3)
        assert top.advice.auction is not None
        assert [o.player_id for o in top.advice.auction.options] == [
            o.player_id for o in options[:3]
        ]
        assert served.top(len(options)) is served
    finally:
        await service.close()


@pytest.mark.parametrize(
    ("ppr", "lineup", "field"),
    [
        (1.0, [RosterSlot.QB, RosterSlot.BENCH], "adp_ppr"),
        (0.5, [RosterSlot.QB, RosterSlot.BENCH], "adp_half_ppr"),
        (0.0, [RosterSlot.QB, RosterSlot.BENCH], "adp_std"),
        (1.0, [RosterSlot.QB, RosterSlot.SUPER_FLEX], "adp_2qb"),
        (0.0, [RosterSlot.QB, RosterSlot.QB], "adp_2qb"),  # two quarterbacks
    ],
)
def test_an_auction_is_priced_by_the_list_the_room_shows_for_its_format(
    ppr: float, lineup: list[RosterSlot], field: str
) -> None:
    context = make_context(
        draft_type=DraftType.AUCTION,
        lineup=lineup,
        scoring=ScoringSettings(points_per_reception=ppr),
    )
    rows = STAT_ROWS.validate_python(
        [
            {"player_id": "1", "stats": {field: 3.5, "pts_std": 200.0}},
            {"player_id": "2", "stats": {field: 999.0}},  # nobody drafts him
            {"player_id": "3", "stats": {"adp_dynasty": 7.0}},  # on another list only
        ]
    )
    assert auction_list(context, rows) == {"sleeper:1": 3.5}
    assert auction_list(make_context(lineup=lineup), rows) is None  # not an auction


def test_an_espn_auction_is_priced_by_espns_own_ranking_when_it_places_enough() -> None:
    espn = make_context(draft_type=DraftType.AUCTION, platform=Platform.ESPN)
    sleeper = make_context(draft_type=DraftType.AUCTION)
    rows = STAT_ROWS.validate_python([{"player_id": "1", "stats": {"adp_std": 3.5}}])
    pool = espn.settings.teams * espn.roster.size
    ranking = {str(n): float(n) for n in range(1, pool + 1)}
    assert auction_list(espn, rows, ranking) == {
        f"sleeper:{n}": place for n, place in ranking.items()
    }
    # one player short of the league's rosters, or none: the Sleeper list, as before
    short = dict(list(ranking.items())[:-1])
    assert auction_list(espn, rows, short) == {"sleeper:1": 3.5}
    assert auction_list(espn, rows, None) == {"sleeper:1": 3.5}
    # Sleeper's own auctions never take it
    assert auction_list(sleeper, rows, ranking) == {"sleeper:1": 3.5}


def test_the_service_asks_for_espns_ranking_only_for_an_espn_auction() -> None:
    asked: list[str] = []

    def ranking(context: DraftContext) -> dict[str, float]:
        asked.append(context.draft_id)
        return {"1": 1.0}

    service = service_with(Sleeper())
    service.espn_places = ranking
    espn_auction = make_context(draft_type=DraftType.AUCTION, platform=Platform.ESPN)
    assert service._espn_places(espn_auction) == {"1": 1.0}
    assert service._espn_places(make_context(draft_type=DraftType.AUCTION)) is None
    assert service._espn_places(make_context(platform=Platform.ESPN)) is None  # a snake
    assert asked == [espn_auction.draft_id]


@pytest.mark.parametrize("platform", [Platform.ESPN, Platform.SLEEPER])
async def test_an_espn_auction_is_priced_by_the_ranking_and_a_sleeper_one_is_not(
    platform: Platform,
) -> None:
    sleeper = Sleeper()
    # The made-up room drafts the best first on Sleeper's lists...
    sleeper.rows = [
        row.model_copy(
            update={"stats": row.stats | dict.fromkeys(("adp_std", "adp_ppr"), float(n + 1))}
        )
        for n, row in enumerate(made_up_rows())
    ]
    service = service_with(sleeper)
    # ...and ESPN's ranking puts the worst of them first.
    service.espn_places = lambda _context: {str(n): float(PLAYERS - n) for n in range(PLAYERS)}
    try:
        followed = Followed(
            draft_type=DraftType.AUCTION,
            platform=platform,
            scoring=ScoringSettings(raw={"rec": 1.0}),
        )
        followed.pick()
        served = await service.advice(followed.session, "m2")
        assert served.advice.auction is not None
        priciest = max(served.advice.auction.options, key=lambda o: o.price).player_id
        assert priciest == ("sleeper:39" if platform is Platform.ESPN else "sleeper:1")
    finally:
        await service.close()


async def test_an_auction_with_no_draft_positions_has_no_advice() -> None:
    service = service_with(Sleeper())  # the made-up rows carry no ADP
    try:
        followed = Followed(draft_type=DraftType.AUCTION)
        with pytest.raises(AdviceUnavailableError, match="no ADP list"):
            await service.advice(followed.session, "m1")
    finally:
        await service.close()


@pytest.mark.parametrize(
    ("today", "seasons"),
    [
        (date(2026, 12, 11), ("2026", "2027")),  # the season is being played
        (date(2027, 1, 20), ("2026", "2027")),  # its playoffs
        (date(2027, 2, 28), ("2026", "2027")),
        (date(2027, 3, 1), ("2027", "2028")),
        (date(2027, 8, 20), ("2027", "2028")),  # draft season
    ],
)
def test_the_seasons_there_are_projections_for_follow_the_date(
    today: date, seasons: tuple[str, str]
) -> None:
    assert seasons_with_projections(today) == seasons


async def test_a_draft_of_another_season_is_refused_before_anything_is_read() -> None:
    # Anyone can ask about any draft, and a draft says which season it is of. Asking
    # about old drafts in turn must not make the server read (and drop) projections.
    sleeper, odds = Sleeper(), Odds()
    service = service_with(sleeper, odds)
    try:
        for n in range(30):
            old = Followed(season=("2018", "2019", "2020", "2026", "0000", "9999")[n % 6])
            with pytest.raises(AdviceUnavailableError) as refused:
                await service.advice(old.session, "m1")
            assert str(refused.value) == (
                "there is advice for drafts of the 2027 and 2028 seasons only"
            )
        assert (sleeper.calls, odds.calls, service.calculations) == ([], 0, 0)
        # The two seasons it does advise on are read once each, however often asked.
        for n in range(30):
            now = Followed(season=("2027", "2028")[n % 2])
            assert (await service.advice(now.session, "m1")).projections.players == PLAYERS
        assert sorted(sleeper.calls) == ["2027", "2028"]
    finally:
        await service.close()


async def test_which_seasons_are_advised_on_moves_with_the_date() -> None:
    sleeper = Sleeper()
    today = [date(2027, 2, 27)]
    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())
    service = AdviceService(store, Odds().service, QUICK, today=lambda: today[0])
    try:
        ahead = Followed(season="2028")
        with pytest.raises(AdviceUnavailableError, match="the 2026 and 2027 seasons only"):
            await service.advice(ahead.session, "m1")
        today[0] = date(2027, 3, 2)
        assert (await service.advice(ahead.session, "m1")).projections.players == PLAYERS
    finally:
        await service.close()


def test_the_date_is_the_clocks_unless_one_is_given() -> None:
    before = datetime.now(UTC).date()
    assert before <= advice_module._today() <= datetime.now(UTC).date()


async def test_a_season_nobody_is_projected_for_yet_is_said_plainly(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sleeper = Sleeper()
    sleeper.rows = STAT_ROWS.validate_python(
        [{"player_id": "1", "stats": {"adp_ppr": 999.0}, "season": "2027"}]
    )
    service = service_with(sleeper)
    try:
        with (
            caplog.at_level(logging.ERROR),
            pytest.raises(AdviceUnavailableError, match="no projections for the 2027 season yet"),
        ):
            await service.advice(Followed().session, "m1")
        assert caplog.records == []  # not a fault of the server's
    finally:
        await service.close()


def unprojected(season: str) -> list[SleeperStatRow]:
    """What the platform sends for a season nobody has projected: every player, with
    draft positions and games, and no points."""
    return STAT_ROWS.validate_python(
        [
            {"player_id": str(n), "stats": {"adp_ppr": 1.0 + n, "gp": 18.0}, "season": season}
            for n in range(PLAYERS)
        ]
    )


class TwoSeasons(Sleeper):
    """Projected for the season being played (2027), not yet for the next (2028)."""

    def __init__(self) -> None:
        super().__init__()
        self.next_rows: list[SleeperStatRow] = unprojected("2028")
        self.next_error: Exception | None = None

    async def fetch(self, season: str) -> list[SleeperStatRow]:
        rows = await super().fetch(season)
        if season != "2028":
            return rows
        if self.next_error is not None:
            raise self.next_error
        return self.next_rows


async def test_a_draft_for_next_season_is_advised_on_this_seasons_projections() -> None:
    """A mock draft in December is for next season, which the platform has not
    projected. The season being played stands in, and the answer says so."""
    sleeper = TwoSeasons()
    service = service_with(sleeper)
    try:
        ahead = Followed(season="2028")
        served = await service.advice(ahead.session, "m1")
        assert (served.projections.season, served.projections.stands_in_for) == ("2027", "2028")
        assert served.projections.players == PLAYERS
        assert served.advice.advice.options  # real advice, on the stand-in numbers
        # A draft of the season being played is on its own projections, as before.
        own = (await service.advice(Followed("d2").session, "m1")).projections
        assert (own.season, own.stands_in_for) == ("2027", None)
        # Each season is read once, however often the two are asked about.
        for _ in range(5):
            await service.advice(ahead.session, "m1")
        assert sorted(sleeper.calls) == ["2027", "2028"]
        assert service.calculations == 2
    finally:
        await service.close()


async def test_next_seasons_own_projections_are_used_once_they_are_out() -> None:
    sleeper = TwoSeasons()
    sleeper.next_rows = made_up_rows(season="2028")
    service = service_with(sleeper)
    try:
        used = (await service.advice(Followed(season="2028").session, "m1")).projections
        assert (used.season, used.stands_in_for) == ("2028", None)
        assert sorted(sleeper.calls) == ["2027", "2028"]  # compared with the stand-in
    finally:
        await service.close()


def partly_projected(season: str, projected: int) -> list[SleeperStatRow]:
    """Projections that came out for the first ``projected`` players only."""
    return made_up_rows(season=season)[:projected] + unprojected(season)[projected:]


@pytest.mark.parametrize(
    ("projected", "used"),
    [
        (12, ("2027", "2028")),  # a first batch: the whole stand-in board is better
        (PLAYERS // 2 - 1, ("2027", "2028")),
        (PLAYERS // 2, ("2028", None)),  # about as full as the season being played
    ],
)
async def test_a_partly_projected_next_season_does_not_displace_the_stand_in(
    projected: int, used: tuple[str, str | None]
) -> None:
    sleeper = TwoSeasons()
    sleeper.next_rows = partly_projected("2028", projected)
    service = service_with(sleeper)
    try:
        served = await service.advice(Followed(season="2028").session, "m1")
        assert (served.projections.season, served.projections.stands_in_for) == used
        if used[1] is not None:
            assert served.projections.players == PLAYERS
    finally:
        await service.close()


async def test_next_seasons_projections_are_used_when_there_is_no_stand_in() -> None:
    """Once the season being played is gone or unprojected, next season's own
    projections are all there are, however few."""
    sleeper = TwoSeasons()
    sleeper.rows = unprojected("2027")
    sleeper.next_rows = partly_projected("2028", 12)
    service = service_with(sleeper)
    try:
        used = (await service.advice(Followed(season="2028").session, "m1")).projections
        assert (used.season, used.stands_in_for) == ("2028", None)
    finally:
        await service.close()


async def test_a_failed_read_of_next_season_falls_back_as_well() -> None:
    sleeper = TwoSeasons()
    sleeper.next_error = PlatformUnavailableError("404")
    service = service_with(sleeper)
    try:
        used = (await service.advice(Followed(season="2028").session, "m1")).projections
        assert (used.season, used.stands_in_for) == ("2027", "2028")
    finally:
        await service.close()


async def test_with_nothing_to_stand_in_a_draft_for_next_season_is_refused() -> None:
    sleeper = TwoSeasons()
    sleeper.rows = unprojected("2027")
    service = service_with(sleeper)
    try:
        with pytest.raises(
            AdviceUnavailableError,
            match="no projections for the 2028 season yet, nor for 2027 to stand in",
        ):
            await service.advice(Followed(season="2028").session, "m1")
        assert service.calculations == 0
    finally:
        await service.close()
    failing = TwoSeasons()
    failing.error = PlatformUnavailableError("503")
    service = service_with(failing)
    try:
        with pytest.raises(
            ProjectionsUnavailableError,
            match="no projections for the 2028 season yet, and projections for 2027 could not",
        ):
            await service.advice(Followed(season="2028").session, "m1")
    finally:
        await service.close()


async def test_research_for_a_stand_in_season_is_that_seasons(tmp_path: Path) -> None:
    """Findings adjust the projections they were made on, so a draft advised on the
    season being played is given that season's findings, not its own (there are none)."""
    asked: list[str] = []

    class Seen:
        async def researched(self, season: str, rows: Any, stamp: int) -> None:
            asked.append(season)

        async def close(self) -> None:
            return None

    service = service_with(TwoSeasons(), findings=cast(FindingsSource, Seen()))
    try:
        await service.advice(Followed(season="2028").session, "m1")
        assert asked == ["2027"]
    finally:
        await service.close()


async def test_a_calculation_that_fails_is_logged_without_its_message(
    hold: Hold, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("secret detail 1180000000000000101")

    monkeypatch.setattr(advice_module, "advise_draft", broken)
    service = service_with(Sleeper())
    try:
        with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError):
            await service.advice(Followed().session, "m1")
        assert [record.getMessage() for record in caplog.records] == [
            "advice for draft d1 failed (RuntimeError)"
        ]
        assert service.pending() == 0
    finally:
        await service.close()


async def test_closing_turns_requests_away_and_lets_go_of_those_waiting(hold: Hold) -> None:
    followed, sleeper = Followed(), Sleeper()
    service = service_with(sleeper)
    hold.hold()
    waiting = asyncio.create_task(service.advice(followed.session, "m1"))
    await hold.wait_started()
    await service.close()
    with pytest.raises(AdviceBusyError, match="shutting down"):
        await waiting
    with pytest.raises(AdviceBusyError, match="shutting down"):
        await service.advice(followed.session, "m1")
    hold.gate.set()


async def test_closing_while_the_odds_are_awaited_turns_the_request_away() -> None:
    followed, sleeper = Followed(), Sleeper()
    gate = asyncio.Event()

    class SlowOdds(Odds):
        async def availability(
            self, session: DraftSession, manager_id: str, *, client: str | None = None
        ) -> AvailabilityReport:
            await asyncio.wait_for(gate.wait(), 10)
            return await super().availability(session, manager_id, client=client)

    service = service_with(sleeper, SlowOdds())
    waiting = asyncio.create_task(service.advice(followed.session, "m1"))
    await asyncio.sleep(0.02)
    await service.close()
    gate.set()
    with pytest.raises(AdviceBusyError, match="shutting down"):
        await waiting
    assert service.calculations == 0


async def test_closing_while_the_projections_are_being_read_ends_the_read() -> None:
    followed, sleeper = Followed(), Sleeper()
    service = service_with(sleeper)
    sleeper.gate.clear()
    waiting = asyncio.create_task(service.advice(followed.session, "m1"))
    for _ in range(200):
        if sleeper.calls:
            break
        await asyncio.sleep(0.005)
    await service.close()
    with pytest.raises(asyncio.CancelledError):
        await waiting


# ------------------------------------------------------------------ projections


async def test_projections_are_read_once_and_again_only_when_they_are_old() -> None:
    sleeper, clock = Sleeper(), Clock()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=clock)
    first = await store.payload("2027")
    assert (first.season, len(first.rows), store.reads) == ("2027", PLAYERS, 1)
    clock.now += QUICK.projections_ttl_seconds - 1
    assert await store.payload("2027") is first
    clock.now += 2
    second = await store.payload("2027")
    assert second.stamp > first.stamp
    assert (store.reads, sleeper.calls) == (2, ["2027", "2027"])


async def test_everyone_asking_at_once_waits_for_one_read() -> None:
    sleeper = Sleeper()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())
    sleeper.gate.clear()
    asking = [asyncio.create_task(store.payload("2027")) for _ in range(6)]
    await asyncio.sleep(0.02)
    # One of them giving up does not end the read for the others.
    asking[0].cancel()
    await asyncio.sleep(0.02)
    sleeper.gate.set()
    answers = await asyncio.gather(*asking[1:])
    assert all(answer is answers[0] for answer in answers)
    assert store.reads == 1
    with pytest.raises(asyncio.CancelledError):
        await asking[0]


async def test_a_failed_read_is_not_tried_again_at_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sleeper, clock = Sleeper(), Clock()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=clock)
    sleeper.error = PlatformUnavailableError("Sleeper GET /projections/nfl/2027?x failed")
    with caplog.at_level(logging.WARNING), pytest.raises(ProjectionsUnavailableError) as failed:
        await store.payload("2027")
    # The kind of problem, not the platform's own words.
    assert str(failed.value) == (
        "projections for 2027 could not be read (PlatformUnavailableError)"
    )
    assert [record.getMessage() for record in caplog.records] == [str(failed.value)]
    for _ in range(5):
        with pytest.raises(ProjectionsUnavailableError):
            await store.payload("2027")
    assert store.reads == 1
    # After a while it is tried again, and works.
    clock.now += QUICK.projections_retry_seconds + 1
    sleeper.error = None
    assert len((await store.payload("2027")).rows) == PLAYERS
    assert store.reads == 2


async def test_any_failure_of_a_read_is_not_tried_again_at_once() -> None:
    # A fault that is neither the platform's nor the payload's (a bug, say) must not
    # become a read per request either.
    sleeper, clock = Sleeper(), Clock()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=clock)
    sleeper.error = RuntimeError("secret detail of a bug")
    for _ in range(5):
        with pytest.raises(ProjectionsUnavailableError) as failed:
            await store.payload("2027")
        assert str(failed.value) == "projections for 2027 could not be read (RuntimeError)"
    assert store.reads == 1
    clock.now += QUICK.projections_retry_seconds + 1
    sleeper.error = None
    assert len((await store.payload("2027")).rows) == PLAYERS
    assert store.reads == 2


async def test_failures_are_forgotten_once_they_no_longer_hold_a_read_back() -> None:
    sleeper, clock = Sleeper(), Clock()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=clock)
    sleeper.error = PlatformUnavailableError("down")
    for year in range(2000, 2010):
        with pytest.raises(ProjectionsUnavailableError):
            await store.payload(str(year))
        clock.now += QUICK.projections_retry_seconds / 4
    assert len(store._failed) <= 4  # not one for every season ever asked about


async def test_asking_for_seasons_in_turn_does_not_become_a_read_per_request() -> None:
    sleeper, clock = Sleeper(), Clock()
    limits = AdviceLimits(max_seasons=2)
    store = ProjectionStore(sleeper.fetch, limits, clock=clock)
    refused: list[str] = []
    for n in range(30):
        try:
            await store.payload(("2018", "2019", "2020")[n % 3])
        except ProjectionsUnavailableError as exc:
            refused.append(str(exc))
    # Two fill the store, one more pushes a season out, and then no more for a while.
    assert (store.reads, len(refused)) == (3, 9)
    assert set(refused) == {"projections for 2018 are not held yet; ask again in a minute"}
    clock.now += limits.projections_retry_seconds + 1
    for n in range(30):
        with contextlib.suppress(ProjectionsUnavailableError):
            await store.payload(("2018", "2019", "2020")[n % 3])
    assert store.reads == 4
    # A season that is held is served all along, and refreshed when it is old.
    held = next(reversed(store._payloads))
    assert (await store.payload(held)).season == held
    clock.now += limits.projections_ttl_seconds + 1
    assert (await store.payload(held)).season == held
    assert store.reads == 5


async def test_when_a_refresh_fails_the_projections_already_held_are_used() -> None:
    sleeper, clock = Sleeper(), Clock()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=clock)
    held = await store.payload("2027")
    clock.now += QUICK.projections_ttl_seconds + 1
    sleeper.error = PlatformUnavailableError("down")
    assert await store.payload("2027") is held
    assert await store.payload("2027") is held  # and no new call for a while
    assert store.reads == 2
    clock.now += QUICK.projections_retry_seconds + 1
    sleeper.error = None
    assert (await store.payload("2027")).stamp > held.stamp
    assert store.reads == 3


@pytest.mark.parametrize(
    "rows",
    [made_up_rows(3, week=4), made_up_rows(1) * (MAX_ROWS + 1)],
    ids=["weekly", "far too long"],
)
async def test_a_payload_that_is_not_a_seasons_is_a_failed_read(
    rows: list[SleeperStatRow],
) -> None:
    sleeper = Sleeper()
    sleeper.rows = rows
    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())
    with pytest.raises(ProjectionsUnavailableError, match="ValueError"):
        await store.payload("2027")


async def test_a_season_that_is_no_season_is_a_failed_read() -> None:
    async def fetch(season: str) -> list[SleeperStatRow]:
        raise ValueError(f"not a season: {season!r}")

    store = ProjectionStore(fetch, QUICK, clock=Clock())
    with pytest.raises(ProjectionsUnavailableError, match="could not be read"):
        await store.payload("next year")


async def test_only_a_few_seasons_and_boards_are_held() -> None:
    sleeper, clock = Sleeper(), Clock()
    limits = AdviceLimits(max_seasons=2, max_boards=2)
    store = ProjectionStore(sleeper.fetch, limits, clock=clock)
    for season in ("2025", "2026", "2027"):
        await store.payload(season)
    await store.payload("2027")
    await store.payload("2026")
    assert store.reads == 3
    clock.now += limits.projections_retry_seconds + 1
    await store.payload("2025")  # dropped when the third arrived
    assert store.reads == 4

    payload = await store.payload("2026")
    scorings = [ScoringSettings(points_per_reception=ppr) for ppr in (0.0, 0.5, 1.0)]
    boards = [store.board(payload, scoring) for scoring in scorings]
    assert store.board(payload, scorings[2]) is boards[2]
    assert store.board(payload, scorings[1]) is boards[1]
    assert store.board(payload, scorings[0]) is not boards[0]  # the first was dropped
    assert boards[2].baselines[0].points == pytest.approx(boards[0].baselines[0].points + 40.0)


async def test_the_monitor_is_told_only_how_long_people_waited() -> None:
    """The channels say how long someone waited for advice on a new board; a
    calculation on its own is not a wait (it may have been one of several)."""
    followed, sleeper = Followed(), Sleeper()
    store = ProjectionStore(sleeper.fetch, QUICK, clock=Clock())
    timed: list[float] = []
    service = AdviceService(store, Odds().service, QUICK, today=draft_season, timed=timed.append)
    try:
        await service.advice(followed.session, "m1")
        await asyncio.sleep(0)
        assert timed == []
        service.waited(2.5)
        assert timed == [2.5]
    finally:
        await service.close()


async def test_every_projected_player_the_advice_can_name_is_listed_best_first() -> None:
    sleeper = Sleeper()
    sleeper.rows = made_up_rows(12)
    service = service_with(sleeper)
    try:
        listed = await service.projected_players("2027")
        assert [p.platform_id for p in listed] == [str(n) for n in range(12)]
        assert listed[0].player_key == "sleeper:0"
        assert listed[0].name == "Player 0"
        assert listed[0].nfl_team == TEAMS[0]
    finally:
        await service.close()


async def test_no_projections_means_no_projected_players() -> None:
    sleeper = Sleeper()
    sleeper.error = RuntimeError("down")
    service = service_with(sleeper)
    try:
        assert await service.projected_players("2027") == []
    finally:
        await service.close()


async def test_projected_players_take_the_lineup_position_the_advice_does() -> None:
    sleeper = Sleeper()
    rows = made_up_rows(4)
    raw = [row.model_dump(mode="json") for row in rows]
    raw[0]["player"]["position"] = "CB"  # listed as a cornerback, plays receiver
    raw[0]["player"]["fantasy_positions"] = ["WR"]
    raw[1]["player"]["position"] = "LB"  # no lineup position at all
    raw[1]["player"]["fantasy_positions"] = []
    raw[2]["player"]["position"] = "FB"
    raw[2]["player"]["fantasy_positions"] = ["RB"]
    # Best projected first, whatever order the rows came in.
    raw[3]["stats"]["pts_std"] = 999.0
    sleeper.rows = STAT_ROWS.validate_python(list(reversed(raw)))
    service = service_with(sleeper)
    try:
        listed = await service.projected_players("2027")
    finally:
        await service.close()
    assert [(p.platform_id, p.position) for p in listed] == [
        ("3", position_of(3)),
        ("0", Position.WR),
        ("2", Position.RB),
    ]
