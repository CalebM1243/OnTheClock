"""The final score message (issue #2120, docs/ALERTS.md): when a matchup is decided, what
it says, and never twice."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.alerts_push.final_score import (
    Ends,
    Score,
    decided,
    first_week_words,
    tally,
    words,
)
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.league import LineupTeam, LineupWeek, Playoffs
from ontheclock.sealing import DataKey
from ontheclock.waivers.matchup import Game, Slate, WeekLines
from tests.unit.test_alerts_loop import SUNDAY, World, at, device, player, slate, week

EVENING = at("2027-10-03", "17:30")
MONDAY_NIGHT = at("2027-10-04", "20:15")


# ---------------------------------------------------------------- the words


def score(mine: float, theirs: float | None, median: float | None = None) -> Score:
    return Score(mine, theirs, median, SUNDAY)


@pytest.mark.parametrize(
    ("got", "said"),
    [
        (score(118.4, 101.2), "You won, 118.4 to 101.2."),
        (score(99.0, 101.1), "You lost by 2.1, 99.0 to 101.1."),
        (score(104.5, 104.5), "A tie at 104.5. Not official until Thursday."),
        (score(101.0, 100.5), "You won, 101.0 to 100.5. Not official until Thursday."),
        (score(101.24, 101.22), "You won, 101.24 to 101.22. Not official until Thursday."),
        (score(118.4, 101.2, 110.0), "You won, and beat the median, 118.4 to 101.2."),
        (score(99.0, 101.5, 90.0), "You lost by 2.5, but beat the median, 99.0 to 101.5."),
        (score(99.0, 90.0, 110.0), "You won, but missed the median, 99.0 to 90.0."),
        (score(104.2, None), "You scored 104.2 this week."),
    ],
)
def test_the_words(got: Score, said: str) -> None:
    assert words(got) == said


def test_the_playoff_words() -> None:
    assert words(score(110, 90), round_name="semifinals").endswith("You're in the final.")
    assert words(score(110, 90), round_name="final").endswith("You won the title!")
    assert "title" not in words(score(90, 110), round_name="final")
    assert first_week_words(62.3, 50.0) == "You lead by 12.3 after the first week."
    assert first_week_words(50.0, 62.3) == "You trail by 12.3 after the first week."
    assert first_week_words(50.0, 50.0) == "Level at 50.0 after the first week."
    assert tally(["won", "lost", "won", "tied"]) == "2 wins, 1 loss, 1 tie"


# ---------------------------------------------------------------- is it decided


def matchup(
    mine: float = 118.4, theirs: float = 101.2, *, injury: str | None = None, **more: object
) -> LineupWeek:
    players = [player("A", "BUF", 12.0), player("B", "MIA", 8.0, injury)]
    made = week(players, ["A"])
    return replace(
        made,
        mine=replace(made.mine, starters=("A",)),
        opponent=LineupTeam("2", "theirs", ("B",), ("B",), in_slot_order=True),
        scored={"A": mine, "B": theirs},
        **more,  # type: ignore[arg-type]
    )


def ends(over: dict[str, datetime] | None = None, **kickoffs: datetime) -> Ends:
    return Ends(kickoffs or {"BUF": SUNDAY, "MIA": SUNDAY}, over or {})


def test_nothing_until_every_starters_game_has_ended_and_settled() -> None:
    both = matchup()
    assert decided(both, ends(), SUNDAY + timedelta(hours=4, minutes=19)) is None
    found = decided(both, ends(), SUNDAY + timedelta(hours=4, minutes=20))
    assert found is not None
    assert (found.mine, found.theirs) == (118.4, 101.2)
    late = ends(BUF=SUNDAY, MIA=MONDAY_NIGHT)  # theirs still to play
    assert decided(both, late, EVENING + timedelta(hours=8)) is None


def test_the_feed_can_say_sooner_and_a_long_game_waits_for_it() -> None:
    seen = SUNDAY + timedelta(hours=3)
    over = ends({"BUF": seen, "MIA": seen})
    assert decided(matchup(), over, SUNDAY + timedelta(hours=3, minutes=34)) is None
    assert decided(matchup(), over, SUNDAY + timedelta(hours=3, minutes=35)) is not None


def test_a_starter_ruled_out_before_his_game_is_not_waited_for() -> None:
    late = ends(BUF=SUNDAY, MIA=MONDAY_NIGHT)
    assert decided(matchup(theirs=0.0, injury="Out"), late, EVENING) is not None


@pytest.mark.parametrize(
    ("seat", "out", "spare", "waited"),
    [
        ("RB", "RB", "RB", True),
        ("RB", "RB", "WR", False),  # no seat of this league takes both
        ("FLEX", "RB", "WR", True),
        ("FLEX", "RB", "QB", False),
        ("SUPER_FLEX", "RB", "QB", True),
        ("SUPER_FLEX", "QB", "WR", True),
        ("IDP_FLEX", "LB", "DB", True),
    ],
)
def test_a_bench_player_who_can_still_take_an_out_starters_slot_is_waited_for(
    seat: str, out: str, spare: str, waited: bool
) -> None:
    """The slot is still open until the bench player's game: "You lost" could be wrong."""
    late = ends(BUF=SUNDAY, MIA=MONDAY_NIGHT)
    base = matchup(theirs=0.0)
    players = {
        **base.players,
        "B": player("B", "MIA", 8.0, "Out", position=out),
        "C": player("C", "MIA", 9.0, position=spare),
    }
    side = replace(base.opponent, active=("B", "C"))  # type: ignore[type-var]
    week_ = replace(base, seats=(RosterSlot(seat),), players=players, opponent=side)
    assert (decided(week_, late, EVENING) is None) is waited
    assert decided(week_, late, MONDAY_NIGHT + timedelta(hours=5)) is not None


def test_a_game_moved_to_tuesday_is_waited_for() -> None:
    moved = ends(BUF=SUNDAY, MIA=at("2027-10-05", "19:00"))
    assert decided(matchup(), moved, at("2027-10-05", "08:00")) is None


def test_no_matchup_and_a_team_that_is_out_say_nothing() -> None:
    assert decided(replace(matchup(), opponent=None), ends(), EVENING) is None
    assert decided(matchup(out=True), ends(), EVENING) is None


def test_the_median_waits_for_the_whole_week() -> None:
    games = ends(BUF=SUNDAY, MIA=SUNDAY, KC=MONDAY_NIGHT)
    assert decided(matchup(median_game=True), games, EVENING) is None
    assert decided(matchup(), games, EVENING) is not None


# ---------------------------------------------------------------- the check


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def world(store: PushStore, start: datetime = EVENING, **kickoffs: datetime) -> World:
    made = World(store, slate(**(kickoffs or {"BUF": SUNDAY, "MIA": SUNDAY})), start)
    watch(made, "1")
    return made


def watch(made: World, league_id: str, *, platform: str = "sleeper", recap: bool = True) -> None:
    made.reads[league_id] = Read(matchup())
    made.store.add(1, device("phone1"))
    made.store.watch(1, League(platform, league_id, "someone", kickoff=False, recap=recap))


def test_one_message_once_and_not_again_after_a_restart(store: PushStore) -> None:
    made = world(store)
    made.run_to(EVENING + timedelta(minutes=30))
    made.restart()
    made.run_to(EVENING + timedelta(minutes=50))
    assert made.bodies == ["You won, 118.4 to 101.2."]
    assert made.sent[0]["title"] == "Your final score"
    assert made.sent[0]["url"].startswith("/app/league/#week")


def test_the_switch_off_reads_and_says_nothing(store: PushStore) -> None:
    made = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), EVENING)
    watch(made, "1", recap=False)
    made.run_to(EVENING + timedelta(minutes=30))
    assert (made.sent, made.asked) == ([], 0)


def test_two_leagues_are_one_message_with_the_tally(store: PushStore) -> None:
    made = world(store)
    watch(made, "2")
    made.reads["2"] = Read(matchup(90.0, 101.5))
    made.run_to(EVENING + timedelta(minutes=30))
    assert len(made.sent) == 1
    assert made.sent[0]["title"] == "1 win, 1 loss"
    assert made.bodies[0].count("\n") == 1


def test_one_league_waits_a_while_for_the_other(store: PushStore) -> None:
    made = world(store, BUF=SUNDAY, MIA=SUNDAY, KC=at("2027-10-03", "20:20"))
    watch(made, "2")
    still = matchup()
    made.reads["2"] = Read(replace(still, players={**still.players, "B": player("B", "KC", 8.0)}))
    made.run_to(at("2027-10-03", "18:00"))
    assert made.sent == []
    made.run_to(at("2027-10-03", "19:45"))
    assert made.bodies == [made.bodies[0]]
    assert "You won" in made.bodies[0]


def test_late_at_night_it_waits_for_the_morning(store: PushStore) -> None:
    night = at("2027-10-04", "23:50")  # Monday's game is long over
    made = world(store, at("2027-10-05", "00:40"), BUF=SUNDAY, MIA=MONDAY_NIGHT)
    assert night < made.now
    made.run_to(at("2027-10-05", "01:00"))
    assert made.sent == []
    made.reads["1"] = Read(failed=True)  # the site has moved on to the next week
    made.now = at("2027-10-05", "08:00")
    made.run_to(at("2027-10-05", "08:10"))
    assert made.bodies == ["You won, 118.4 to 101.2."]


def test_an_old_espn_read_is_never_sent(store: PushStore) -> None:
    made = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), EVENING)
    watch(made, "7", platform="espn")
    made.reads["7"] = Read(replace(matchup(), scored_at=SUNDAY + timedelta(hours=1)))
    made.run_to(EVENING + timedelta(minutes=30))
    assert made.sent == []
    made.reads["7"] = Read(replace(matchup(), scored_at=EVENING + timedelta(minutes=30)))
    made.run_to(EVENING + timedelta(minutes=50))
    assert len(made.sent) == 1


def test_an_espn_league_read_again_only_next_morning_still_gets_its_score(
    store: PushStore,
) -> None:
    """The extension's computer slept through the night: the looks go on past the window."""
    made = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), EVENING)
    watch(made, "7", platform="espn")
    made.reads["7"] = Read(replace(matchup(), scored_at=SUNDAY + timedelta(hours=1)))
    made.run_to(EVENING + timedelta(hours=2))
    morning = at("2027-10-04", "09:30")
    made.now = morning
    made.reads["7"] = Read(replace(matchup(), scored_at=morning))
    made.run_to(morning + timedelta(minutes=20))
    assert len(made.sent) == 1


def test_a_message_no_phone_got_is_tried_again(store: PushStore) -> None:
    made = world(store)
    made.outcome = Delivery.FAILED
    made.run_to(EVENING + timedelta(minutes=5))
    made.outcome = Delivery.SENT
    made.run_to(EVENING + timedelta(minutes=15))
    assert len(made.sent) == 1


def test_a_two_week_matchup_adds_the_first_week(store: PushStore) -> None:
    made = world(store)
    made.reads["1"] = Read(matchup(62.3, 50.0, long_matchup=True, first_of_two=True))
    made.run_to(EVENING + timedelta(minutes=10))
    assert made.bodies == ["You lead by 12.3 after the first week."]
    later = timedelta(days=7)
    second = slate(BUF=SUNDAY + later, MIA=SUNDAY + later)
    made.schedule = replace(second, week=5)
    after = matchup(40.0, 60.0, long_matchup=True, first_of_two=False, week=5)
    made.reads["1"] = Read(replace(after, playoffs=Playoffs("final", "in", True)))
    made.now = EVENING + later
    made.run_to(EVENING + later + timedelta(minutes=10))
    assert made.bodies[1] == "You lost by 7.7, 102.3 to 110.0."


def test_the_week_played_comes_from_the_schedule_once_it_has_moved_on(store: PushStore) -> None:
    made = world(store)
    next_week = slate(BUF=SUNDAY + timedelta(days=7))
    made.schedule = replace(next_week, week=5)
    games = WeekLines({t: Game(None, None, True, SUNDAY) for t in ("BUF", "MIA")}, EVENING)

    async def lines_week(season: int, number: int) -> WeekLines | None:
        assert (season, number) == (2027, 4)
        return games

    made.loop.lines.week = lines_week  # type: ignore[assignment,method-assign]
    made.run_to(EVENING + timedelta(minutes=10))
    assert made.bodies == ["You won, 118.4 to 101.2."]


def test_the_seasons_last_week_still_gets_its_score(store: PushStore) -> None:
    """Once its last game has kicked off the schedule has no week still to start."""
    made = world(store)
    made.schedule, made.done = None, Slate(2027, 19, {})
    final = matchup(week=18)
    made.reads["1"] = Read(replace(final, playoffs=Playoffs("final", "in", True)))
    games = WeekLines({t: Game(None, None, True, SUNDAY) for t in ("BUF", "MIA")}, EVENING)

    async def lines_week(season: int, number: int) -> WeekLines | None:
        assert (season, number) == (2027, 18)
        return games

    made.loop.lines.week = lines_week  # type: ignore[assignment,method-assign]
    made.run_to(EVENING + timedelta(minutes=10))
    assert made.bodies == ["You won, 118.4 to 101.2. You won the title!"]


def test_long_after_the_season_nothing_is_read(store: PushStore) -> None:
    made = world(store)
    made.schedule = None
    made.run_to(EVENING + timedelta(minutes=10))
    assert (made.sent, made.asked) == ([], 0)


def test_the_memory_goes_with_the_account_and_with_the_switch(store: PushStore) -> None:
    made = world(store)
    made.run_to(EVENING + timedelta(minutes=10))
    assert store.final_memory(1) is not None
    store.set_kind(1, "recap", False)
    made.run_to(EVENING + timedelta(minutes=20))
    assert store.final_memory(1) is None
    store.keep_final_memory(1, {"told": {}})
    store.delete_account(1)
    assert store.final_memory(1) is None
    asyncio.run(made.loop.tick())


def test_a_league_no_longer_followed_is_forgotten(store: PushStore) -> None:
    made = world(store)
    made.run_to(EVENING + timedelta(minutes=10))
    kept = store.final_memory(1)
    assert isinstance(kept, dict)
    store.keep_final_memory(1, {**kept, "told": {**kept["told"], "gone": 202701}})
    made.run_to(EVENING + timedelta(minutes=20))
    after = store.final_memory(1)
    assert isinstance(after, dict)
    assert after["told"] == kept["told"]
