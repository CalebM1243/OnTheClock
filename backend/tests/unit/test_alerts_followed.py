"""The followed players in the evening waiver messages (issue #1987, docs/ALERTS.md)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Collection, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.alerts_push.espn import EspnWaiverReader
from ontheclock.alerts_push.evening import UNSEEN
from ontheclock.alerts_push.followed import News, Pool, followed_news, moves_named, state
from ontheclock.alerts_push.loop import AlertLoop, WaiverRead, short_clock
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.alerts_push.words import PICKUPS_LOCKED
from ontheclock.api.waivers import WaiverAdvice, espn_tab, game_lines_of
from ontheclock.config import Settings
from ontheclock.followed import Followed, FollowStore
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import Game, Slate, WeekLines
from tests.unit.test_alerts_evening import CLAIM, WEDNESDAY_RUN, Evening, claim
from tests.unit.test_alerts_loop import at
from tests.unit.test_alerts_midweek import FRI, SAT, THU, TUE, Midweek, answer, free, nothing
from tests.unit.test_alerts_sunday_espn import _Lines, _snapshot

RUN = at("2027-10-13", "03:00")
TUE_ = "2027-10-05"


def who(pid: str) -> Followed:
    return Followed(pid, f"Guy {pid}", "RB", "KC")


def clock(when: datetime) -> str:
    return short_clock(when, "America/New_York")


def news(watched: list[tuple[str, bool]], pool: Pool, named: dict[str, str] | None = None) -> News:
    return followed_news([(who(p), told) for p, told in watched], pool, named or {}, clock)


def pool(*, taken: str = "", now: str = "", claim_: str = "", **runs: datetime) -> Pool:
    addable = {p: Add.NOW for p in now} | {p: Add.CLAIM for p in claim_}
    return Pool(frozenset(taken), addable, runs)


# ---------------------------------------------------------------- the lines


def test_a_free_player_and_one_on_waivers() -> None:
    said = news([("a", False), ("b", False)], pool(now="a", claim_="b", b=RUN))
    assert said.lines == (
        "Guy a, whom you follow, is free now.",
        "Guy b, whom you follow, is on waivers until Wed 3 AM.",
    )
    assert [p for p, _ in said.told] == ["a", "b"]
    assert news([("b", False)], pool(claim_="b")).lines == (
        "Guy b, whom you follow, is on waivers.",
    )


def test_three_at_once_name_two_and_the_third_stays_untold() -> None:
    said = news([("a", False), ("b", False), ("c", False)], pool(now="abc"))
    assert said.lines[2:] == ("and 1 more you follow.",)
    assert [p for p, _ in said.told] == ["a", "b"]


def test_one_already_named_as_a_move_is_told_without_a_line_of_his_own() -> None:
    lines = ["Add Guy a, drop B (+2.0 this week)."]
    said = news([("a", False)], pool(now="a"), moves_named([("a", "Guy a")], lines))
    assert said == News((), (("a", lines[0]),), ())
    assert moves_named([("z", "Guy z")], lines) == {}


def test_told_once_until_he_has_been_on_a_team() -> None:
    assert news([("a", True)], pool(now="a")) == News()
    assert news([("a", True)], pool(taken="a")) == News(gone=("a",))
    assert news([("a", False)], pool(taken="a")) == News()
    assert news([("a", False)], pool(now="a")).lines != ()


@pytest.mark.parametrize("found", [None, Add.UNKNOWN, Add.NO])
def test_a_state_that_cant_be_told_is_not_free(found: Add | None) -> None:
    unsure = Pool(frozenset(), {} if found is None else {"a": found})
    assert state(unsure, "a") is None
    assert news([("a", False)], unsure) == News()
    assert news([("a", True)], unsure) == News()


# ---------------------------------------------------------------- the store


def test_one_free_as_he_is_followed_counts_as_told(tmp_path: Path) -> None:
    kept = FollowStore(tmp_path / "f.sqlite3", key=DataKey("k" * 44))
    kept.add("1", "sleeper", "9", who("a"), free=True)
    kept.add("1", "sleeper", "9", who("b"), free=False)
    kept.add("1", "sleeper", "9", who("b"), free=True)  # followed again: nothing changes
    assert [told for _, told in kept.watched("1", "sleeper", "9")] == [True, False]
    kept.set_told("1", "sleeper", "9", ["b"], True)
    kept.set_told("1", "sleeper", "9", ["a"], False)
    assert [told for _, told in kept.watched("1", "sleeper", "9")] == [False, True]
    kept.close()


def test_a_file_from_before_gets_the_column_and_counts_its_players_as_told(
    tmp_path: Path,
) -> None:
    path = tmp_path / "f.sqlite3"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE followed (account TEXT NOT NULL, league TEXT NOT NULL, "
        "player TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (account, league, player))"
    )
    row = {"player_id": "a", "name": "Guy a", "position": "RB", "team": "KC"}
    old.execute("INSERT INTO followed VALUES ('1','sleeper:9','a',?)", (json.dumps(row),))
    old.commit()
    old.close()
    kept = FollowStore(path)
    assert kept.watched("1", "sleeper", "9") == [(who("a"), True)]
    kept.close()


# ---------------------------------------------------------------- the loop


class Who:
    """The league's players, as the pool of a read says them."""

    def __init__(self) -> None:
        self.pool = pool(now="a")
        self.asked: list[list[str]] = []

    async def __call__(self, players: Collection[str]) -> Pool:
        self.asked.append(list(players))
        return self.pool


MADE: list[FollowStore] = []


@pytest.fixture(autouse=True)
def closed() -> Iterator[None]:
    yield
    while MADE:
        MADE.pop().close()


class Following:
    """Mixed into a world: the loop has a store of followed players."""

    followed: FollowStore

    def restart(self) -> AlertLoop:
        loop: AlertLoop = super().restart()  # type: ignore[misc]
        if not hasattr(self, "followed"):
            self.followed = FollowStore(None)
            MADE.append(self.followed)
        loop.follows = self.followed
        return loop

    def follow(self, *ids: str, league: str = "1", platform: str = "sleeper") -> None:
        for pid in ids:
            self.followed.add("1", platform, league, who(pid), free=False)

    def told(self, league: str = "1", platform: str = "sleeper") -> list[bool]:
        return [told for _, told in self.followed.watched("1", platform, league)]


class Tuesdays(Following, Evening):
    pass


class Midweeks(Following, Midweek):
    pass


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def with_pool(who_: Who, advice: WaiverAdvice = CLAIM, **more: Any) -> Any:
    return claim(advice, pool=who_, **more)


NO_MOVES = CLAIM.model_copy(update={"moves": []})


@pytest.mark.parametrize("platform", ["sleeper", "espn"])
def test_the_line_goes_below_the_moves_once_even_over_a_restart(
    store: PushStore, platform: str
) -> None:
    world = Tuesdays(store, at(TUE_, "19:55"))
    world.want("1", with_pool(Who(), note="From ESPN, Tue 7:00 PM."), platform=platform)
    world.follow("a", platform=platform)
    world.run_to(at(TUE_, "20:05"))
    world.restart()
    world.run_to(at(TUE_, "20:30"))
    [sent] = world.sent
    move, line, note, unseen = sent["body"].split("\n")
    assert move.startswith("Claim Player N")
    assert line == "Guy a, whom you follow, is free now."
    assert (note, unseen) == ("From ESPN, Tue 7:00 PM.", UNSEEN)
    assert world.told(platform=platform) == [True]


def test_a_followed_player_alone_is_a_message(store: PushStore) -> None:
    world = Tuesdays(store, at(TUE_, "19:55"))
    world.want("1", with_pool(Who(), NO_MOVES))
    world.follow("a")
    world.run_to(at(TUE_, "20:30"))
    [sent] = world.sent
    assert sent["body"] == "Guy a, whom you follow, is free now."
    assert sent["url"] == "/app/league/#waivers/sleeper/1/someone"


def test_with_nobody_followed_the_message_is_what_it_was(store: PushStore, tmp_path: Path) -> None:
    other = PushStore(tmp_path / "b.sqlite3", key=DataKey("d" * 44))
    plain = Evening(other, at(TUE_, "19:55"))
    plain.want("1", claim())
    plain.run_to(at(TUE_, "20:30"))
    asked = Who()
    world = Tuesdays(store, at(TUE_, "19:55"))
    world.want("1", with_pool(asked))
    world.run_to(at(TUE_, "20:30"))
    other.close()
    assert world.raw == plain.raw != []
    assert asked.asked == []


def test_a_push_that_reached_no_phone_leaves_him_untold(store: PushStore) -> None:
    world = Tuesdays(store, at(TUE_, "19:55"))
    world.want("1", with_pool(Who(), NO_MOVES))
    world.follow("a")
    world.outcome = Delivery.FAILED
    world.run_to(at(TUE_, "20:00"))
    assert world.told() == [False]
    world.outcome = Delivery.SENT
    world.run_to(at(TUE_, "20:30"))
    assert len(world.sent) == 1
    assert world.told() == [True]


def test_a_pool_that_cant_be_read_never_costs_the_message(store: PushStore) -> None:
    async def broken(players: Collection[str]) -> Pool:
        raise RuntimeError("no")

    world = Tuesdays(store, at(TUE_, "19:55"))
    world.want("1", claim(pool=broken))
    world.follow("a")
    world.run_to(at(TUE_, "20:30"))
    [sent] = world.sent
    assert sent["body"].startswith("Claim Player N")
    assert world.told() == [False]


def test_pickups_locked_is_said_before_him(store: PushStore) -> None:
    over = NO_MOVES.model_copy(update={"over_roster": _over()})
    world = Tuesdays(store, at(TUE_, "19:55"))
    world.want("1", with_pool(Who(), over))
    world.follow("a")
    world.run_to(at(TUE_, "20:30"))
    assert world.sent[0]["body"].split("\n")[0] == PICKUPS_LOCKED


def _over() -> Any:
    from ontheclock.api.over_roster import OverRosterOut

    return OverRosterOut(count=1, drop=[], ir=[], taxi=[], pickups_only=False)


def test_a_midweek_look_says_him_when_he_comes_free_and_again_after_a_team_had_him(
    store: PushStore,
) -> None:
    there = Who()
    there.pool = pool(taken="a")
    world = Midweeks(store, at(THU, "19:55"))
    world.league("1", WaiverRead(answer(), pool=there))
    world.follow("a")
    world.run_to(at(THU, "20:30"))
    assert world.sent == []
    there.pool = pool(claim_="a", a=WEDNESDAY_RUN + timedelta(days=7))
    world.run_to(at(FRI, "20:30"))
    [sent] = world.sent
    assert sent["body"] == "Guy a, whom you follow, is on waivers until Wed 3 AM ET."
    world.run_to(at(SAT, "20:30"))
    assert len(world.sent) == 1  # still free: said once


def test_a_midweek_move_and_line_share_one_message(store: PushStore) -> None:
    there = Who()
    world = Midweeks(store, at(FRI, "19:55"))
    world.league("1", WaiverRead(free("X"), pool=there))
    world.follow("a", "X")
    there.pool = pool(now="aX")
    world.run_to(at(FRI, "20:30"))
    [sent] = world.sent
    move, line = sent["body"].split("\n")
    assert move.startswith("Add Player X")  # named as the move, so not again
    assert line == "Guy a, whom you follow, is free now."
    assert world.told() == [True, True]


def test_no_second_message_on_the_evening_the_claims_one_went(store: PushStore) -> None:
    there = Who()
    there.pool = pool(taken="a")
    world = Midweeks(store, at(TUE, "19:55"))
    world.league("1", WaiverRead(answer(), pool=there), evening=with_pool(there))
    world.follow("a")
    world.run_to(at(TUE, "20:30"))
    assert len(world.sent) == 1
    there.pool = pool(now="a")
    friday = Midweeks(store, at(FRI, "19:55"))
    friday.followed = world.followed
    friday.league("1", WaiverRead(answer(), pool=there))
    at_ = at(FRI, "20:30").timestamp() + 0.125
    store.tell(1, League("sleeper", "1", "someone", waivers=True), at_, _sent_evening())
    friday.run_to(at(FRI, "20:30"))
    assert friday.sent == []
    assert world.told() == [False]


def _sent_evening() -> Any:
    from ontheclock.alerts_push.store import Told

    return Told(1, checked=True, added=frozenset({"N"}))


def test_nothing_new_and_nobody_free_is_silence(store: PushStore) -> None:
    there = Who()
    there.pool = pool(taken="a")
    world = Midweeks(store, at(FRI, "19:55"))
    world.league("1", nothing())
    world.answers["1"] = WaiverRead(answer(), pool=there)
    world.follow("a")
    world.run_to(at(FRI, "20:30"))
    assert world.sent == []


# ---------------------------------------------------------------- ESPN's read


def test_an_espn_read_says_who_has_whom_and_an_old_one_names_nobody() -> None:
    now = at("2027-10-12", "20:00")
    games = WeekLines({"BUF": Game(3, 44, True, now + timedelta(days=5))}, now)
    app = create_app(Settings(espn_injury_news=False, espn_projection_average=False))
    app.state.game_lines = _Lines(now, games)
    snapshot = _snapshot()
    with TestClient(app) as api:
        assert api.post("/api/v1/espn/leagues/11/waivers", json=snapshot).status_code == 200

        async def tab(account: int, league_id: str) -> tuple[WaiverAdvice, Kept] | None:
            [caller] = app.state.espn_waivers._by_caller
            return await espn_tab(app, caller, league_id)

        week = Slate(2027, 4, {"BUF": now + timedelta(days=5)})

        def read(later: timedelta) -> WaiverRead:
            made = asyncio.run(tab(1, "11"))
            assert made is not None
            reader = EspnWaiverReader(
                tab, clock=lambda: made[1].read_at + later, lines=game_lines_of(app)
            )
            return asyncio.run(reader(1, League("espn", "11"), week))

        fresh = read(timedelta(minutes=1))
        assert fresh.pool is not None
        found = asyncio.run(fresh.pool(["4"]))
        assert state(found, "4") == "free"
        assert state(found, "1") == "taken"
        assert read(timedelta(hours=25)).pool is None
