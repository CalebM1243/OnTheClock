"""Behaviours of the Yahoo adapter that a review found no test would notice losing."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import pytest

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.yahoo.frames import parse_line
from ontheclock.adapters.yahoo.mapping import build_context, map_scoring
from ontheclock.adapters.yahoo.players import YahooPlayerResolver, catalog_from
from ontheclock.adapters.yahoo.schemas import YahooLeague, YahooPlayer, YahooStatRule
from ontheclock.adapters.yahoo.source import FeedLimits, YahooDraftSource
from ontheclock.domain.enums import DraftStatus, Position
from ontheclock.domain.events import DraftEvent, PickMade, PicksInvalidated
from ontheclock.recommend.live import AdviceUnavailableError
from tests.unit.test_yahoo_board import board, feed
from tests.yahoo_helpers import (
    ORDER,
    order_line,
    pick_line,
    picks_line,
    rule,
    snake_owners,
    yahoo_league,
    yahoo_players,
)

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
OWNERS = snake_owners(ORDER)


def source() -> YahooDraftSource:
    context, _ = build_context(
        YahooLeague.model_validate(yahoo_league()), draft_id="y", league_id="1", season="2027"
    )
    players = catalog_from(YahooPlayer.model_validate(p) for p in yahoo_players())
    return YahooDraftSource(
        context, YahooPlayerResolver(None, players), limits=FeedLimits(), now=lambda: NOW
    )


# ------------------------------------------------------------------ a heavy batch


def test_of_a_batch_only_the_newest_whole_record_is_read() -> None:
    src = source()
    lines = [order_line(OWNERS)] * 200 + [picks_line([(1, 40001, 7)])] * 200
    lines += [pick_line(2, 40002, 3)]
    src.push(lines)
    assert src.tracker.stats.orders == 1
    assert src.tracker.stats.frames == 3  # R, the last P, the single pick
    assert sorted(src.tracker.picks) == [1, 2]


def test_a_batch_that_ends_in_an_undo_is_read_in_order() -> None:
    src = source()
    src.push([order_line(OWNERS), picks_line([(1, 40001, 7), (2, 40002, 3)]), "u|2|3|40002"])
    assert sorted(src.tracker.picks) == [1]


# ------------------------------------------------------------------ board rules


def test_a_clock_at_a_pick_we_hold_means_it_was_taken_back() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    events = feed(b, "D|2|3|30")
    assert sorted(b.picks) == [1]
    assert PicksInvalidated(from_pick_no=2) in events


def test_a_clock_at_the_next_pick_changes_nothing() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7))
    assert feed(b, "D|2|3|30") == []
    assert sorted(b.picks) == [1]


def test_a_pick_that_disagrees_with_the_order_is_logged_once_for_an_order(
    caplog: pytest.LogCaptureFixture,
) -> None:
    b = board()
    feed(b, order_line(OWNERS))
    with caplog.at_level(logging.WARNING):
        feed(b, *[pick_line(n, 40000 + n, 12) for n in range(1, 4)])
        feed(b, pick_line(3, 40009, 12))  # a correction: made again
    disagreements = [r for r in caplog.records if "the board says team" in r.getMessage()]
    assert len(disagreements) == 1


def test_a_reset_clears_the_clock_and_status_two_alone_starts_nothing() -> None:
    b = board()
    feed(b, order_line(OWNERS), "H|S|1|2")
    assert b.status is DraftStatus.PRE_DRAFT
    feed(b, pick_line(1, 40001, 7), "D|2|3|30")
    assert b.clock is not None
    feed(b, "r")
    assert b.clock is None
    assert b.status is DraftStatus.PRE_DRAFT


def test_status_one_starts_the_draft() -> None:
    b = board()
    feed(b, "H|S|1|1")
    assert b.status is DraftStatus.DRAFTING


def test_an_order_that_fits_no_draft_is_not_taken() -> None:
    b = board()
    before = b.context
    assert feed(b, order_line(OWNERS[:100])) == []  # 100 is not a whole number of rounds
    assert feed(b, order_line([])) == []
    assert b.context == before


def test_picks_past_a_shorter_order_are_dropped() -> None:
    b = board()
    feed(b, order_line(OWNERS[:24]))  # two rounds of twelve
    assert b.total_picks == 24
    events = feed(b, pick_line(25, 40001, 7))
    assert made(events) == []
    assert b.picks == {}


def made(events: list[DraftEvent]) -> list[int]:
    return [e.pick.pick_no for e in events if isinstance(e, PickMade)]


def test_a_rematch_never_puts_one_player_at_two_picks() -> None:
    b = board()
    feed(b, order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
    # Sleeper's list says both Yahoo ids are the same man: the second keeps what it had.
    index = SleeperIndex(
        [
            SleeperPlayer("1", "Jahmyr Gibbs", Position.RB, "DET", yahoo_id=40001),
            SleeperPlayer("1", "Jahmyr Gibbs", Position.RB, "DET", yahoo_id=40002),
        ]
    )
    b.rematch(index, NOW)
    keys = [p.player.player_key for p in b.picks.values()]
    assert len(set(keys)) == len(keys)


# ------------------------------------------------------------------ the notes of a room


def test_notes_that_a_team_is_picked_for_do_not_hide_unreadable_picks() -> None:
    src = source()
    src.push(["0|x|y", "X", "0|x|y", "5|3", "0|x|y"])
    assert src.unreadable == 3


# ------------------------------------------------------------------ scoring


def scored(*rules: dict[str, Any]) -> tuple[dict[str, float], tuple[int, ...]]:
    scoring, unread = map_scoring([YahooStatRule.model_validate(r) for r in rules])
    return scoring.raw, unread


def test_a_bonus_target_that_is_not_whole_is_reported() -> None:
    raw, unread = scored(
        rule("Passing Yards", 0.04, stat_id=4, bonuses=[{"target": 300.5, "points": 3}])
    )
    assert unread == (4,)
    assert "bonus_pass_yd_300" not in raw


def test_a_band_with_a_hole_is_reported() -> None:
    raw, unread = scored(rule("Points Allowed 3-10", 2, "DT", stat_id=44))
    assert unread == (44,)
    assert not any(k.startswith("pts_allow_") for k in raw)


def test_a_rule_with_no_id_is_reported_by_its_place() -> None:
    raw, unread = scored(rule("Strange Category", 2))
    assert unread == (-1,)
    assert raw["yahoo_stat_-1"] == 2


# ------------------------------------------------------------------ the app around it


async def test_the_matcher_gives_a_yahoo_feed_sleepers_list_when_it_arrives() -> None:
    import asyncio

    from ontheclock.adapters.espn.source import EspnFeeds
    from ontheclock.adapters.yahoo.source import YahooFeeds
    from ontheclock.sessions.espn_players import FeedMatcher, PlayerListLimits, SleeperPlayerList
    from tests.espn_helpers import sleeper_players_payload, whole_list

    async def fetch() -> Any:
        return whole_list(sleeper_players_payload())

    async def sleep(_seconds: float) -> None:
        return None

    players = SleeperPlayerList(fetch, PlayerListLimits(wait_seconds=0.01))
    yahoo = YahooFeeds()
    created = yahoo.create(
        YahooLeague.model_validate(yahoo_league()),
        league_id="1",
        season="2027",
        players=[YahooPlayer.model_validate(p) for p in yahoo_players()],
        index=None,
        client="me",
    )
    done = asyncio.Event()
    told: list[str] = []

    def rematched(feed_id: str) -> None:
        told.append(feed_id)
        done.set()

    matcher = FeedMatcher(players, EspnFeeds(), rematched=rematched, sleep=sleep, also=(yahoo,))
    matcher.wake()
    async with asyncio.timeout(10):
        await done.wait()
    assert told == [created.feed_id]
    assert yahoo.without_player_list() == []
    await matcher.close()
    await players.close()
    yahoo.close()


def test_no_advice_while_more_than_one_pick_in_ten_is_only_a_number() -> None:
    from ontheclock.engine import DraftEngine
    from ontheclock.sessions import advice as advice_module

    for unnamed, held_back in ((1, False), (2, True)):
        b = board()
        engine = DraftEngine(b.context)
        owners = OWNERS
        named = yahoo_players()[: 10 - unnamed]
        ids = [p["id"] for p in named] + [900_000 + n for n in range(unnamed)]
        for number, player in enumerate(ids, start=1):
            for event in b.apply(parse_line(pick_line(number, player, owners[number - 1])), NOW):
                if isinstance(event, PickMade):
                    engine.apply(event)
        assert len(engine.picks) == 10
        if held_back:
            with pytest.raises(AdviceUnavailableError):
                advice_module._check_identified(engine)
        else:
            advice_module._check_identified(engine)


async def test_a_yahoo_room_list_is_offered_to_yahoo_drafts_only() -> None:
    from ontheclock.adapters.yahoo.source import YahooFeeds
    from ontheclock.sessions import room_list as room_lists
    from tests.factories import make_context

    feeds = YahooFeeds()
    players = [
        {"id": 50_000 + n, "name": f"P{n}", "position": "WR", "team": "DET", "rank": float(n)}
        for n in range(1, 61)
    ]
    created = feeds.create(
        YahooLeague.model_validate(yahoo_league()),
        league_id="1",
        season="2027",
        players=[YahooPlayer.model_validate(p) for p in players],
        index=SleeperIndex(
            [
                SleeperPlayer(str(n), f"P{n}", Position.WR, "DET", yahoo_id=50_000 + n)
                for n in range(1, 61)
            ]
        ),
        client="me",
    )
    listed = room_lists.YahooRoomList(lambda: feeds)
    assert await listed(created.source.context) is not None
    other = make_context().model_copy(update={"draft_id": created.feed_id})
    assert await listed(other) is None  # a Sleeper draft with that id
    assert await room_lists.YahooRoomList(lambda: None)(created.source.context) is None
    feeds.close()


def test_the_short_name_of_a_missed_kick_is_not_read_as_a_made_one() -> None:
    raw, unread = scored(rule("FGM 0-19", -1, "K", stat_id=60), rule("FG 20-29", 3, "K"))
    assert unread == ()
    assert raw["fgmiss_0_19"] == -1
    assert "fgm_0_19" not in raw
    assert raw["fgm_20_29"] == 3


def test_a_league_with_one_keeper_is_a_keeper_league() -> None:
    from ontheclock.domain.enums import LeagueKind

    one, _ = build_context(
        YahooLeague.model_validate(yahoo_league(keeper_count=1)),
        draft_id="d",
        league_id="1",
        season="2027",
    )
    assert one.league_kind is LeagueKind.KEEPER


def test_columns_known_before_are_not_kept_when_the_room_names_other_teams() -> None:
    from ontheclock.adapters.yahoo.mapping import context_for_order

    positions = {team: team for team in range(1, 13)}
    context, _ = build_context(
        YahooLeague.model_validate(yahoo_league(draft_positions=positions)),
        draft_id="d",
        league_id="1",
        season="2027",
    )
    assert context.slot_to_manager_id  # the league said where each team picks
    # The room's first round has team 101 twice: no column can be read from it, and
    # the columns known are of other teams than its order names.
    owners = [101, *range(102, 112), 101] + [102] * 12
    updated = context_for_order(context, owners)
    assert updated is None or updated.slot_to_manager_id == {}


def test_what_is_said_of_a_manager_is_kept_by_league_for_yahoo_and_espn_not_by_feed() -> None:
    from types import SimpleNamespace

    from ontheclock.domain.enums import Platform
    from ontheclock.sessions.predictions import PredictionService
    from tests.factories import make_context

    def said(platform: Platform, draft_id: str, league: str | None) -> str:
        context = make_context(platform=platform, draft_id=draft_id, league_id=league)
        session = SimpleNamespace(engine=SimpleNamespace(context=context), draft_id=draft_id)
        return PredictionService._said_for(session)  # type: ignore[arg-type]

    assert said(Platform.YAHOO, "yahoo-a", "9") == said(Platform.YAHOO, "yahoo-b", "9")
    assert said(Platform.YAHOO, "yahoo-a", "9") != said(Platform.ESPN, "yahoo-a", "9")
    assert said(Platform.YAHOO, "yahoo-a", "9") != said(Platform.YAHOO, "yahoo-a", "8")
    assert said(Platform.SLEEPER, "123", "9") == "123"
