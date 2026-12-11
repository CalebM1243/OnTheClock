"""Sleeper's player list for ESPN matching: read once a day, never a reason to fail;
and the shared services' ESPN rules."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest

from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import Platform
from ontheclock.domain.models import PlayerRef
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import check_advisable
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.sessions.history import SleeperHistory
from ontheclock.sessions.predictions import player_id_for
from tests.espn_helpers import espn_league, sleeper_players_payload


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


async def test_the_list_is_read_once_and_kept_for_a_day() -> None:
    calls = 0

    async def fetch() -> Any:
        nonlocal calls
        calls += 1
        return sleeper_players_payload()

    clock = Clock()
    players = SleeperPlayerList(fetch, monotonic=clock)
    first, second = await asyncio.gather(players.index(), players.index())
    assert first is not None
    assert first is second
    assert calls == 1
    clock.now += 23 * 3600
    assert await players.index() is first
    clock.now += 2 * 3600
    assert await players.index() is not first
    assert calls == 2
    await players.close()


async def test_a_failed_read_rests_and_keeps_the_last_list() -> None:
    answers: list[Any] = [sleeper_players_payload(), RuntimeError("down"), "not a dict"]

    async def fetch() -> Any:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    clock = Clock()
    players = SleeperPlayerList(fetch, PlayerListLimits(retry_seconds=600), monotonic=clock)
    kept = await players.index()
    assert kept is not None
    clock.now += 25 * 3600
    assert await players.index() is kept  # the read failed: the old list stands
    assert players.reads == 2
    assert await players.index() is kept  # resting: not asked again
    assert players.reads == 2
    clock.now += 601
    assert await players.index() is kept  # a payload that can't be read
    assert players.reads == 3
    await players.close()


async def test_a_slow_read_is_not_waited_for_past_the_limit() -> None:
    release = asyncio.Event()

    async def fetch() -> Any:
        await release.wait()
        return sleeper_players_payload()

    players = SleeperPlayerList(fetch, PlayerListLimits(wait_seconds=0.05))
    assert await players.index() is None
    release.set()
    async with asyncio.timeout(5):
        while players._read_at is None:  # noqa: ASYNC110 - waits on the read finishing
            await asyncio.sleep(0)
    assert await players.index() is not None
    await players.close()


async def test_close_stops_a_read_in_flight() -> None:
    started = asyncio.Event()

    async def fetch() -> Any:
        started.set()
        await asyncio.Event().wait()

    players = SleeperPlayerList(fetch, PlayerListLimits(wait_seconds=0.01))
    await players.index()
    await started.wait()
    await players.close()


async def test_no_list_at_all() -> None:
    players = SleeperPlayerList(None)
    assert await players.index() is None
    await players.close()


def test_limits_are_checked() -> None:
    with pytest.raises(ValueError, match="ttl_seconds"):
        PlayerListLimits(ttl_seconds=0)


# ------------------------------------------------------------- shared services' rules


def espn_context(**kwargs: object) -> Any:
    league = EspnLeague.model_validate(espn_league(**kwargs))  # type: ignore[arg-type]
    return build_context(league, draft_id="espn-x", league_id="1", season="2027")[0]


def test_predictions_find_espn_players_by_their_sleeper_id() -> None:
    of = player_id_for(Platform.ESPN)
    matched = PlayerRef(platform_id="4429795", player_key="sleeper:9221", name="A",
                        position=None, nfl_team=None)  # fmt: skip
    unmatched = PlayerRef(platform_id="7", player_key="espn:7", name="B",
                          position=None, nfl_team=None)  # fmt: skip
    assert of(matched) == "9221"
    assert of(unmatched) == "espn:7"
    sleeper = PlayerRef(platform_id="9221", player_key="sleeper:9221", name="A",
                        position=None, nfl_team=None)  # fmt: skip
    assert player_id_for(Platform.SLEEPER)(sleeper) == "9221"


def test_espn_drafts_can_be_advised_when_their_scoring_was_read() -> None:
    check_advisable(espn_context())
    no_scoring = espn_context(scoring=[])
    with pytest.raises(AdviceUnavailableError, match="scoring"):
        check_advisable(no_scoring)
    with pytest.raises(AdviceUnavailableError, match="auction"):
        check_advisable(espn_context(draft_type="AUCTION"))


async def test_past_drafts_are_not_read_for_espn(tmp_path: Any) -> None:
    def never() -> Any:
        raise AssertionError("nothing may be loaded for an ESPN draft")

    history = SleeperHistory.__new__(SleeperHistory)
    history._loaded = never
    priors, report = await history(espn_context())
    assert priors == {}
    assert "Sleeper leagues only" in " ".join(report.notes)


def test_utc_is_used() -> None:  # keeps DTZ honest in this module
    assert datetime.now(UTC).tzinfo is UTC
