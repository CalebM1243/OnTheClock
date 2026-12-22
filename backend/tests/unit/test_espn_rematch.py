"""ESPN drafts that start without Sleeper's player list: matched again when it arrives,
and no drafted player is suggested in the meantime (issue 556).

The first tests replay the recorded ESPN draft of ``test_replay_real_espn_mock`` through
the whole live path; the rest check the pieces.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import parse_line
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.espn.schemas import EspnLeague, EspnPlayer
from ontheclock.adapters.espn.source import EspnFeeds
from ontheclock.domain.enums import Position
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.recommend.taken import gone_keys
from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions.espn_players import FeedMatcher, PlayerListLimits, SleeperPlayerList
from ontheclock.valuation.value import Baseline, adjust
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import (
    LINEUP,
    espn_league,
    espn_players,
    sleeper_players_payload,
    whole_list,
)
from tests.espn_replay import FEEDS, EspnReplay, espn_ids, load, replay_app, snake_team
from tests.replay_helpers import advised_for_turn, receive

RECORDING: dict[str, Any] = load("../mock-12-team-ppr-2026-12.json")
TEAMS, ROUNDS, MINE = RECORDING["teams"], RECORDING["rounds"], RECORDING["myTeam"]
PICKS = [(team, player) for team, _pick, player, _last in RECORDING["initPicks"]] + [
    (int(words[1]), int(words[2]))
    for words in (line.split() for line in RECORDING["lines"])
    if words[0] == "SELECTED"
]


@pytest.fixture(autouse=True)
def when_it_was_drafted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@contextmanager
def draft(
    fake_sleeper: FakeSleeperAPI,
    models: Path,
    *,
    players: list[dict[str, Any]] | None = None,
    broken: int | None = None,
) -> Iterator[tuple[TestClient, EspnReplay]]:
    """The recorded draft's feed, followed for team ``MINE`` on a channel, with Sleeper's
    player list answering ``broken`` when the feed starts."""
    with replay_app(fake_sleeper, models, "adp_ppr") as api:
        api.app.state.sleeper_players.limits = PlayerListLimits(  # type: ignore[attr-defined]
            rematch_delays=(0.05,)
        )
        if broken is not None:
            fake_sleeper.broken["/players/nfl"] = broken
        league = espn_league(
            teams=list(range(1, TEAMS + 1)),
            pick_order=list(range(1, TEAMS + 1)),
            lineup=LINEUP,
            scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
        )
        started = api.post(
            FEEDS,
            json={
                "leagueId": str(RECORDING["leagueId"]),
                "season": "2026",
                "league": league,
                "players": load("espn_players.json") if players is None else players,
            },
        )
        assert started.status_code == 201, started.text
        body = started.json()
        with api.websocket_connect(f"{FEEDS}/{body['feedId']}/channel") as socket:
            socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 5})
            yield api, EspnReplay(socket, api, body["feedId"], body["writeKey"], espn_ids())


def to_my_turn(replay: EspnReplay, pick_no: int) -> list[str]:
    """The lines of every pick before ``pick_no`` not pushed yet."""
    return [replay.line(*PICKS[n - 1]) for n in range(replay.made + 1, pick_no)]


def suggested(replay: EspnReplay, board: dict[str, Any], pick_no: int) -> list[int]:
    """The ESPN ids of the players advice suggests on this board."""
    version = board["snapshot"]["version"]
    fresh, _, _ = advised_for_turn(replay.socket, version, replay.pushed_at, pick_no)
    options = fresh["advice"]["advice"]["options"]
    assert options
    return [replay.to_espn[o["playerId"]] for o in options if o["playerId"] in replay.to_espn]


def not_defenses(pick_no: int) -> int:
    """Picks before ``pick_no`` of players: defenses match by team, list or no list."""
    return sum(player > 0 for _team, player in PICKS[: pick_no - 1])


def my_turns() -> list[int]:
    return [n for n in range(1, TEAMS * ROUNDS + 1) if snake_team(n, TEAMS) == MINE]


def unmatched(board: dict[str, Any]) -> int:
    return sum(p["player"]["playerKey"].startswith("espn:") for p in board["snapshot"]["picks"])


@pytest.mark.timeout(120)
def test_the_board_is_matched_again_when_the_list_arrives(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with draft(fake_sleeper, tmp_path / "models", broken=503) as (_api, replay):
        first, second = my_turns()[2:4]
        board = replay.push(["STATE 1", *to_my_turn(replay, first)])
        assert unmatched(board) == not_defenses(first)
        assert not set(suggested(replay, board, first)) & replay.taken  # the name check
        fake_sleeper.broken.clear()
        matched = receive(
            replay.socket,
            lambda m: m["type"] == "live" and unmatched(m) == 0,
            time.monotonic() + 30,
            "the board matched again",
        )
        picks = matched["snapshot"]["picks"]
        assert [p["pickNo"] for p in picks] == list(range(1, first))
        assert not matched["snapshot"]["anomalies"]
        board = replay.push(to_my_turn(replay, second))
        assert unmatched(board) == 0
        assert not set(suggested(replay, board, second)) & replay.taken


@pytest.mark.timeout(180)
def test_with_no_list_all_draft_nobody_drafted_is_suggested(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with draft(fake_sleeper, tmp_path / "models", broken=503) as (_api, replay):
        for pick_no in my_turns()[::3]:
            board = replay.push(["STATE 1", *to_my_turn(replay, pick_no)])
            assert unmatched(board) == not_defenses(pick_no)
            assert not set(suggested(replay, board, pick_no)) & replay.taken


@pytest.mark.timeout(120)
def test_with_no_players_from_the_extension_ids_still_match(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with draft(fake_sleeper, tmp_path / "models", players=[]) as (_api, replay):
        pick_no = my_turns()[3]
        board = replay.push(["STATE 1", *to_my_turn(replay, pick_no)])
        # Sleeper has few of these players' ESPN ids: the rest are only numbers, so
        # there are no suggestions, with the reason in their place.
        assert 0.1 * (pick_no - 1) < unmatched(board) < pick_no - 1
        for _ in range(50):  # the channel's answers, bounded
            refused = replay.socket.receive_json()
            if refused["type"] == "adviceUnavailable":
                break
        assert refused["detail"] == advice_module.UNIDENTIFIED


def test_rematching_a_whole_board_keeps_every_pick_and_is_quick() -> None:
    catalog = catalog_from(EspnPlayer.model_validate(p) for p in load("espn_players.json"))
    league = EspnLeague.model_validate(
        espn_league(
            teams=list(range(1, TEAMS + 1)),
            pick_order=list(range(1, TEAMS + 1)),
            lineup=LINEUP,
        )
    )
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2026")
    tracker = PickTracker(context, PlayerResolver(None, catalog))
    now = datetime(2026, 8, 20, tzinfo=UTC)
    for team, player in PICKS:
        tracker.apply(parse_line(f"SELECTED {team} {player} 1", league_id=None), now)
    before = dict(tracker.picks)
    index = SleeperIndex.from_payload(load("sleeper_players.json"))
    start = time.process_time()
    events = tracker.rematch(index, now)
    assert time.process_time() - start < 0.2
    assert sorted(tracker.picks) == sorted(before)
    assert [p.player.platform_id for p in tracker.picks.values()] == [
        p.player.platform_id for p in before.values()
    ]
    assert all(p.player.player_key.startswith("sleeper:") for p in tracker.picks.values())
    changed = [e for e in events if isinstance(e, PickMade)]
    assert len(changed) == sum(1 for p in before.values() if p.player.position is not Position.DEF)
    assert tracker.rematch(index, now) == []  # nothing left to change


def test_a_two_way_player_is_matched_where_he_is_drafted() -> None:
    index = SleeperIndex.from_payload(load("sleeper_players.json"))
    found = index.by_name("Travis Hunter", Position.WR, "JAX")
    assert found is not None
    assert found.player_id == "12530"


def test_rematching_never_puts_one_player_at_two_picks() -> None:
    # Two ESPN players of one name, and Sleeper's list knows one: matched by name, both
    # would be him, and the other man would be left among those to suggest.
    league = EspnLeague.model_validate(espn_league())
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2026")
    named = {"fullName": "Sam Twin", "defaultPositionId": 2, "proTeamId": 8}
    catalog = catalog_from(
        EspnPlayer.model_validate({"id": number, **named}) for number in (901, 902)
    )
    tracker = PickTracker(context, PlayerResolver(None, catalog))
    now = datetime(2026, 8, 20, tzinfo=UTC)
    for line in ("SELECTED 1 901 1", "SELECTED 2 902 1"):
        tracker.apply(parse_line(line, league_id=None), now)
    index = SleeperIndex.from_payload(
        {"7": {"full_name": "Sam Twin", "position": "RB", "team": "DET"}}
    )
    tracker.rematch(index, now)
    keys = sorted(pick.player.player_key for pick in tracker.picks.values())
    assert [key.partition(":")[0] for key in keys] == ["espn", "sleeper"]


def test_an_unmatched_pick_takes_his_namesake_at_his_position_off_the_pool() -> None:
    league = EspnLeague.model_validate(espn_league())
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2026")
    catalog = catalog_from(EspnPlayer.model_validate(p) for p in espn_players())
    tracker = PickTracker(context, PlayerResolver(None, catalog))
    now = datetime(2026, 8, 20, tzinfo=UTC)
    engine = DraftEngine(context)
    gibbs = tracker.apply(parse_line("SELECTED 5 4429795 1", league_id=None), now)
    engine.apply_all(gibbs)

    def baseline(player_id: str, name: str, position: Position, team: str) -> Baseline:
        return Baseline(
            player_id=player_id, name=name, position=position, points=100.0, nfl_team=team
        )

    everyone, _ = adjust(
        [
            baseline("sleeper:1", "Jahmyr Gibbs", Position.RB, "DET"),
            baseline("sleeper:2", "Jahmyr Gibbs", Position.RB, "MIA"),
            baseline("sleeper:3", "Jahmyr Gibbs", Position.WR, "DET"),
            baseline("sleeper:4", "Someone Else", Position.RB, "DET"),
        ],
        [],
    )
    assert gone_keys(engine, everyone) == {"espn:4429795", "sleeper:1"}


async def test_a_short_list_is_a_failed_read() -> None:
    answers: list[Any] = [{}, sleeper_players_payload()]

    async def fetch() -> Any:
        return answers.pop(0)

    players = SleeperPlayerList(fetch)
    assert await players.index() is None
    assert await players.index() is None  # resting
    assert await players.index(again=True) is not None
    await players.close()


async def test_the_list_is_retried_after_15_30_then_every_60_seconds() -> None:
    reads = 0

    async def fetch() -> Any:
        nonlocal reads
        reads += 1
        if reads <= 5:
            raise RuntimeError("down")
        return whole_list(sleeper_players_payload())

    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    players = SleeperPlayerList(fetch)
    assert await players.index() is None  # the read as the feed starts
    feeds = EspnFeeds()
    feed = feeds.create(
        EspnLeague.model_validate(espn_league()),
        league_id="1",
        season="2026",
        players=[EspnPlayer.model_validate(p) for p in espn_players()],
        index=None,
        client="me",
    )
    told: list[str] = []
    done = asyncio.Event()

    def rematched(feed_id: str) -> None:
        told.append(feed_id)
        done.set()

    matcher = FeedMatcher(players, feeds, rematched=rematched, sleep=sleep)
    matcher.wake()
    matcher.wake()  # one task, however many feeds start
    async with asyncio.timeout(10):
        await done.wait()
    assert waits == [15.0, 30.0, 60.0, 60.0, 60.0]
    assert told == [feed.feed_id]
    assert feeds.without_player_list() == []
    await matcher.close()
    await players.close()
    feeds.close()


async def test_nothing_is_retried_without_a_list_to_read() -> None:
    feeds = EspnFeeds()
    matcher = FeedMatcher(SleeperPlayerList(None), feeds)
    matcher.wake()
    await matcher.close()


async def test_a_slow_read_is_waited_for_and_then_matches_the_feed() -> None:
    release = asyncio.Event()
    done = asyncio.Event()

    async def fetch() -> Any:
        await release.wait()
        return whole_list(sleeper_players_payload())

    async def sleep(seconds: float) -> None:
        raise AssertionError("a read under way is waited for, not waited after")

    players = SleeperPlayerList(fetch, PlayerListLimits(wait_seconds=0.01))
    assert await players.index() is None  # the feed started without it
    feeds = EspnFeeds()
    feeds.create(
        EspnLeague.model_validate(espn_league()),
        league_id="1",
        season="2026",
        players=[EspnPlayer.model_validate(p) for p in espn_players()],
        index=None,
        client="me",
    )
    matcher = FeedMatcher(players, feeds, rematched=lambda _feed: done.set(), sleep=sleep)
    matcher.wake()
    await asyncio.wait({asyncio.create_task(done.wait())}, timeout=0.05)
    assert not done.is_set()
    release.set()
    async with asyncio.timeout(10):
        await done.wait()
    assert feeds.without_player_list() == []
    await matcher.close()
    await players.close()
    feeds.close()


def test_the_player_up_for_auction_is_matched_again_too() -> None:
    league = EspnLeague.model_validate(espn_league(draft_type="AUCTION"))
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2026")
    catalog = catalog_from(EspnPlayer.model_validate(p) for p in espn_players())
    tracker = PickTracker(context, PlayerResolver(None, catalog))
    now = datetime(2026, 8, 20, tzinfo=UTC)
    tracker.apply(parse_line("BID 5 4429795 7 10000 9000", league_id=None), now)
    assert tracker.block is not None
    assert tracker.block.player_key == "espn:4429795"
    events = tracker.rematch(SleeperIndex.from_payload(sleeper_players_payload()), now)
    assert tracker.block.player_key == "sleeper:9221"
    assert tracker.block.platform_id == "9221"
    assert [type(e).__name__ for e in events] == ["AuctionBlockChanged"]


def test_a_feed_restarted_without_espns_list_uses_the_one_sent_before() -> None:
    feeds = EspnFeeds()
    league = EspnLeague.model_validate(espn_league())
    players = [EspnPlayer.model_validate(p) for p in espn_players()]

    def start(client: str, sent: list[EspnPlayer]) -> str:
        feed = feeds.create(
            league, league_id="1", season="2026", players=sent, index=None, client=client
        )
        return feed.players.resolve(4429795).name

    assert start("me", players) == "Jahmyr Gibbs"
    assert start("me", []) == "Jahmyr Gibbs"
    assert start("someone else", []) == "ESPN player 4429795"  # never another's list
    feeds.close()


@pytest.mark.parametrize(("unnamed", "held_back"), [(1, False), (2, True)])
def test_one_nameless_pick_in_ten_is_allowed_and_two_are_not(unnamed: int, held_back: bool) -> None:
    league = EspnLeague.model_validate(espn_league())
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2026")
    named = espn_players()[: 10 - unnamed]
    tracker = PickTracker(
        context,
        PlayerResolver(None, catalog_from(EspnPlayer.model_validate(p) for p in named)),
    )
    engine = DraftEngine(context)
    now = datetime(2026, 8, 20, tzinfo=UTC)
    ids = [p["id"] for p in named] + [900_000 + n for n in range(unnamed)]
    assert len(ids) == 10
    for team, player in zip(context.slot_to_manager_id.values(), ids, strict=False):
        engine.apply_all(
            tracker.apply(parse_line(f"SELECTED {team} {player} 1", league_id=None), now)
        )
    assert len(engine.picks) == 10
    if held_back:
        with pytest.raises(AdviceUnavailableError):
            advice_module._check_identified(engine)
    else:
        advice_module._check_identified(engine)
