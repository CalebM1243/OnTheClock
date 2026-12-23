"""The Saturday evening lineup message (issue #789): when it goes, what it names, and that
Sunday's alerts are untouched. Clock-driven: nothing really waits."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from ontheclock.alerts_push.decide import saturday_lines
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.sunday import saturday_look
from ontheclock.lineups.advice import advise
from ontheclock.waivers.live import LivePlayer, with_doubt
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    at,
    both_sunday,
    device,
    fine,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)

SATURDAY = at("2027-10-02", "20:00")
TITLE = "Lineup for Sunday"


def swap_squad(gain: float) -> list[LivePlayer]:
    return [player("A", "BUF", 10.0), player("B", "MIA", 10.0 + gain)]


def world_at(store: PushStore, found: Read, *, start=SATURDAY, kickoffs=None) -> World:  # type: ignore[no-untyped-def]  # noqa: F811
    world = World(store, kickoffs or both_sunday(), start - timedelta(minutes=30))
    world.watch("1", found)
    return world


@pytest.mark.parametrize(("gain", "sent"), [(0.99, 0), (1.0, 1)])
def test_a_point_is_sent_on_saturday_at_8_pm_and_less_is_not(
    store: PushStore,  # noqa: F811
    gain: float,
    sent: int,
) -> None:
    world = world_at(store, Read(week(swap_squad(gain), ["A"])))
    world.run_to(SATURDAY - timedelta(minutes=5))
    assert world.sent == []
    world.run_to(SATURDAY + timedelta(hours=2))
    assert len(world.sent) == sent
    if sent:
        assert world.sent[0]["title"] == TITLE
        assert world.bodies == ["Start Player B over Player A (+1.0)."]


def test_one_message_a_week_with_holes_and_swaps(store: PushStore) -> None:  # noqa: F811
    squad = [*a_out(), player("C", "BUF", 2.0), player("D", "MIA", 6.0)]
    world = world_at(store, Read(week(squad, ["A", "C"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert len(world.sent) == 1
    assert world.bodies[0].splitlines()[0] == "Player A is out. Start Player B (+8.4)."
    assert "Start Player D over Player C" in world.bodies[0]


def test_nothing_to_change_means_no_message(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(week(fine(), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


def test_a_hole_nobody_can_fill_is_named_only_beside_something_to_do(
    store: PushStore,  # noqa: F811
) -> None:
    lonely = [player("A", "BUF", 12.0, "Out")]
    world = world_at(store, Read(week(lonely, ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("E", "MIA", 9.0, "Out"),
        player("B", "MIA", 7.0),
    ]
    both = World(store, both_sunday(), SATURDAY - timedelta(minutes=30))
    both.watch("2", Read(week(squad, ["A", "E"])))
    both.run_to(SATURDAY + timedelta(hours=3))
    assert len(both.sent) == 1
    assert "No one on your bench can fill in" in both.bodies[0]
    assert "Start Player B" in both.bodies[0]


def test_the_change_made_afterwards_gets_no_alert_on_sunday(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert len(world.sent) == 1
    world.reads["1"] = Read(week(swap_squad(3.0), ["B"]))  # he made the change
    world.now = SUNDAY - timedelta(minutes=90)
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_the_change_not_made_still_gets_todays_alert_at_its_kickoff(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_at(store, Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert [s["title"] for s in world.sent] == [TITLE]
    world.now = SUNDAY - timedelta(minutes=90)
    world.run_to(SUNDAY)
    assert [s["title"] for s in world.sent] == [TITLE, "Kickoff in 45 min"]
    assert world.bodies[0] == world.bodies[1]


def test_a_questionable_starter_counts_at_63_percent_until_the_inactives_are_out() -> None:
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs

    def lines(read_at: datetime) -> list[str]:
        squad = [player("A", "BUF", 12.0, "Questionable"), player("B", "MIA", 10.0)]
        marked = [with_doubt(p, SUNDAY, read_at) for p in squad]
        found = week(marked, ["A"])
        return saturday_lines(found, advise(found), kickoffs)

    assert lines(SATURDAY) == ["Start Player B over Player A (+2.4)."]
    assert lines(SUNDAY - timedelta(minutes=30)) == []  # inactives out: Sleeper's number


def test_a_restart_in_the_window_sends_one_message(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY + timedelta(minutes=10))
    world.restart()
    world.run_to(SATURDAY + timedelta(minutes=30))
    assert len(world.sent) == 1


def test_sleeper_down_for_a_check_is_sent_at_the_next(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(failed=True))
    world.run_to(SATURDAY + timedelta(minutes=5))
    assert world.sent == []
    world.reads["1"] = Read(week(swap_squad(3.0), ["A"]))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert len(world.sent) == 1


def test_sleeper_down_until_8_30_sends_nothing_and_says_nothing(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(failed=True))
    world.run_to(SATURDAY + timedelta(hours=1))
    world.reads["1"] = Read(week(swap_squad(3.0), ["A"]))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


def test_a_saturday_game_and_the_message_in_the_same_check_name_a_change_once(
    store: PushStore,  # noqa: F811
) -> None:
    night = at("2027-10-02", "20:15")
    squad = [player("A", "BUF", 12.0, "Out"), player("B", "MIA", 8.4)]
    world = World(store, slate(BUF=night, MIA=SUNDAY), SATURDAY)
    world.watch("1", Read(week(squad, ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.bodies == ["Player A is out. Start Player B (+8.4)."]
    assert [s["title"] for s in world.sent] == ["Kickoff in 15 min"]


def test_a_saturday_game_alert_sent_before_the_window_does_not_stop_the_message(
    store: PushStore,  # noqa: F811
) -> None:
    night = at("2027-10-02", "20:15")
    squad = [player("A", "BUF", 12.0, "Out"), player("B", "MIA", 8.4)]
    world = World(store, slate(BUF=night, MIA=SUNDAY), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(squad, ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert [s["title"] for s in world.sent] == ["Kickoff in 45 min", TITLE]


def test_a_week_with_nothing_on_sunday_has_no_message(store: PushStore) -> None:  # noqa: F811
    world = world_at(
        store,
        Read(week(swap_squad(3.0), ["A"])),
        kickoffs=slate(BUF=at("2027-10-04", "20:15"), MIA=at("2027-10-04", "20:15")),
    )
    world.run_to(SATURDAY + timedelta(hours=2))
    assert world.sent == []


def test_the_weekend_the_clocks_change_is_still_8_pm_on_the_wall(store: PushStore) -> None:  # noqa: F811
    saturday = at("2027-11-06", "20:00")
    sunday = at("2027-11-07", "13:00")
    world = World(store, slate(BUF=sunday, MIA=sunday), saturday - timedelta(minutes=30))
    world.watch("1", Read(week(swap_squad(3.0), ["A"])))
    world.run_to(saturday - timedelta(minutes=5))
    assert world.sent == []
    world.run_to(saturday + timedelta(hours=3))
    assert len(world.sent) == 1


def test_espn_fresh_old_and_no_read(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SATURDAY - timedelta(minutes=30))
    store.add(1, device("p"))
    note = "As of your ESPN visit Sat 6:10 PM."
    world.reads["f"] = Read(week(swap_squad(3.0), ["A"]), note=note)
    world.reads["o"] = Read(week(swap_squad(3.0), ["A"]))
    world.reads["n"] = Read(missing=True)
    for name in "fon":
        store.watch(1, League("espn", name, "someone"))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert len(world.sent) == 1
    # Two leagues on: each one's lines sit under its own name (#818), the note with its league.
    assert world.bodies[0].count(note) == 1
    assert world.bodies[0].count("Start Player B over Player A") == 2
    assert "mine 1:\nStart Player B over Player A (+3.0).\n" in world.bodies[0]


def test_a_league_not_ticked_gets_nothing_and_waiver_alerts_are_unchanged(
    store: PushStore,  # noqa: F811
) -> None:
    world = World(store, both_sunday(), SATURDAY - timedelta(minutes=30))
    world.reads["1"] = Read(week(swap_squad(3.0), ["A"]))
    store.add(1, device("p"))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


def test_a_guillotine_team_that_is_out_gets_nothing(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(week(swap_squad(3.0), ["A"], out=True)))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


def test_two_leagues_share_one_notification(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(week(swap_squad(3.0), ["A"])))
    world.watch("2", Read(week(a_out(), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert len(world.sent) == 1
    assert "Player A is out" in world.bodies[0]
    assert "Start Player B over Player A" in world.bodies[0]


def test_a_push_that_reached_no_phone_is_tried_again(store: PushStore) -> None:  # noqa: F811
    from ontheclock.alerts_push.webpush import Delivery

    world = world_at(store, Read(week(swap_squad(3.0), ["A"])))
    world.outcome = Delivery.FAILED
    world.run_to(SATURDAY + timedelta(minutes=10))
    assert world.sent == []
    world.outcome = Delivery.SENT
    world.run_to(SATURDAY + timedelta(hours=3))
    assert len(world.sent) == 1


def test_the_window_is_saturday_8_to_8_30_pm_eastern_with_a_sunday_game_ahead() -> None:
    sun = slate(BUF=SUNDAY, MIA=SUNDAY)
    assert saturday_look(sun, at("2027-10-02", "19:59")) is None
    assert saturday_look(sun, at("2027-10-02", "20:00")) is not None
    assert saturday_look(sun, at("2027-10-02", "20:30")) is not None
    assert saturday_look(sun, at("2027-10-02", "20:31")) is None
    assert saturday_look(sun, at("2027-10-01", "20:00")) is None  # a Friday
    assert saturday_look(sun, SUNDAY - timedelta(hours=3)) is None


def test_the_check_reads_each_league_once_and_the_message_uses_that_read(
    store: PushStore,  # noqa: F811
) -> None:
    world = World(store, both_sunday(), SATURDAY)
    world.watch("1", Read(week(swap_squad(3.0), ["A"])))
    world.watch("2", Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY)
    assert world.asked == 2
    assert len(world.sent) == 1


def test_a_hole_nobody_can_fill_does_not_go_out_alone_once_the_kickoff_alert_took_its_line(
    store: PushStore,  # noqa: F811
) -> None:
    night = at("2027-10-02", "20:15")
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("E", "BUF", 9.0, "Out"),
        player("B", "MIA", 8.4),
    ]
    world = World(store, slate(BUF=night, MIA=SUNDAY), SATURDAY)
    world.watch("1", Read(week(squad, ["A", "E"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert [s["title"] for s in world.sent] == ["Kickoff in 15 min"]


def test_a_line_said_for_one_league_does_not_silence_another(
    store: PushStore,  # noqa: F811
) -> None:
    night = at("2027-10-02", "20:15")
    world = World(store, slate(BUF=night, MIA=SUNDAY), SATURDAY)
    world.watch("1", Read(week([player("A", "MIA", 12.0, "Out"), player("B", "MIA", 8.4)], ["A"])))
    world.watch("2", Read(week([player("A", "BUF", 12.0, "Out"), player("B", "MIA", 8.4)], ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert [s["title"] for s in world.sent] == ["Kickoff in 15 min", TITLE]
    line = "Player A is out. Start Player B (+8.4)."
    assert world.bodies[1] == f"Sleeper league 1:\n{line}"


def test_the_message_marks_only_its_own_record(store: PushStore) -> None:  # noqa: F811
    world = world_at(store, Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert len(world.sent) == 1
    league = League("sleeper", "1", "someone")
    first = SUNDAY.timestamp()
    assert store.told(1, league, first + 0.75).count == 1
    for other in (0.0, 0.25, 0.5):  # a Sunday kickoff's own, the late look's, the waiver alert's
        assert store.told(1, league, first + other).count == 0


def test_a_player_whose_saturday_game_has_started_is_not_named(
    store: PushStore,  # noqa: F811
) -> None:
    started = at("2027-10-02", "13:00")
    world = World(store, slate(BUF=started, MIA=SUNDAY), SATURDAY - timedelta(minutes=30))
    world.watch("1", Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=3))
    assert world.sent == []


def test_every_swap_is_named_and_the_message_opens_the_lineup_tab(
    store: PushStore,  # noqa: F811
) -> None:
    squad = [
        player("A", "BUF", 10.0),
        player("C", "BUF", 10.0),
        player("B", "MIA", 13.0),
        player("D", "MIA", 14.0),
    ]
    world = world_at(store, Read(week(squad, ["A", "C"])))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert len(world.sent) == 1
    assert world.bodies[0].count("Start Player") == 2
    assert world.sent[0]["url"] == "/app/league/#lineup/sleeper/1/someone"


def _zero_questionable(cover: float, read_at: datetime = SATURDAY) -> tuple[list[str], int]:
    """ESPN has the Questionable starter at 0, Sleeper 17.9 (issue #924)."""
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs
    star = replace(player("A", "BUF", 0.0, "Questionable"), sleeper_number=17.9)
    squad = [with_doubt(p, SUNDAY, read_at) for p in (star, player("B", "MIA", cover))]
    found = week(squad, ["A"])
    advice = advise(found)
    return saturday_lines(found, advice, kickoffs), len(advice.holes)


def test_a_questionable_starter_at_0_is_worth_his_sleeper_number_at_63_percent() -> None:
    lines, holes = _zero_questionable(12.9)
    assert holes == 1
    # 17.9 x 0.63 = 11.3: the cover adds 1.6, not 12.9.
    assert lines == [
        "Player A is questionable: ESPN projects 0, Sleeper 17.9. Start Player B (+1.6)."
    ]


@pytest.mark.parametrize("cover", [12.2, 5.0, 0.0])
def test_a_cover_that_adds_less_than_a_point_is_not_named(cover: float) -> None:
    lines, _ = _zero_questionable(cover)
    assert lines == []  # Sunday's kickoff alert reads him once the inactives are out


def test_a_questionable_hole_with_no_cover_is_not_called_unfillable() -> None:
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs
    star = replace(player("A", "BUF", 0.0, "Questionable"), sleeper_number=17.9)
    squad = [with_doubt(star, SUNDAY, SATURDAY)]
    found = week(squad, ["A"])
    assert saturday_lines(found, advise(found), kickoffs) == []


def test_the_rain_share_counts_too() -> None:
    """In rain he is worth less, so a cover that doesn't beat 11.3 does beat 11.3 x share."""
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs
    star = replace(player("A", "BUF", 0.0, "Questionable"), sleeper_number=17.9)
    marked = with_doubt(star, SUNDAY, SATURDAY)
    wet = replace(marked, share=marked.share * 0.8, rain=True)  # 17.9 x 0.504 = 9.0
    found = week([wet, player("B", "MIA", 10.5)], ["A"])
    assert saturday_lines(found, advise(found), kickoffs) == [
        "Player A is questionable: ESPN projects 0, Sleeper 17.9. Start Player B (+1.5)."
    ]


@pytest.mark.parametrize("injury", ["Out", "Doubtful"])
def test_out_and_doubtful_keep_todays_words_and_numbers(injury: str) -> None:
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs
    star = replace(player("A", "BUF", 0.0, injury), sleeper_number=17.9)
    found = week([star, player("B", "MIA", 12.9)], ["A"])
    (line,) = saturday_lines(found, advise(found), kickoffs)
    assert line.endswith("Start Player B (+12.9).")
    assert "ESPN projects 0" not in line


def test_with_the_inactives_already_out_nothing_is_said_either() -> None:
    lines, _ = _zero_questionable(12.9, SUNDAY - timedelta(minutes=30))
    assert lines == []


def _star(number: float | None, team: str = "BUF") -> list[LivePlayer]:
    star = replace(player("A", team, 0.0, "Questionable"), sleeper_number=number)
    return [with_doubt(star, SUNDAY, SATURDAY)]


@pytest.mark.parametrize("cover", [13.6, 13.59])
def test_a_gain_of_exactly_a_point_is_named_and_a_hair_less_is_not(cover: float) -> None:
    """17.9 would do; 20 x 0.63 = 12.6 makes the arithmetic exact enough to see."""
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs
    star = replace(player("A", "BUF", 0.0, "Questionable"), sleeper_number=20.0)
    squad = [with_doubt(star, SUNDAY, SATURDAY), player("B", "MIA", cover)]
    found = week(squad, ["A"])
    lines = saturday_lines(found, advise(found), kickoffs)
    assert lines == (
        ["Player A is questionable: ESPN projects 0, Sleeper 20.0. Start Player B (+1.0)."]
        if cover == 13.6
        else []
    )


@pytest.mark.parametrize("number", [None, 0.0])
def test_without_a_sleeper_number_todays_words_and_numbers_stay(number: float | None) -> None:
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs
    found = week([*_star(number), player("B", "MIA", 12.9)], ["A"])
    assert saturday_lines(found, advise(found), kickoffs) == [
        "Player A isn't projected to score. Start Player B (+12.9)."
    ]
    alone = week(_star(number), ["A"])
    assert saturday_lines(alone, advise(alone), kickoffs) == []  # nobody to say it beside


def test_a_questionable_starter_on_a_bye_keeps_todays_words_and_numbers() -> None:
    kickoffs = slate(BUF=SUNDAY, MIA=SUNDAY).kickoffs  # KC has no game this week
    found = week([*_star(17.9, "KC"), player("B", "MIA", 12.9)], ["A"])
    assert saturday_lines(found, advise(found), kickoffs) == [
        "Player A has no game this week. Start Player B (+12.9)."
    ]
