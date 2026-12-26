"""Expert ranks mixed into draft advice: reading the files, the mix, the daily read with
its fallbacks, and what the advice service serves with it on and off.

Everything here is made up, in the shapes of DynastyProcess' two files."""

from __future__ import annotations

import asyncio
import csv
import io
from datetime import date
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI

from ontheclock import main
from ontheclock.adapters.consensus import (
    MIN_RANKED,
    consensus_ranks,
    newest_complete,
    sleeper_ids,
    snapshots,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow, season_baselines
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.main import _expert_mix
from ontheclock.prediction.live import PredictionUnavailableError
from ontheclock.sessions import DraftSession
from ontheclock.sessions import consensus as consensus_session
from ontheclock.sessions.advice import AdviceService, ProjectionStore
from ontheclock.sessions.consensus import (
    MAX_AGE_DAYS,
    NONE_MATCHED,
    NOT_PROJECTED,
    NOT_READ,
    OTHER_SEASON,
    TOO_OLD,
    ConsensusSource,
    ExpertMix,
)
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.predictions import PredictionService
from ontheclock.valuation.blend import blend_rows
from tests.factories import make_context
from tests.unit.test_sessions_advice import Odds

SCRAPED = date(2027, 8, 20)
TODAY = date(2027, 8, 25)

# --- made-up files ----------------------------------------------------------------

HEADER = "fp_page,page_type,ecr_type,player,id,pos,team,ecr,sd,scrape_date\n"
PAGE = "/nfl/rankings/ppr-cheatsheets.php"


def line(
    fp: str, pos: str, ecr: float | str, day: str, *, page: str = PAGE, kind: str = "ro"
) -> str:
    return f"{page},redraft,{kind},Name {fp},{fp},{pos},KC,{ecr},1.0,{day}\n"


def filler(day: str, *, skip: str = "") -> str:
    """A whole ranking's worth of players, ranked behind the ones a test names."""
    return "".join(
        line(f"{position.value}{n}", position.value, 500 + n, day)
        for position, least in MIN_RANKED.items()
        if position.value != skip
        for n in range(least)
    )


def id_map(*extra: str) -> bytes:
    names = [f"{p.value}{n}" for p, least in MIN_RANKED.items() for n in range(least)]
    return (
        "fantasypros_id,sleeper_id,name\n"
        + "".join(f"{name},{name},x\n" for name in [*names, *extra])
    ).encode()


def files(entries: str, day: date = SCRAPED, *named: str) -> tuple[bytes, bytes]:
    return (HEADER + entries + filler(day.isoformat())).encode(), id_map(*named)


def rankings(order: list[str], day: date = SCRAPED) -> tuple[bytes, bytes]:
    """Receivers ranked in ``order``."""
    entries = "".join(
        line(name, "WR", place, day.isoformat()) for place, name in enumerate(order, 1)
    )
    return files(entries, day, *order)


def row(pid: str, pos: str, points: float, injury: str | None = None) -> dict[str, Any]:
    return {
        "player_id": pid,
        "company": "madeup",
        "season": "2027",
        "week": None,
        "player": {
            "position": pos,
            "first_name": "P",
            "last_name": pid,
            "team": "KC",
            "injury_status": injury,
        },
        "stats": {
            "pts_ppr": points,
            "pts_std": points,
            "rec": 50.0,
            "adp_ppr": 10.0,
            "gp": 17.0,
        },
    }


def receivers(*, c_injury: str | None = None, a_injury: str | None = None) -> list[SleeperStatRow]:
    """``a`` 300, ``b`` 200, ``d`` 150 (nobody ranks him), ``c`` 100, and ten more who
    are only there to make the payload a projected season."""
    return STAT_ROWS.validate_python(
        [
            row("a", "WR", 300.0, a_injury),
            row("b", "WR", 200.0),
            row("c", "WR", 100.0, c_injury),
            row("d", "WR", 150.0),
            *(row(f"k{n}", "K", 100.0 - n) for n in range(10)),
        ]
    )


ORDER = ["c", "b", "a"]
"""The experts turn Sleeper's order round."""

# By hand, 75/25: the experts' first gets the curve's 1st (300), then 200, then 150.
MIXED = {"a": 0.75 * 300 + 0.25 * 150, "b": 200.0, "c": 0.75 * 100 + 0.25 * 300, "d": 150.0}
RAW = {"a": 300.0, "b": 200.0, "c": 100.0, "d": 150.0}


def points(rows: Any) -> dict[str, float]:
    return {r.player_id: r.stats["pts_ppr"] for r in rows if r.player_id in RAW}


ORDER_RANKS = {name: float(place) for place, name in enumerate(ORDER, 1)}

# --- the reader ---------------------------------------------------------------------


def test_the_newest_whole_ranking_is_read_by_sleeper_id() -> None:
    ecr, ids = rankings(ORDER)
    older = filler("2027-08-13")
    got = consensus_ranks(ecr + older.encode(), ids)
    assert got.scraped == SCRAPED
    assert got.ranks["c"].ecr == 1.0
    assert got.ranks["c"].position is Position.WR
    assert got.unmapped == ()


def test_other_rankings_bad_rows_and_unknown_ids_are_left_out() -> None:
    day = SCRAPED.isoformat()
    entries = (
        line("x1", "WR", 1, day, kind="do")
        + line("x2", "WR", 1, day, page="/nfl/rankings/ros-ppr-overall.php")
        + line("x3", "K", 1, day)
        + line("x4", "WR", "nan", day)
        + line("x5", "WR", 1, "soon")
        + line("nobody", "WR", 1, day)
        + "garbage,row\n"
    )
    got = consensus_ranks(*files(entries, SCRAPED, "x1", "x2", "x3", "x4", "x5"))
    assert not {"x1", "x2", "x3", "x4", "x5"} & set(got.ranks)
    assert got.unmapped == ("Name nobody",)


def test_a_ranking_missing_a_position_is_not_whole() -> None:
    old = HEADER + filler("2027-08-13") + filler("2027-08-20", skip="QB")
    got = consensus_ranks(old.encode(), id_map())
    assert got.scraped == date(2027, 8, 13)
    with pytest.raises(ValueError, match="no whole draft ranking"):
        consensus_ranks((HEADER + filler("2027-08-20", skip="TE")).encode(), id_map())


def test_a_ranking_can_be_picked_by_date_from_the_history() -> None:
    days = ("2027-08-06", "2027-08-13", "2027-08-20")
    rows = [
        {
            "ecr_type": "ro",
            "fp_page": PAGE,
            "scrape_date": date.fromisoformat(day),
            "id": f"{position.value}{n}",
            "pos": position.value,
            "ecr": float(n + 1),
        }
        for day in days
        for position, least in MIN_RANKED.items()
        for n in range(least)
    ]
    found = snapshots(rows, sleeper_ids(id_map()))
    assert newest_complete(found, not_after=date(2027, 8, 19)).scraped == date(2027, 8, 13)
    assert newest_complete(found, not_after=date(2027, 8, 20)).scraped == date(2027, 8, 20)
    with pytest.raises(ValueError, match="no whole"):
        newest_complete(found, not_before=date(2027, 8, 21))


@pytest.mark.parametrize(
    ("ecr", "ids"),
    [(b"junk", b"junk"), (b"", b""), (HEADER.encode(), id_map()), (b"\0" * 100, id_map())],
)
def test_files_that_are_not_rankings_are_refused(ecr: bytes, ids: bytes) -> None:
    with pytest.raises(ValueError, match=r".+"):
        consensus_ranks(ecr, ids)


# --- the mix ----------------------------------------------------------------------------


def test_the_mix_by_hand() -> None:
    got = blend_rows(receivers(), ORDER_RANKS, 0.25)
    assert points(got.rows) == pytest.approx(MIXED)
    c = next(r for r in got.rows if r.player_id == "c")
    assert c.stats["rec"] == pytest.approx(75.0)  # the same factor, 1.5, on every count
    assert c.stats["adp_ppr"] == 10.0
    assert c.stats["gp"] == 17.0
    assert season_baselines(got.rows, ScoringSettings()).baselines


@pytest.mark.parametrize("status", ["IR", "Out"])
def test_a_player_who_is_out_is_not_raised_but_can_be_lowered(status: str) -> None:
    got = points(blend_rows(receivers(c_injury=status), ORDER_RANKS).rows)
    assert got["c"] == 100.0
    assert got["a"] == pytest.approx(MIXED["a"])
    lowered = points(blend_rows(receivers(a_injury=status), ORDER_RANKS).rows)
    assert lowered["a"] == pytest.approx(MIXED["a"])


def test_a_questionable_player_is_mixed_as_usual() -> None:
    got = blend_rows(receivers(c_injury="Questionable"), ORDER_RANKS)
    assert points(got.rows) == pytest.approx(MIXED)


def test_kickers_and_no_ranks_change_nothing() -> None:
    base = receivers()
    assert blend_rows(base, {"k0": 2.0, "k1": 1.0}).rows == tuple(base)
    assert blend_rows(base, {}).rows == tuple(base)
    assert blend_rows(base, ORDER_RANKS, 0.0).rows == tuple(base)
    with pytest.raises(ValueError, match="between 0 and 1"):
        blend_rows(base, ORDER_RANKS, 1.5)


# --- the daily read ------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def source(answers: list[Any], clock: Clock | None = None, **kw: Any) -> ConsensusSource:
    async def fetch() -> tuple[bytes, bytes]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, asyncio.Event):
            await asyncio.wait_for(answer.wait(), 10)
            return rankings(ORDER)
        return cast("tuple[bytes, bytes]", answer)

    return ConsensusSource(fetch, clock=clock or Clock(), **kw)


async def test_ranks_are_read_behind_once_a_day() -> None:
    clock = Clock()
    answers = [rankings(ORDER), RuntimeError("down"), rankings(ORDER, date(2027, 8, 27))]
    ranks = source(answers, clock, refresh_seconds=100, retry_seconds=10)
    assert ranks.latest() is None  # nobody waits for the first read
    assert ranks.latest() is None
    await ranks.settled()
    first = ranks.latest()
    assert first is not None
    assert ranks.reads == 1
    clock.now = 150
    assert ranks.latest() is first  # the last good ones while the read runs
    await ranks.settled()
    assert ranks.latest() is first  # it failed: no retry yet
    assert ranks.reads == 2
    clock.now = 161
    ranks.latest()
    await ranks.settled()
    later = ranks.latest()
    assert later is not None
    assert later.scraped == date(2027, 8, 27)
    await ranks.close()


@pytest.mark.parametrize("answer", [RuntimeError("down"), (b"junk", b"junk"), asyncio.Event()])
async def test_a_source_that_is_down_slow_or_garbage_gives_nothing(answer: Any) -> None:
    ranks = source([answer], timeout_seconds=0.05)
    assert ranks.latest() is None
    await asyncio.wait_for(ranks.settled(), 5)  # the source's own timeout, well before
    assert ranks.latest() is None
    assert ranks.reads == 1
    await ranks.close()


async def test_closing_ends_a_read_under_way() -> None:
    ranks = source([asyncio.Event()])
    ranks.latest()
    await ranks.close()


# --- the advice service -------------------------------------------------------------------


class Sleeper:
    def __init__(self, rows: list[SleeperStatRow] | None = None) -> None:
        self.rows = receivers() if rows is None else rows

    async def fetch(self, season: str) -> list[SleeperStatRow]:
        return self.rows


class Followed:
    draft_id = "d1"

    def __init__(self, season: str = "2027") -> None:
        self.engine = type("Engine", (), {})()
        self.engine.context = make_context(season=season)

    @property
    def session(self) -> DraftSession:
        return cast(DraftSession, self)


def service(
    experts: ExpertMix | None,
    *,
    sleeper: Sleeper | None = None,
    today: date = TODAY,
    kept: KeptCopies | None = None,
) -> AdviceService:
    store = ProjectionStore((sleeper or Sleeper()).fetch, kept=kept)
    return AdviceService(
        store,
        Odds().service,
        today=lambda: today,
        experts=experts,
    )


async def mixed_service(answer: Any, **kw: Any) -> AdviceService:
    ranks = source([answer])
    ranks.latest()
    await ranks.settled()
    return service(ExpertMix(ranks), **kw)


async def test_switched_off_the_rows_and_payload_are_the_stores_own() -> None:
    advice = service(None)
    inputs = await advice.inputs(Followed().session)
    assert inputs.payload is await inputs.store.payload("2027")
    assert inputs.payload.expert_ranks is None
    await advice.close()


async def test_switched_on_a_draft_is_advised_on_the_mix() -> None:
    advice = await mixed_service(rankings(ORDER))
    inputs = await advice.inputs(Followed().session, owner=True)
    assert points(inputs.payload.rows) == pytest.approx(MIXED)
    used = inputs.payload.expert_ranks
    assert used is not None
    assert used.used
    assert used.scraped == SCRAPED
    assert used.weight == 0.25
    # The same rows and ranks are one payload, with a stamp the raw one does not have.
    again = await advice.inputs(Followed().session, owner=True)
    assert again.payload.stamp == inputs.payload.stamp
    raw = await inputs.store.payload("2027")
    assert raw.stamp != inputs.payload.stamp
    assert points(raw.rows) == RAW
    # What has no draft (keepers, the prep board) reads Sleeper's own.
    assert points((await advice.season_inputs("2027")).payload.rows) == RAW
    await advice.close()


async def test_the_saved_copy_is_sleepers_own(tmp_path: Any) -> None:
    kept = KeptCopies(tmp_path)
    advice = await mixed_service(rankings(ORDER), kept=kept)
    await advice.inputs(Followed().session, owner=True)
    await advice.close()  # waits for the copy being written
    saved = kept.load_projections("2027")
    assert saved is not None
    assert points(saved[0]) == RAW


@pytest.mark.parametrize(
    ("answer", "today", "reason"),
    [
        (RuntimeError("down"), TODAY, NOT_READ),
        ((b"junk", b"junk"), TODAY, NOT_READ),
        (rankings(ORDER), date(2027, 9, 4), TOO_OLD),
        (rankings(ORDER, date(2027, 2, 20)), date(2027, 3, 1), OTHER_SEASON),
        (rankings(["nobody1", "nobody2"]), TODAY, NONE_MATCHED),
    ],
)
async def test_without_current_ranks_it_is_sleeper_alone_and_says_why(
    answer: Any, today: date, reason: str
) -> None:
    rows = (
        receivers()
        if reason != NONE_MATCHED
        else STAT_ROWS.validate_python([row(f"k{n}", "K", 100.0 - n) for n in range(12)])
    )
    advice = await mixed_service(answer, today=today, sleeper=Sleeper(rows))
    payload = (await advice.inputs(Followed().session, owner=True)).payload
    assert payload.rows == tuple(rows)
    used = payload.expert_ranks
    assert used is not None
    assert not used.used
    assert used.reason == reason
    await advice.close()


async def test_ranks_just_old_enough_are_used() -> None:
    today = date.fromordinal(SCRAPED.toordinal() + MAX_AGE_DAYS)
    advice = await mixed_service(rankings(ORDER), today=today)
    used = (await advice.inputs(Followed().session, owner=True)).payload.expert_ranks
    assert used is not None
    assert used.used
    await advice.close()


async def test_last_seasons_projections_standing_in_are_not_mixed() -> None:
    class NotOut(Sleeper):
        async def fetch(self, season: str) -> list[SleeperStatRow]:
            return [] if season == "2027" else self.rows

    advice = await mixed_service(rankings(ORDER), sleeper=NotOut())
    payload = (await advice.inputs(Followed().session, owner=True)).payload
    assert payload.season == "2026"
    assert points(payload.rows) == RAW
    used = payload.expert_ranks
    assert used is not None
    assert used.reason == NOT_PROJECTED
    await advice.close()


async def test_advice_does_not_wait_for_the_ranks() -> None:
    gate = asyncio.Event()
    advice = service(ExpertMix(source([gate])))
    before = (await asyncio.wait_for(advice.inputs(Followed().session, owner=True), 5)).payload
    assert points(before.rows) == RAW
    gate.set()
    assert advice.experts is not None
    await advice.experts.source.settled()
    after = (await advice.inputs(Followed().session, owner=True)).payload
    assert points(after.rows) == pytest.approx(MIXED)
    assert after.stamp != before.stamp
    await advice.close()


def test_the_switch_is_off_unless_set() -> None:
    assert Settings().advice_consensus == "off"
    assert _expert_mix(Settings()) is None
    mix = _expert_mix(Settings(advice_consensus="all", advice_consensus_weight=0.5))
    assert mix is not None
    assert mix.weight == 0.5


async def test_the_served_advice_is_on_the_mix_and_says_so_only_when_switched_on() -> None:
    class NoOdds:
        async def availability(self, *args: Any, **kwargs: Any) -> None:
            raise PredictionUnavailableError("not predicted here")

        def recent(self, *args: Any) -> None:
            return None

        def words(self, *args: Any) -> tuple[()]:
            return ()

        def hold_while(self, busy: object) -> None:
            pass

        def wake(self) -> None:
            pass

    async def served(experts: ExpertMix | None) -> dict[str, Any]:
        advice = AdviceService(
            ProjectionStore(Sleeper().fetch),
            cast(PredictionService, NoOdds()),
            today=lambda: TODAY,
            experts=experts,
        )
        followed = Followed()
        followed.engine = DraftEngine(followed.engine.context)
        answer = await advice.advice(followed.session, "m1", owner=True)
        await advice.close()
        return answer.model_dump(mode="json")

    ranks = source([rankings(ORDER)])
    ranks.latest()
    await ranks.settled()
    on, off = await served(ExpertMix(ranks)), await served(None)
    assert "expertRanks" not in off["projections"]
    assert on["projections"].pop("expertRanks") == {
        "used": True,
        "weight": 0.25,
        "scraped": "2027-08-20",
        "reason": None,
    }

    def gains(answer: dict[str, Any]) -> dict[str, float]:
        return {o["playerId"]: o["points"] for o in answer["advice"]["advice"]["options"]}

    raw, mixed = gains(off), gains(on)
    assert raw["sleeper:c"] == 100.0
    assert mixed["sleeper:c"] == pytest.approx(150.0)
    assert raw["sleeper:a"] == 300.0
    assert mixed["sleeper:a"] == pytest.approx(262.5)


# --- the promises of the daily read and the cache -------------------------------------------


async def test_a_new_read_of_either_side_gives_a_new_mix() -> None:
    clock = Clock()
    later = date(2027, 8, 22)
    ranks = source([rankings(ORDER), rankings(["a", "b", "c"], later)], clock, refresh_seconds=10)
    ranks.latest()
    await ranks.settled()
    mix = ExpertMix(ranks)
    stamps = iter(range(100, 200))

    async def mixed(rows: list[SleeperStatRow], stamp: int) -> Any:
        return await mix.mixed(
            rows,
            stamp,
            rows_season="2027",
            draft_season="2027",
            today=TODAY,
            new_stamp=lambda: next(stamps),
        )

    first = await mixed(receivers(), 2)
    assert await mixed(receivers(), 2) is first
    reread = await mixed(receivers(c_injury="Out"), 4)
    assert reread.stamp != first.stamp
    assert points(reread.rows)["c"] == 100.0
    clock.now = 10
    ranks.latest()
    await ranks.settled()
    reranked = await mixed(receivers(), 2)
    assert reranked.stamp not in (first.stamp, reread.stamp)
    # c is now last of the three ranked, so he takes the 3rd of the curve (150).
    assert points(reranked.rows) == {**RAW, "c": 112.5}
    assert reranked.ranks.scraped == later


async def test_reads_are_spaced_and_one_at_a_time() -> None:
    clock = Clock()
    gate = asyncio.Event()
    answers: list[Any] = [gate, RuntimeError("down"), rankings(ORDER)]
    ranks = source(answers, clock, refresh_seconds=100, retry_seconds=10)

    async def read_at(now: float) -> int:
        clock.now = now
        ranks.latest()
        await ranks.settled()
        return ranks.reads

    ranks.latest()
    await asyncio.sleep(0)
    ranks.latest()  # while the first read is under way
    gate.set()
    await ranks.settled()
    assert ranks.reads == 1
    assert await read_at(99) == 1
    assert await read_at(100) == 2  # it fails
    assert await read_at(109) == 2
    assert await read_at(110) == 3


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [(404, b"gone", httpx.HTTPStatusError), (200, b"x" * 11, ValueError)],
)
async def test_a_download_that_fails_or_is_too_large_raises(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, error: type[Exception]
) -> None:
    monkeypatch.setattr(consensus_session, "MAX_BYTES", 10)
    transport = httpx.MockTransport(lambda _request: httpx.Response(status, content=body))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(error):
            await consensus_session._download(client, "https://ranks.invalid/file")


@pytest.mark.parametrize("through_the_service", [False, True])
async def test_closing_cancels_the_read_under_way(through_the_service: bool) -> None:
    ended = asyncio.Event()

    async def fetch() -> tuple[bytes, bytes]:
        try:
            await asyncio.wait_for(asyncio.Event().wait(), 10)
        finally:
            ended.set()
        raise AssertionError("never answers")

    ranks = ConsensusSource(fetch)
    ranks.latest()
    await asyncio.sleep(0)
    if through_the_service:
        await service(ExpertMix(ranks)).close()
    else:
        await ranks.close()
    assert ended.is_set()


async def test_the_server_reads_the_ranks_as_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = asyncio.Event()

    async def fetch() -> tuple[bytes, bytes]:
        asked.set()
        return rankings(ORDER)

    monkeypatch.setattr(main, "http_fetch", lambda: fetch)
    app = FastAPI()
    advice, reports = main._advice_parts(
        app,
        Settings(advice_consensus="all", espn_player_list=False),
        ProjectionStore(Sleeper().fetch),
        Odds().service,
        cast(SleeperClient, None),
    )
    try:
        assert advice.experts is not None
        await asyncio.wait_for(asked.wait(), 5)
    finally:
        app.state.adp_snapshots.cancel()
        await reports.close()
        await advice.close()


def test_a_player_listed_twice_keeps_his_better_rank() -> None:
    day = SCRAPED.isoformat()
    entries = line("x", "WR", 7, day) + line("x", "WR", 3, day) + line("x", "WR", 9, day)
    assert consensus_ranks(*files(entries, SCRAPED, "x")).ranks["x"].ecr == 3.0


def test_the_earliest_allowed_day_is_included() -> None:
    found = snapshots(
        csv.DictReader(io.StringIO(HEADER + filler("2027-08-13"))), sleeper_ids(id_map())
    )
    assert newest_complete(found, not_before=date(2027, 8, 13)).scraped == date(2027, 8, 13)
