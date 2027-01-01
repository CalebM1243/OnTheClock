"""Phone alerts for touchdowns (issue #2276, docs/ALERTS.md): a made-up afternoon, read a
minute at a time."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.score_espn import espn_score_view
from ontheclock.alerts_push.score_plays import Stats
from ontheclock.alerts_push.scores import EspnView, ScoreAlerts, ScoreHooks
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.lineups.league import LineupTeam, LineupWeek
from ontheclock.sealing import DataKey
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import Slate
from tests.unit.test_alerts_loop import SUNDAY, at, device, player, slate, week

START = SUNDAY + timedelta(minutes=5)
SCORING = {"rush_td": 6.0, "rec_td": 6.0, "pass_td": 4.0, "rush_yd": 0.1, "rec_yd": 0.1,
           "pass_yd": 0.04}  # fmt: skip


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def matchup(*, mine: tuple[str, ...] = ("A",), theirs: tuple[str, ...] = ("B",)) -> LineupWeek:
    teams = {"A": "BUF", "B": "MIA", "C": "BUF", "Q": "BUF"}
    players = [player(p, teams[p], 10.0) for p in (*mine, *theirs)]
    made = week(players, list(mine))
    return replace(
        made,
        mine=replace(made.mine, starters=mine),
        opponent=LineupTeam("2", "theirs", theirs, theirs, in_slot_order=True),
        scoring=SCORING,
    )


class Afternoon:
    def __init__(self, store: PushStore, start: datetime = START) -> None:
        self.store = store
        self.now = start
        self.schedule: Slate = slate(BUF=SUNDAY, MIA=SUNDAY)
        self.reads: dict[str, Read] = {}
        self.stats: dict[str, dict[str, float]] = {}
        self.sent: list[dict[str, Any]] = []
        self.asked = 0
        self.stats_asked = 0
        self.names: dict[tuple[str, str], str] | None = None
        self.view: EspnView | None = None
        self.alerts = self.restart()

    def restart(self) -> ScoreAlerts:
        world = self

        async def upcoming() -> Slate:
            return world.schedule

        async def lines(season: int, week: int) -> None:
            return None

        async def read(account: int, league: League, _: Slate) -> Read:
            world.asked += 1
            return world.reads[league.league_id]

        async def stats(season: int, week: int) -> tuple[Mapping[str, Stats], datetime]:
            world.stats_asked += 1
            return {p: dict(s) for p, s in world.stats.items()}, world.now

        async def espn(account: int, league: League, week: LineupWeek) -> EspnView | None:
            return world.view

        async def names(account: int) -> dict[tuple[str, str], str] | None:
            return world.names

        async def send(account: int, message: dict[str, object], until: datetime) -> bool:
            world.sent.append(message)
            return True

        def link(leagues: list[League], tab: str) -> str:
            return f"/app/league/#{tab}"

        hooks = ScoreHooks(upcoming, lines, read, stats, espn, names, send, link, lambda _: True)
        self.alerts = ScoreAlerts(self.store, hooks, lambda: world.now)
        return self.alerts

    def watch(
        self, league_id: str, lineup: LineupWeek | None = None, *, platform: str = "sleeper",
        **kept: Any,
    ) -> None:  # fmt: skip
        self.reads[league_id] = Read(lineup or matchup())
        self.store.add(1, device("phone1"))
        league = League(platform, league_id, "someone", **{"scores": True, **kept})
        self.store.watch(1, league)

    def minute(self, **stats: dict[str, float]) -> None:
        self.stats.update(stats)
        asyncio.run(self.alerts.tick(self.now))
        self.now += timedelta(minutes=1)

    @property
    def said(self) -> list[tuple[str, str]]:
        return [(m["title"], m["body"]) for m in self.sent]


def test_a_touchdown_with_what_it_added_and_the_score(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={"rush_yd": 40}, B={"rec_yd": 20})
    world.minute(A={"rush_yd": 52, "rush_td": 1})
    world.minute()
    assert world.said == [("Touchdown, Player A", "+7.2 for you. You lead 11.2 to 2.0.")]
    assert world.sent[0]["url"] == "/app/league/#week"
    assert world.asked == 1  # the lineups once after the kickoff


def test_off_until_switched_on(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1", scores=False)
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    assert (world.sent, world.asked, world.stats_asked) == ([], 0, 0)


def test_a_muted_league_and_best_ball_say_nothing(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1", muted=True)
    world.watch("2", replace(matchup(), best_ball=True))
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    assert world.sent == []


def test_taken_back_and_given_again_says_no_second_message(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    world.minute(A={})  # under review
    world.minute(A={"rush_td": 1})
    assert len(world.sent) == 1


def test_a_later_one_after_a_touchdown_was_taken_back_is_news(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    world.minute(A={})
    for _ in range(6):
        world.minute()
    world.minute(A={"rush_td": 1})
    assert len(world.sent) == 2


def test_the_opponents_only_when_asked_for(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(B={})
    world.minute(B={"rec_td": 1})
    assert world.sent == []
    store.update_setting(1, lambda s: replace(s, score_theirs=True), create=True)
    world.minute()  # followed from now: what was before is not told
    world.minute(B={"rec_td": 2})
    assert world.said == [("Touchdown, Player B", "+6.0 for your opponent. You trail 0.0 to 12.0.")]


def test_each_ten_points_when_asked_for(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    store.update_setting(1, lambda s: replace(s, score_tens=True), create=True)
    world.minute(A={"rush_yd": 95})
    world.minute(A={"rush_yd": 99})
    world.minute(A={"rush_yd": 101})
    world.minute(A={"rush_yd": 108})
    assert [t for t, _ in world.said] == ["Player A passed 10 points"]


def defended() -> LineupWeek:
    """A matchup in which I also start Buffalo's defense, paid 10 for allowing nothing."""
    made = matchup()
    club = player("D", "BUF", 8.0, position="DEF")
    return replace(
        made,
        mine=replace(made.mine, starters=("A", "D")),
        players={**made.players, "D": club},
        scoring={**SCORING, "pts_allow_0": 10.0, "pts_allow_1_6": 7.0, "sack": 1.0},
    )


@pytest.mark.parametrize("restarted", [False, True])
def test_a_defense_does_not_pass_ten_points_at_kickoff(store: PushStore, restarted: bool) -> None:
    world = Afternoon(store)
    world.watch("1", defended())
    store.update_setting(1, lambda s: replace(s, score_tens=True), create=True)
    world.minute(A={})  # his game is on, the defense's hasn't begun
    if restarted:
        world.restart()
    world.minute(D={"pts_allow_0": 1.0})
    world.minute(D={"pts_allow_0": 1.0, "sack": 3})
    assert world.said == []
    world.minute(D={"pts_allow_0": 1.0, "sack": 10})
    assert [t for t, _ in world.said] == ["D D/ST passed 20 points"]


def test_a_first_catch_that_is_a_touchdown_says_what_it_added(store: PushStore) -> None:
    """Neither had a row in the read before: Sleeper lists a player from his first play."""
    world = Afternoon(store)
    world.watch("1", matchup(mine=("Q", "C")))
    world.minute(B={})
    world.minute(Q={"pass_td": 1, "pass_yd": 25}, C={"rec_td": 1, "rec_yd": 25})
    assert world.said == [
        ("Touchdown, Player Q to Player C", "+13.5 for you. You lead 13.5 to 0.0.")
    ]


def test_a_player_missing_from_one_read_keeps_what_he_had(store: PushStore) -> None:
    """His row comes back with the day's points in it: only the new ones are the play's."""
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={"rush_yd": 80}, B={})
    kept = world.stats.pop("A")
    world.minute()
    world.minute(A={**kept, "rush_yd": 81, "rush_td": 1})
    assert [body.split(" You")[0] for _, body in world.said] == ["+6.1 for you."]


def test_a_passer_and_his_catcher_are_one_message(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1", matchup(mine=("Q", "C")))
    world.minute(Q={}, C={})
    world.minute(Q={"pass_td": 1, "pass_yd": 25}, C={"rec_td": 1, "rec_yd": 25})
    assert world.said == [
        ("Touchdown, Player Q to Player C", "+13.5 for you. You lead 13.5 to 0.0.")
    ]


def test_one_message_for_a_player_in_three_leagues(store: PushStore) -> None:
    world = Afternoon(store)
    for league in "123":
        world.watch(league)
    world.names = {("sleeper", n): f"League {n}" for n in "123"}
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    [(title, body)] = world.said
    assert title == "Touchdown, Player A (in 3 leagues)"
    assert body.split("\n")[0] == "League 1: +6.0 for you. You lead 6.0 to 0.0."
    assert len(body.split("\n")) == 3


def test_more_than_four_in_ten_minutes_are_joined(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={})
    for n in range(1, 5):
        world.minute(A={"rush_td": n})
    world.minute(A={"rush_td": 5})
    world.minute(A={"rush_td": 6})
    assert len(world.sent) == 4
    for _ in range(8):
        world.minute()
    assert world.said[4][0] == "2 scores for your matchups"
    assert len(world.sent) == 5


def test_a_restart_says_nothing_twice(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    world.restart()
    world.minute()
    assert len(world.sent) == 1
    world.restart()
    world.minute(A={"rush_td": 2})
    assert world.said[1] == ("Touchdown, Player A", "A starter of yours. You lead 12.0 to 0.0.")


def test_switched_off_and_on_again_it_starts_afresh(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")
    world.minute(A={})
    store.set_kind(1, "scores", False)
    world.minute(A={"rush_td": 1})
    store.set_kind(1, "scores", True)
    world.minute()
    assert world.sent == []


def test_a_guillotine_has_no_opponents_score(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1", replace(matchup(), opponent=None))
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    assert world.said == [("Touchdown, Player A", "+6.0 for you.")]


def test_nothing_is_read_with_no_game_on(store: PushStore) -> None:
    world = Afternoon(store, at("2027-10-03", "22:00"))
    world.watch("1")
    world.minute(A={"rush_td": 1})
    assert (world.asked, world.stats_asked) == (0, 0)


def test_the_week_is_still_followed_once_the_schedule_moves_on(store: PushStore) -> None:
    later = timedelta(days=4)
    world = Afternoon(store)
    world.watch("1")
    world.schedule = replace(slate(BUF=SUNDAY + later), week=5)

    async def lines(season: int, number: int) -> Any:
        from ontheclock.waivers.matchup import Game, WeekLines

        assert number == 4
        return WeekLines({"BUF": Game(None, None, True, SUNDAY)}, SUNDAY)

    world.alerts._hooks = replace(world.alerts._hooks, lines=lines)
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    assert len(world.sent) == 1


def test_an_espn_league_by_our_own_count_and_without_rules(store: PushStore) -> None:
    ids = {"A": "a", "B": "b"}
    lineup = matchup()

    def score(_: str, stats: Stats) -> float:
        return 6.0 * stats.get("rush_td", 0.0)

    def totals(week: LineupWeek, rows: Mapping[str, Stats], now: datetime) -> dict[str, float]:
        return {"A": score("a", rows.get("a", {})), "B": 3.0}

    world = Afternoon(store)
    world.view = EspnView(ids, score, totals)
    world.watch("9", lineup, platform="espn")
    world.minute(a={})
    world.minute(a={"rush_td": 1})
    assert world.said == [("Touchdown, Player A", "+6.0 for you. You lead 6.0 to 3.0.")]
    world.view = EspnView(ids, None, lambda *_: None)
    world.restart()
    world.minute()
    world.minute(a={"rush_td": 2})
    assert world.said[1] == ("Touchdown, Player A", "A starter of yours.")


def test_a_yahoo_league_is_never_followed(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("5", platform="yahoo")
    world.minute(A={"rush_td": 1})
    assert world.asked == 0


def test_a_stats_read_that_is_old_is_not_used(store: PushStore) -> None:
    world = Afternoon(store)
    world.watch("1")

    async def stale(season: int, week: int) -> tuple[Mapping[str, Stats], datetime]:
        return {"A": {"rush_td": 1}}, world.now - timedelta(minutes=10)

    world.alerts._hooks = replace(world.alerts._hooks, stats=stale)
    world.minute()
    assert world.sent == []


def test_200_accounts_in_one_run(store: PushStore) -> None:
    """The load the issue asks about: one read of the stats for everybody."""
    world = Afternoon(store)
    world.reads["1"] = Read(matchup())
    for account in range(1, 201):
        store.add(account, device(f"phone{account}"))
        store.watch(account, League("sleeper", "1", "someone", scores=True))
    world.minute(A={})
    world.minute(A={"rush_td": 1})
    assert (world.stats_asked, len(world.sent)) == (2, 200)


def test_an_espn_view_counts_in_the_leagues_own_rules() -> None:
    """Built from a read as the extension sends it: a defense's and a player's ids."""
    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "leagueId": 9, "season": 2027, "period": 4, "teamId": 1, "players": [],
            "teams": [{"id": 1, "players": []}], "lineupSlotCounts": {2: 1},
        }
    )  # fmt: skip
    view = espn_score_view(snapshot, None, None)
    assert (dict(view.ids), view.score) == ({}, None)
    assert view.totals(matchup(), {}, SUNDAY) is None
