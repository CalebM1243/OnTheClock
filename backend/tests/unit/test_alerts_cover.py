"""A spot nobody on the bench can fill names the free player the Waivers tab lists for it
(issue #943): in the kickoff alert and the Saturday message, from the Waivers answer read
only when such a spot exists."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.alerts_push.cover import cover_for, fits
from ontheclock.alerts_push.loop import Read, WaiverRead
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.api.waivers import WaiverMove
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add
from tests.unit.test_alerts_loop import a_out, at, device, player, slate, week
from tests.unit.test_alerts_saturday import SATURDAY
from tests.unit.test_alerts_sunday import Sunday, tab

EARLY = at("2027-10-03", "13:00")
LATE = at("2027-10-03", "16:25")
LONELY = [player("A", "BUF", 12.0, "IR")]
STUCK = "Player A is on IR. No one on your bench can fill in"


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def lonely(store: PushStore, answer: WaiverRead | None, *, waivers: bool = False) -> Sunday:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week(LONELY, ["A"])))
    store.watch(1, League("sleeper", "1", "someone", waivers=waivers))
    if answer is not None:
        world.waivers["1"] = answer
    return world


@pytest.mark.parametrize(
    ("slot", "position", "expected"),
    [
        ("QB", "QB", True),
        ("QB", "RB", False),
        ("FLEX", "RB", True),
        ("FLEX", "WR", True),
        ("FLEX", "TE", True),
        ("FLEX", "QB", False),
        ("SUPER_FLEX", "QB", True),
        ("SUPER_FLEX", "TE", True),
        ("REC_FLEX", "RB", False),
        ("K", "K", True),
        ("DEF", "K", False),
        ("RB", None, False),
        ("NOT_A_SLOT", "RB", False),
    ],
)
def test_which_players_fit_which_slot(slot: str, position: str | None, expected: bool) -> None:
    assert fits(slot, position) is expected


def test_the_cover_is_the_first_listed_move_that_fits_and_can_be_added_now() -> None:
    now = tab(Add.NOW)
    assert cover_for("RB", now) == now.moves[0]
    assert cover_for("QB", now) is None
    assert cover_for("RB", None) is None
    for state in (Add.CLAIM, Add.NO, Add.UNKNOWN):
        assert cover_for("RB", tab(state)) is None
    assert cover_for("RB", tab(started=True)) is None  # his game has started


def test_the_kickoff_alert_names_the_free_player(store: PushStore) -> None:
    world = lonely(store, WaiverRead(tab(Add.NOW)))
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Player N."]


def test_waiver_messages_off_still_names_him(store: PushStore) -> None:
    world = lonely(store, WaiverRead(tab(Add.NOW)), waivers=False)
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Player N."]
    assert world.waivers_asked == ["1"]


@pytest.mark.parametrize(
    "answer",
    [WaiverRead(tab(Add.CLAIM)), WaiverRead(tab(Add.NO)), WaiverRead(tab(started=True))],
    ids=["claim only", "not today", "game started"],
)
def test_a_pickup_that_cant_be_added_now_is_not_named(store: PushStore, answer: WaiverRead) -> None:
    world = lonely(store, answer)
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}."]


def test_his_game_already_started_means_he_is_not_named(store: PushStore) -> None:
    # The hole's player plays at 4:25; the free player (Buffalo) has played at one.
    squad = [player("A", "MIA", 12.0, "IR")]
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY + timedelta(hours=1))
    world.watch("1", Read(week(squad, ["A"])))
    world.waivers["1"] = WaiverRead(tab(Add.NOW))
    world.run_to(LATE)
    assert world.bodies == ["Player A is on IR. No one on your bench can fill in."]


@pytest.mark.parametrize("answer", [WaiverRead(failed=True), WaiverRead()], ids=["down", "gone"])
def test_a_waiver_read_that_is_down_leaves_today_s_line(
    store: PushStore, answer: WaiverRead
) -> None:
    world = lonely(store, answer)
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}."]


def test_a_read_that_raises_leaves_today_s_line(store: PushStore) -> None:
    world = lonely(store, None)

    async def broken(*_: object) -> WaiverRead:
        raise RuntimeError("down")

    world.loop.waiver_readers = {"sleeper": broken}
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}."]


def test_no_waiver_read_when_every_spot_has_a_fix(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.waivers["1"] = WaiverRead(tab(Add.NOW))
    world.run_to(EARLY)
    assert world.bodies == ["Player A is out. Start Player B (+8.4)."]
    assert world.waivers_asked == []


def test_no_waiver_read_when_the_lineup_is_fine(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week([player("A", "BUF", 12.0)], ["A"])))
    world.waivers["1"] = WaiverRead(tab(Add.NOW))
    world.run_to(EARLY)
    assert world.waivers_asked == []


def test_saturday_sends_for_a_spot_with_a_free_player(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(LONELY, ["A"])))
    world.waivers["1"] = WaiverRead(tab(Add.NOW))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert len(world.sent) == 1
    assert f"{STUCK}. Add free agent Player N." in world.bodies[0]


def test_saturday_stays_silent_for_a_lonely_spot_with_nobody_to_name(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(LONELY, ["A"])))
    world.waivers["1"] = WaiverRead(tab(Add.CLAIM))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


# ---------------------------------------------------- who is named (review of PR 959)


def _answer(moves: list[WaiverMove]) -> WaiverRead:
    return WaiverRead(tab(Add.NOW).model_copy(update={"moves": moves}))


def _mv(
    name: str,
    team: str = "BUF",
    projected: float = 12.0,
    counted: float | None = None,
    addable: str = "now",
) -> WaiverMove:
    base = tab(Add.NOW).moves[0]
    add = base.add.model_copy(
        update={
            "player_id": name,
            "name": name,
            "team": team,
            "projected": projected,
            "counted": counted,
        }
    )
    return base.model_copy(update={"add": add, "addable": addable})


def test_a_pickup_who_scores_nothing_this_week_is_passed_over(store: PushStore) -> None:
    out = _mv("Hurt", projected=0.0)
    world = lonely(store, _answer([out, _mv("Healthy")]))
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Healthy."]


def test_only_zero_pickups_means_nobody_is_named(store: PushStore) -> None:
    world = lonely(store, _answer([_mv("Hurt", projected=0.0), _mv("Bye", counted=0.0)]))
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}."]


def test_what_counts_this_week_beats_the_projection(store: PushStore) -> None:
    # A Questionable man counted for 0 while his projection is 9: passed over.
    world = lonely(store, _answer([_mv("Doubt", projected=9.0, counted=0.0), _mv("Fine")]))
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Fine."]


def test_saturday_passes_over_a_bye_and_an_out_player(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(LONELY, ["A"])))
    moves = [_mv("Bye", team="NYJ"), _mv("Hurt", projected=0.0), _mv("Plays")]
    world.waivers["1"] = _answer(moves)
    world.run_to(SATURDAY + timedelta(hours=3))
    assert f"{STUCK}. Add free agent Plays." in world.bodies[0]


def test_saturday_names_nobody_whose_team_has_no_game(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(LONELY, ["A"])))
    world.waivers["1"] = _answer([_mv("Bye", team="NYJ")])
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


def _two_spots(store: PushStore, moves: list[WaiverMove]) -> Sunday:
    squad = [player("A", "BUF", 12.0, "IR"), player("B", "BUF", 12.0, "IR")]
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week(squad, ["A", "B"])))
    world.waivers["1"] = _answer(moves)
    return world


def test_each_open_spot_gets_the_next_listed_player(store: PushStore) -> None:
    world = _two_spots(store, [_mv("One"), _mv("Two")])
    world.run_to(EARLY)
    [body] = world.bodies
    assert "Player A is on IR. No one on your bench can fill in. Add free agent One." in body
    assert "Player B is on IR. No one on your bench can fill in. Add free agent Two." in body


def test_with_one_listed_the_second_spot_is_not_filled_twice(store: PushStore) -> None:
    world = _two_spots(store, [_mv("One")])
    world.run_to(EARLY)
    [body] = world.bodies
    assert body.count("Add free agent One.") == 1
    assert body.endswith("Player B is on IR. No one on your bench can fill in.")


def test_the_message_skips_a_claim_and_looks_further(store: PushStore) -> None:
    world = lonely(store, _answer([_mv("Claim", addable="claim"), _mv("Now")]))
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Now."]


class _Held:
    """Two leagues whose Waivers reads are slow: an account's reads share one limit."""

    def __init__(self) -> None:
        self.asked = 0

    async def read(self, *_: object) -> WaiverRead:
        import asyncio

        self.asked += 1
        await asyncio.sleep(5)
        return _answer([_mv("Never")])


def test_slow_reads_share_one_limit_and_the_messages_still_go(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.alerts_push import loop as alert_loop

    monkeypatch.setattr(alert_loop, "PICKUP_SECONDS", 0.2)
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    for league in ("1", "2", "3"):
        world.watch(league, Read(week(LONELY, ["A"])))
    held = _Held()
    world.loop.waiver_readers = {"sleeper": held.read}
    import time

    began = time.monotonic()
    world.run_to(EARLY)
    assert time.monotonic() - began < 3  # three leagues, 0.2 s in all, not 5 s each
    assert held.asked == 1  # the first used the limit; the rest were not read
    assert len(world.bodies) == 1  # one notification for the account...
    assert world.bodies[0].count("No one on your bench can fill in.") >= 1  # ...today's lines


# ------------------------------------------------ the reads happen only when they should


def test_a_later_check_reads_again_after_a_slow_one_used_the_limit(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit is per check: a slow first check must not silence the account for good."""
    import asyncio

    from ontheclock.alerts_push import loop as alert_loop

    monkeypatch.setattr(alert_loop, "PICKUP_SECONDS", 0.2)
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week(LONELY, ["A"])))  # locks at EARLY
    world.watch("2", Read(week([player("A", "MIA", 12.0, "IR")], ["A"])))  # locks at LATE
    calls: list[str] = []

    async def read(_account: int, league: League, _slate: object) -> WaiverRead:
        calls.append(league.league_id)
        if len(calls) == 1:
            await asyncio.sleep(5)  # the first check uses up the limit
        return _answer([_mv("Now", team="MIA")])

    world.loop.waiver_readers = {"sleeper": read}
    world.run_to(LATE)
    assert calls == ["1", "2"]
    assert any(
        "Player A is on IR. No one on your bench can fill in. Add free agent Now." in b
        for b in world.bodies
    )


def test_waivers_are_not_read_for_a_spot_that_locks_at_a_later_kickoff(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week([player("A", "MIA", 12.0, "IR")], ["A"])))
    world.waivers["1"] = _answer([_mv("Now")])
    world.run_to(EARLY)  # only Buffalo's kickoff is due; his spot locks at 4:25
    assert world.waivers_asked == []


def test_stuck_alert_due_only_when_an_alert_can_still_be_sent() -> None:
    from ontheclock.alerts_push.decide import MAX_ALERTS, stuck_alert_due
    from ontheclock.alerts_push.store import Told
    from ontheclock.lineups.advice import advise

    kickoffs = slate(BUF=EARLY, MIA=LATE).kickoffs
    mine = week(LONELY, ["A"])
    advice = advise(mine)
    assert stuck_alert_due(mine, advice, kickoffs, EARLY, Told()) is True
    assert stuck_alert_due(mine, advice, kickoffs, EARLY, Told(MAX_ALERTS)) is True  # ruled out
    assert stuck_alert_due(mine, advice, kickoffs, EARLY, Told(MAX_ALERTS + 1)) is False
    assert stuck_alert_due(mine, advice, kickoffs, LATE, Told()) is False  # another kickoff
    named = Told(1, frozenset({"A"}))
    assert stuck_alert_due(mine, advice, kickoffs, EARLY, named) is False  # already told
    gone = week(LONELY, ["A"], out=True)  # knocked out: nothing to alert
    assert stuck_alert_due(gone, advise(gone), kickoffs, EARLY, Told()) is False


# ------------------------------------------- an empty spot (issue #969): once, at the first kickoff


def _empty_world(store: PushStore, answer: WaiverRead | None) -> Sunday:
    """One league whose RB spot is empty and nobody on the bench can fill it."""
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week([player("B", "MIA", 8.0, "Out")], ["EMPTY"])))
    if answer is not None:
        world.waivers["1"] = answer
    return world


def test_an_empty_spot_is_told_once_at_the_first_kickoff(store: PushStore) -> None:
    world = _empty_world(store, _answer([_mv("Now", team="MIA")]))
    world.run_to(LATE)
    spot = "Your RB spot is empty. No one on your bench can fill in. Add free agent Now."
    assert [b for b in world.bodies if spot in b] == [spot] or any(spot in b for b in world.bodies)
    assert sum(spot in b for b in world.bodies) == 1  # not again at the 4:25 kickoff
    assert world.waivers_asked.count("1") == 1  # and no read for it then


@pytest.mark.parametrize(
    "moves",
    [
        [],
        [_mv("Claim", team="MIA", addable="claim")],
        [_mv("Played", team="MIA").model_copy(update={"from_next_week": True})],
        [_mv("Bye", team="NYJ")],
        [_mv("Zero", team="MIA", projected=0.0)],
    ],
    ids=["none listed", "claim only", "game started", "bye", "scores nothing"],
)
def test_nothing_legal_to_name_means_no_alert_for_it(
    store: PushStore, moves: list[WaiverMove]
) -> None:
    world = _empty_world(store, _answer(moves))
    world.run_to(LATE)
    assert not any("spot is empty" in b for b in world.bodies)


def test_a_failed_read_leaves_an_empty_spot_quiet(store: PushStore) -> None:
    world = _empty_world(store, WaiverRead(failed=True))
    world.run_to(LATE)
    assert world.bodies == []


def test_a_bench_player_who_can_fill_it_is_alerted_as_before(store: PushStore) -> None:
    squad = [player("B", "MIA", 8.4)]
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week(squad, ["EMPTY"])))
    world.waivers["1"] = _answer([_mv("Now", team="MIA")])
    world.run_to(LATE)
    assert any("Your RB spot is empty. Start Player B" in b for b in world.bodies)
    assert world.waivers_asked == []


def test_no_read_when_no_spot_is_empty_or_it_is_not_the_first_kickoff(store: PushStore) -> None:
    world = _empty_world(store, _answer([_mv("Now", team="MIA")]))
    # Start after the first kickoff has passed: the later one never tells an empty spot.
    world.now = EARLY + timedelta(minutes=5)
    world.run_to(LATE)
    assert world.waivers_asked == []
    assert not any("spot is empty" in b for b in world.bodies)


def test_an_empty_spot_is_told_in_an_espn_league_too(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.reads["9"] = Read(week([player("B", "MIA", 8.0, "Out")], ["EMPTY"]))
    world.store.add(1, device("phone1"))
    world.store.watch(1, League("espn", "9", ""))
    asked: list[str] = []

    async def read(_account: int, league: League, _slate: object) -> WaiverRead:
        asked.append(league.platform)
        return _answer([_mv("Now", team="MIA")])

    world.loop.waiver_readers = {"espn": read}
    world.run_to(LATE)
    assert asked == ["espn"]
    assert (
        sum(
            "Your RB spot is empty. No one on your bench can fill in. Add free agent Now." in b
            for b in world.bodies
        )
        == 1
    )


def _with_thursday(store: PushStore, start: datetime) -> Sunday:
    from tests.unit.test_alerts_loop import THURSDAY

    world = Sunday(store, slate(CHI=THURSDAY, BUF=EARLY, MIA=LATE), start)
    world.watch("1", Read(week([player("B", "MIA", 8.0, "Out")], ["EMPTY"])))
    world.waivers["1"] = _answer([_mv("Now", team="MIA")])
    return world


def test_an_empty_spot_is_not_told_for_a_thursday_game(store: PushStore) -> None:
    from tests.unit.test_alerts_loop import THURSDAY

    world = _with_thursday(store, THURSDAY - timedelta(minutes=70))
    world.run_to(THURSDAY + timedelta(hours=1))
    assert world.bodies == []  # not told before Thursday night's game
    assert world.waivers_asked == []


def test_a_spot_emptied_after_thursday_is_told_on_sunday(store: PushStore) -> None:
    world = _with_thursday(store, EARLY - timedelta(minutes=60))
    world.run_to(LATE)
    spot = "Your RB spot is empty. No one on your bench can fill in. Add free agent Now."
    assert sum(spot in b for b in world.bodies) == 1


def test_two_empty_spots_of_one_kind_are_both_told(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=60))
    world.watch("1", Read(week([player("B", "MIA", 8.0, "Out")], ["EMPTY", "EMPTY"])))
    world.waivers["1"] = _answer([_mv("One", team="MIA"), _mv("Two", team="MIA")])
    world.run_to(LATE)
    text = " ".join(world.bodies)
    assert "Add free agent One." in text
    assert "Add free agent Two." in text


def test_a_late_out_with_a_free_player_gets_the_third_message() -> None:
    from ontheclock.alerts_push.decide import alert_for
    from ontheclock.alerts_push.store import Told
    from ontheclock.lineups.advice import advise

    kickoffs = slate(BUF=EARLY, MIA=LATE).kickoffs
    mine = week(LONELY, ["A"])
    pickups = _answer([_mv("Now", team="BUF")]).advice
    alert = alert_for(mine, advise(mine), kickoffs, EARLY, 40.0, Told(2), pickups=pickups)
    assert alert is not None
    assert alert.lines[0].startswith(STUCK)
    assert "Now" in alert.lines[0]
    assert alert.told.count == 3


def test_after_both_alerts_a_late_out_nobody_can_replace_is_looked_up_twice(
    store: PushStore,
) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=EARLY), EARLY - timedelta(minutes=80))
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("B", "MIA", 8.4),
        player("C", "BUF", 11.0),
        player("D", "MIA", 7.0),
        player("E", "BUF", 10.0),
    ]
    world.watch("1", Read(week(list(squad), ["A", "C", "E"])))
    world.waivers["1"] = WaiverRead(tab(Add.CLAIM))
    world.run_to(world.now)
    squad[2] = replace(squad[2], injury="Out")
    world.reads["1"] = Read(week(list(squad), ["A", "C", "E"]))
    world.run_to(world.now)
    assert len(world.sent) == 2
    before = len(world.waivers_asked)
    squad[4] = replace(squad[4], injury="Out")
    world.reads["1"] = Read(week(list(squad), ["A", "C", "E"]))
    world.run_to(EARLY)
    assert len(world.sent) == 2
    assert len(world.waivers_asked) == before + 2


def test_a_second_late_out_is_looked_up_after_the_first_used_the_reads(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=EARLY), EARLY - timedelta(minutes=80))
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("B", "MIA", 8.4),
        player("C", "BUF", 11.0),
        player("D", "MIA", 7.0),
        player("E", "BUF", 10.0),
        player("G", "BUF", 9.0),
    ]
    world.watch("1", Read(week(list(squad), ["A", "C", "E", "G"])))
    world.waivers["1"] = WaiverRead(tab(Add.CLAIM))
    world.run_to(world.now)
    squad[2] = replace(squad[2], injury="Out")
    world.reads["1"] = Read(week(list(squad), ["A", "C", "E", "G"]))
    world.run_to(world.now)
    assert len(world.sent) == 2
    squad[4] = replace(squad[4], injury="Out")  # nobody for him
    world.reads["1"] = Read(week(list(squad), ["A", "C", "E", "G"]))
    world.run_to(EARLY - timedelta(minutes=40))
    before = len(world.waivers_asked)
    squad[5] = replace(squad[5], injury="Out")  # and now a free player
    world.reads["1"] = Read(week(list(squad), ["A", "C", "E", "G"]))
    world.waivers["1"] = _answer([_mv("One", team="BUF"), _mv("Two", team="BUF")])
    world.run_to(EARLY)
    assert len(world.waivers_asked) == before + 1
    assert len(world.sent) == 3
    assert "Add free agent" in world.bodies[2]


# ------------------ a starter on a bye nobody can cover: told like an empty spot, once and early


def _bye_world(store: PushStore, answer: WaiverRead, **teams: datetime) -> Sunday:
    """A starter whose team has no game, and nobody on the bench who can fill in."""
    games = slate(BUF=EARLY, MIA=LATE, **teams)
    world = Sunday(store, games, EARLY - timedelta(minutes=60))
    world.watch("1", Read(week([player("A", "KC", 0.0)], ["A"])))
    world.waivers["1"] = answer
    return world


WHOLE_WEEK = {f"T{i}": LATE for i in range(24)}
ON_BYE = "Player A is on a bye. No one on your bench can fill in. Add free agent Now."


def test_a_bye_nobody_covers_is_told_once_at_the_first_kickoff(store: PushStore) -> None:
    world = _bye_world(store, _answer([_mv("Now", team="MIA")]), **WHOLE_WEEK)
    world.run_to(EARLY)
    assert world.bodies == [ON_BYE]
    world.run_to(LATE)
    assert world.bodies == [ON_BYE]  # not again at the 4:25 kickoff
    assert world.waivers_asked == ["1"]


def test_a_bye_with_nobody_free_to_name_says_nothing(store: PushStore) -> None:
    world = _bye_world(store, _answer([_mv("Claim", team="MIA", addable="claim")]), **WHOLE_WEEK)
    world.run_to(LATE)
    assert world.bodies == []


def test_a_short_schedule_is_not_taken_for_a_bye(store: PushStore) -> None:
    world = _bye_world(store, _answer([_mv("Now", team="MIA")]))
    world.run_to(LATE)
    assert world.bodies == []
    assert world.waivers_asked == []


def test_a_name_that_ends_with_a_full_stop_gets_no_second_one(store: PushStore) -> None:
    world = lonely(store, _answer([_mv("Tyrone Tracy Jr.")]))
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Tyrone Tracy Jr."]


def test_a_starter_without_a_team_nobody_covers_is_told_once(store: PushStore) -> None:
    games = slate(BUF=EARLY, MIA=LATE, **WHOLE_WEEK)
    world = Sunday(store, games, EARLY - timedelta(minutes=60))
    world.watch("1", Read(week([replace(player("A", "KC", 0.0), team=None)], ["A"])))
    world.waivers["1"] = _answer([_mv("Now", team="MIA")])
    world.run_to(LATE)
    assert world.bodies == [
        "Player A has no game this week. No one on your bench can fill in. Add free agent Now."
    ]
