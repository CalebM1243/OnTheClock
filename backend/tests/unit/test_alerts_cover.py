"""A spot nobody on the bench can fill names the free player the Waivers tab lists for it
(issue #943): in the kickoff alert and the Saturday message, from the Waivers answer read
only when such a spot exists."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from ontheclock.alerts_push.cover import cover_for, fits
from ontheclock.alerts_push.loop import Read, WaiverRead
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.sealing import DataKey
from ontheclock.waivers.addable import Add
from tests.unit.test_alerts_loop import a_out, at, player, slate, week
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
    assert world.bodies == [f"{STUCK}: Player N is free."]


def test_waiver_messages_off_still_names_him(store: PushStore) -> None:
    world = lonely(store, WaiverRead(tab(Add.NOW)), waivers=False)
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}: Player N is free."]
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
    assert f"{STUCK}: Player N is free." in world.bodies[0]


def test_saturday_stays_silent_for_a_lonely_spot_with_nobody_to_name(store: PushStore) -> None:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(LONELY, ["A"])))
    world.waivers["1"] = WaiverRead(tab(Add.CLAIM))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []
