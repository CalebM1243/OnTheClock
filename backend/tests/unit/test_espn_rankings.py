"""ESPN's own draft ranking as an ESPN draft room's list: read with the players, placed
by the ids the pick models know, held on the feed and handed to the predictions."""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.espn.rankings import (
    MAX_PLACE,
    PPR,
    STANDARD,
    SUPERFLEX,
    rank_type,
    room_places,
)
from ontheclock.adapters.espn.schemas import EspnLeague, EspnPlayer
from ontheclock.adapters.espn.source import EspnFeeds
from ontheclock.domain.enums import Platform, Position, RosterSlot
from ontheclock.domain.models import RosterRequirements, ScoringSettings
from ontheclock.prediction.adp import ListedPlayer, RoomList
from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions.room_list import MIN_LISTED, EspnRoomList, RoomLists
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league, espn_players, sleeper_players_payload
from tests.espn_replay import FEEDS, SEASON, load, replay_app
from tests.factories import make_context
from tests.replay_helpers import receive


def ranked(extra: dict[int, dict[str, Any]]) -> list[EspnPlayer]:
    """The helpers' pool, with ``draftRanks`` added by ESPN id."""
    out = []
    for player in espn_players():
        ranks = extra.get(player["id"])
        out.append(EspnPlayer.model_validate({**player, "draftRanks": ranks or {}}))
    return out


def resolver(players: list[EspnPlayer]) -> PlayerResolver:
    return PlayerResolver(
        SleeperIndex.from_payload(sleeper_players_payload()), catalog_from(players)
    )


# ------------------------------------------------------------------------- reading


def test_draft_ranks_are_read_leniently() -> None:
    player = EspnPlayer.model_validate(
        {
            "id": 1,
            "draftRanks": {
                "ppr": 3,
                "STANDARD": "4",
                "SUPERFLEX": 0,
                "ELIMINATION": 6000,
                "bad kind": 1,
                "X" * 30: 1,
                "TRUE": True,
            },
        }
    )
    assert player.draft_ranks == {"PPR": 3, "STANDARD": 4}
    assert EspnPlayer.model_validate({"id": 1, "draftRanks": [1]}).draft_ranks == {}
    assert EspnPlayer.model_validate({"id": 1}).draft_ranks == {}


@pytest.mark.parametrize(
    ("ppr", "superflex", "expected"),
    [(1.0, False, PPR), (0.5, False, PPR), (0.0, False, STANDARD), (0.0, True, SUPERFLEX)],
)
def test_the_ranking_a_league_gets(ppr: float, superflex: bool, expected: str) -> None:
    slots = {RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.WR: 2}
    if superflex:
        slots[RosterSlot.SUPER_FLEX] = 1
    context = make_context(platform=Platform.ESPN).model_copy(
        update={
            "roster": RosterRequirements(slots=slots),
            "scoring": ScoringSettings(points_per_reception=ppr),
        }
    )
    assert rank_type(context) == expected


def test_places_are_by_sleeper_id_and_leave_out_who_cannot_be_matched() -> None:
    players = ranked(
        {
            4429795: {"PPR": 1, "STANDARD": 2},  # Gibbs
            4262921: {"PPR": 2},  # Jefferson
            3054211: {"PPR": 3},  # D.J. Moore: by name
            4569618: {"PPR": 4},  # unknown to Sleeper
            3121422: {"PPR": MAX_PLACE + 1},  # past the list
        }
    )
    players.append(EspnPlayer.model_validate({"id": -16008, "draftRanks": {"PPR": 5}}))
    places = room_places(players, resolver(players), PPR)
    assert dict(places) == {"9221": 1.0, "6794": 2.0, "4983": 3.0, "DET": 5.0}
    assert [(p.player_id, p.name, p.position, p.nfl_team) for p in places.players] == [
        ("9221", "Jahmyr Gibbs", Position.RB, "DET"),
        ("6794", "Justin Jefferson", Position.WR, "MIN"),
        ("4983", "D.J. Moore Jr.", Position.WR, "CHI"),
        ("DET", "DET D/ST", Position.DEF, "DET"),
    ]
    assert dict(room_places(players, resolver(players), STANDARD)) == {"9221": 2.0}
    assert len(room_places(players, resolver(players), SUPERFLEX)) == 0


# --------------------------------------------------------------- feed and source


def make_feed(players: list[EspnPlayer], **league: Any) -> tuple[EspnFeeds, str]:
    feeds = EspnFeeds()
    feed = feeds.create(
        EspnLeague.model_validate(espn_league(**league)),
        league_id="424242",
        season="2027",
        players=players,
        index=SleeperIndex.from_payload(sleeper_players_payload()),
        client="1.2.3.4",
    )
    return feeds, feed.feed_id


def test_a_feed_keeps_the_ranking_of_its_league_kind() -> None:
    players = ranked({4429795: {"PPR": 1, "STANDARD": 9}, 4262921: {"PPR": 2}})
    feeds, feed_id = make_feed(players)
    feed = feeds.get(feed_id)
    assert feed is not None
    assert dict(feed.room_list) == {"9221": 1.0, "6794": 2.0}
    feeds, feed_id = make_feed(players, scoring=[{"statId": 53, "points": 0.0}])
    feed = feeds.get(feed_id)
    assert feed is not None
    assert dict(feed.room_list) == {"9221": 9.0}
    feeds, feed_id = make_feed(ranked({}))
    feed = feeds.get(feed_id)
    assert feed is not None
    assert len(feed.room_list) == 0


async def test_the_espn_source_hands_over_a_feeds_list_of_enough_players() -> None:
    feeds, feed_id = make_feed(ranked({4429795: {"PPR": 1}}))
    feed = feeds.get(feed_id)
    assert feed is not None
    context = feed.source.context
    source = EspnRoomList(lambda: feeds)
    assert await source(context) is None  # one player is no list
    feed.room_list = RoomList(ListedPlayer(f"p{i}", float(i + 1)) for i in range(MIN_LISTED))
    assert await source(context) == feed.room_list
    assert await EspnRoomList(lambda: None)(context) is None
    other = context.model_copy(update={"draft_id": "espn-" + "f" * 32})
    assert await source(other) is None
    sleeper = make_context(platform=Platform.SLEEPER)
    assert await source(sleeper) is None
    feeds.end(feed_id)
    assert await source(context) is None


async def test_room_lists_ask_each_source_in_turn() -> None:
    asked: list[str] = []

    def answering(name: str, answer: dict[str, float] | None) -> Any:
        async def source(_context: Any) -> dict[str, float] | None:
            asked.append(name)
            return answer

        return source

    context = make_context()
    lists = RoomLists(answering("a", None), answering("b", {"x": 1.0}), answering("c", {}))
    assert await lists(context) == {"x": 1.0}
    assert asked == ["a", "b"]
    assert await RoomLists()(context) is None


# ---------------------------------------------------------------- through the server


@pytest.fixture(autouse=True)
def when_it_was_drafted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.mark.timeout(60)
def test_an_espn_drafts_predictions_use_espns_ranking(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    players = load("espn_players.json")
    # ESPN's ranking: the players in the list's own order (any order will do here).
    with_ranks = [{**p, "draftRanks": {"PPR": n}} for n, p in enumerate(players, start=1)]
    league = espn_league(
        teams=list(range(1, 13)),
        pick_order=list(range(1, 13)),
        scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
    )
    with replay_app(fake_sleeper, tmp_path / "models", "adp_ppr") as api:
        reports = {}
        for name, sent in (("without", players), ("with", with_ranks)):
            started = api.post(
                FEEDS,
                json={"leagueId": "1", "season": SEASON, "league": league, "players": sent},
            )
            assert started.status_code == 201, started.text
            feed = started.json()["feedId"]
            with api.websocket_connect(f"{FEEDS}/{feed}/channel") as socket:
                socket.send_json({"slot": 5, "top": 3})
                reports[name] = receive(
                    socket,
                    lambda m: m["type"] == "availability",
                    time.monotonic() + 30,
                    "a prediction",
                )["report"]
    assert reports["without"]["roomListUsed"] is False
    assert reports["with"]["roomListUsed"] is True
    # The list names its players, so the ones the models' table lacks are added.
    assert reports["without"]["playersFromList"] == 0


def test_draft_ranks_from_1_to_5000_with_names_up_to_24_characters_are_read() -> None:
    ranks = {"A": 1, "B" * 24: 5000, "C" * 25: 7, "D": 5001}
    player = EspnPlayer.model_validate({"id": 1, "draftRanks": ranks})
    assert player.draft_ranks == {"A": 1, "B" * 24: 5000}
