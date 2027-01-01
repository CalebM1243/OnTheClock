"""Joining ESPN's players to Sleeper's, and the expert ranks to both: what a silent
mistake would get wrong (the team shown, a league refused over one odd row, a list read
again on every look)."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import date
from itertools import count
from typing import Any

import pytest

from ontheclock.adapters.consensus import Snapshot
from ontheclock.adapters.espn.mapping import build_context, keeper_picks, map_scoring
from ontheclock.adapters.espn.players import CatalogPlayer, PlayerResolver, SleeperIndex
from ontheclock.adapters.espn.schemas import EspnLeague, EspnScoringItem
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DraftContext
from ontheclock.sessions.consensus import ConsensusSource, ExpertMix
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from tests.espn_helpers import espn_league, sleeper_players_payload


class Clock:
    """A machine that has been up for a while: its clock never starts at 0."""

    def __init__(self) -> None:
        self.now = 500_000.0

    def __call__(self) -> float:
        return self.now


# ------------------------------------------------------------- one player, two sources


def _one(entry: dict[str, object], listed: CatalogPlayer) -> Any:
    index = SleeperIndex.from_payload({"77": {"espn_id": 1, "full_name": "Ty Low"} | entry})
    return PlayerResolver(index, {1: listed}).resolve(1)


def test_a_matched_players_team_is_sleepers_and_espns_only_when_sleeper_has_none() -> None:
    listed = CatalogPlayer(1, "Ty Low", Position.RB, "KC")
    assert _one({"position": "RB", "team": "DEN"}, listed).nfl_team == "DEN"
    assert _one({"position": "RB", "team": None}, listed).nfl_team == "KC"


def test_a_matched_player_sleeper_gives_no_position_has_espns() -> None:
    listed = CatalogPlayer(1, "Ty Low", Position.RB, "KC")
    player = _one({"team": "KC"}, listed)
    assert (player.player_key, player.position) == ("sleeper:77", Position.RB)
    assert _one({"position": "WR", "team": "KC"}, listed).position is Position.WR


def test_blank_text_from_sleeper_is_no_text() -> None:
    index = SleeperIndex.from_payload(
        {"1": {"full_name": "  ", "first_name": "Ty", "last_name": "Low", "position": "RB"}}
    )
    assert index.players["1"].name == "Ty Low"


def test_players_with_no_real_espn_id_are_not_joined_by_it() -> None:
    index = SleeperIndex.from_payload(
        {"1": {"espn_id": 0, "full_name": "A B"}, "2": {"espn_id": -16008, "full_name": "C D"}}
    )
    assert index.by_espn_id(0) is None
    assert index.by_espn_id(-16008) is None


# --------------------------------------------------- an ESPN league with one odd row in it


def _context(league: dict[str, Any]) -> DraftContext:
    read = EspnLeague.model_validate(league)
    return build_context(read, draft_id="espn-x", league_id="424242", season="2027")[0]


def test_a_lineup_slot_nobody_knows_yet_does_not_cost_the_league() -> None:
    league = espn_league()
    before = _context(league).roster
    league["settings"]["rosterSettings"]["lineupSlotCounts"]["99"] = 1
    assert _context(league).roster == before


def test_a_board_row_without_a_number_or_a_team_is_passed_over() -> None:
    picks = [
        {"teamId": 1, "playerId": 4262921, "keeper": True},
        {"overallPickNumber": 1, "playerId": 4242335, "keeper": True},
        {"overallPickNumber": 25, "teamId": 1, "playerId": 4429795, "keeper": True},
    ]
    league = espn_league(keeper_count=2, picks=picks)
    assert keeper_picks(EspnLeague.model_validate(league)) == [(25, 1, 4429795, 0)]
    assert _context(league).settings.teams > 1


def test_a_board_listed_before_the_order_is_set_trades_nothing() -> None:
    league = espn_league(picks=[{"overallPickNumber": 2, "teamId": 9, "playerId": -1}])
    league["settings"]["draftSettings"]["pickOrder"] = []
    context = _context(league)
    assert not context.has_pick_order
    assert context.traded_picks == ()


# ------------------------------------------------------------------ how often lists are read


async def test_sleepers_list_is_read_once_a_day_and_once_a_rest() -> None:
    clock = Clock()
    answers: list[Any] = [sleeper_players_payload(), RuntimeError("down")]

    async def fetch() -> Any:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    limits = PlayerListLimits(ttl_seconds=100, retry_seconds=10)
    players = SleeperPlayerList(fetch, limits, monotonic=clock)
    held = await players.index()
    assert held is not None
    clock.now += 99
    assert players.index_now() is held
    assert players.reads == 1
    clock.now += 1  # a day old: read behind, and the old list serves meanwhile
    assert players.index_now() is held
    assert not players.waiting_to_read
    assert players.index_now() is held  # the same read, not a second one
    assert await players.index() is held  # it failed
    assert players.reads == 2
    clock.now += 9
    assert players.index_now() is held
    assert players.reads == 2
    await players.close()


async def test_a_list_half_as_long_is_kept_and_a_shorter_one_is_refused() -> None:
    clock = Clock()
    sizes = [10, 5, 2]

    async def fetch() -> Any:
        size = sizes.pop(0)
        return {str(n): {"full_name": f"P {n}", "position": "RB"} for n in range(size)}

    limits = PlayerListLimits(ttl_seconds=100, retry_seconds=10, min_players=2)
    players = SleeperPlayerList(fetch, limits, monotonic=clock)
    lengths = []
    for _ in range(3):
        index = await players.index()
        assert index is not None
        lengths.append(len(index))
        clock.now += 100
    assert lengths == [10, 5, 5]
    await players.close()


@pytest.mark.parametrize("limits", [{"min_players": -1}, {"rematch_delays": ()}])
def test_list_limits_that_would_never_work_are_refused(limits: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        PlayerListLimits(**limits)


class _Ranks(ConsensusSource):
    """Ranks already read: none for this season, so nothing is mixed."""

    def __init__(self) -> None:
        async def never() -> tuple[bytes, bytes]:
            raise AssertionError("not read here")

        super().__init__(never)

    def latest(self) -> Snapshot | None:
        return None


async def _stamp(mix: ExpertMix, rows_stamp: int, stamps: Any) -> int:
    await asyncio.sleep(0)
    mixed = await mix.mixed(
        [],
        rows_stamp,
        rows_season="2027",
        draft_season="2027",
        today=date(2027, 8, 25),
        new_stamp=lambda: next(stamps),
    )
    return mixed.stamp


async def test_the_newest_mixes_are_the_ones_kept() -> None:
    mix, stamps = ExpertMix(_Ranks()), count(1)
    first = [await _stamp(mix, n, stamps) for n in range(ExpertMix.KEPT)]
    assert await _stamp(mix, 0, stamps) == first[0]  # used again: now the most recent
    newest = await _stamp(mix, 99, stamps)  # one too many: the longest unused goes
    assert isinstance(mix._kept, OrderedDict)
    assert await _stamp(mix, 99, stamps) == newest
    assert await _stamp(mix, 0, stamps) == first[0]
    assert await _stamp(mix, 1, stamps) != first[1]


async def test_the_ranks_are_read_once_a_day_on_a_machine_long_up() -> None:
    clock = Clock()

    async def fetch() -> tuple[bytes, bytes]:
        raise RuntimeError("down")

    ranks = ConsensusSource(fetch, clock=clock, refresh_seconds=100, retry_seconds=10)
    ranks._read_at = clock()  # read just now
    clock.now += 99
    ranks.latest()
    await asyncio.sleep(0)
    assert ranks.reads == 0
    clock.now += 1
    ranks.latest()
    await ranks.settled()
    assert ranks.reads == 1


def test_a_kicking_rule_set_for_the_kicker_spot_is_the_rule() -> None:
    # Some leagues write the points for a kick only on the kicker's spot.
    items = [EspnScoringItem(statId=86, points=0, pointsOverrides={"17": 2})]
    scoring, unread = map_scoring(items)
    assert (scoring.raw["xpm"], unread) == (2.0, ())
