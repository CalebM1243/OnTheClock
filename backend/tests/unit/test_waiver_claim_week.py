"""Waiver runs are placed by the time they ran, not by one offset for the league."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from ontheclock.inseason.seasons import Transaction
from ontheclock.waivers.checks import leg_offset_check
from ontheclock.waivers.claim_week import first_thursday, place, week_of
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.replay import Claim, ReplayLeague, replay
from tests.unit.test_waiver_replay_gaps import Plan
from tests.waiver_helpers import claim, make_season, make_stats


def minutes(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp() // 60)


@pytest.mark.parametrize(
    ("season", "thursday"),
    [
        (2006, date(2006, 9, 7)), (2009, date(2009, 9, 10)), (2013, date(2013, 9, 5)),
        (2020, date(2020, 9, 10)), (2024, date(2024, 9, 5)), (2025, date(2025, 9, 4)),
        (2026, date(2026, 9, 10)),
    ],
)  # fmt: skip
def test_the_opening_thursday_is_the_one_after_labor_day(season: int, thursday: date) -> None:
    assert first_thursday(season) == thursday


# Week 3 of 2025 opens Thursday 18 September; Tuesday the 16th starts its window.
@pytest.mark.parametrize(
    ("when", "week", "late"),
    [
        (minutes(2025, 9, 16, 5), 3, False),    # Tuesday 1 am Eastern
        (minutes(2025, 9, 17, 8), 3, False),    # Wednesday's run, 4 am Eastern
        (minutes(2025, 9, 18, 2), 3, False),    # Wednesday 10 pm Eastern: still Wednesday
        (minutes(2025, 9, 18, 9), 3, True),     # Thursday morning
        (minutes(2025, 9, 19, 15), 3, True),    # Friday
        (minutes(2025, 9, 21, 20), 3, True),    # Sunday
        (minutes(2025, 9, 22, 20), 3, True),    # Monday
        (minutes(2025, 9, 23, 8), 4, False),    # next Tuesday: the next week's
        (minutes(2025, 9, 3, 8), 1, False),     # week 1's Wednesday
        (minutes(2025, 8, 20, 8), -1, False),   # preseason
    ],
)  # fmt: skip
def test_a_run_belongs_to_the_week_of_the_next_thursday(when: int, week: int, late: bool) -> None:
    assert week_of(2025, when) == (week, late)


def test_the_clock_change_moves_the_day_with_it() -> None:
    # Clocks went back on 2 November 2025. 04:30 UTC on 4 November is 23:30 Monday
    # Eastern (EST), still week 9's Monday; at a fixed EDT offset it would be Tuesday.
    assert week_of(2025, minutes(2025, 11, 4, 4, 30)) == (9, True)
    assert week_of(2025, minutes(2025, 11, 4, 5, 30)) == (10, False)
    # And before the change, UTC-4: 04:30 UTC on 28 October is 00:30 Tuesday.
    assert week_of(2025, minutes(2025, 10, 28, 4, 30)) == (9, False)


def _move(week: int, when: int | None, player: str = "w9") -> Transaction:
    return claim(week, player, 2, 5).model_copy(update={"processed_min": when})


def test_a_wednesday_claim_and_a_friday_claim_land_in_the_same_week() -> None:
    wednesday = place(2025, _move(2, minutes(2025, 9, 17, 8)), 1)
    friday = place(2025, _move(3, minutes(2025, 9, 19, 15)), 1)
    assert (wednesday.week, wednesday.late) == (3, False)
    assert (friday.week, friday.late) == (3, True)
    assert wednesday.by_time
    assert friday.by_time


def test_a_claim_without_a_time_takes_the_fallback_offset() -> None:
    assert place(2025, _move(2, None), 1).late is False
    assert (place(2025, _move(2, None), 1).week, place(2025, _move(2, None), 0).week) == (3, 2)
    assert not place(2025, _move(2, None), 1).by_time


def test_a_time_that_disagrees_with_the_filed_week_is_not_believed() -> None:
    # Filed under week 2 but timestamped in week 9: odd data, fallback.
    odd = place(2025, _move(2, minutes(2025, 11, 5, 8)), 1)
    assert (odd.week, odd.by_time) == (3, False)
    # Before the season: fallback too.
    early = place(2025, _move(0, minutes(2025, 8, 20, 8)), 1)
    assert (early.week, early.by_time) == (1, False)


def test_the_replay_competes_the_main_run_with_wednesday_claims_only() -> None:
    stats = make_stats()
    season = make_season(
        stats,
        claims=[
            _move(2, minutes(2025, 9, 17, 8), "w9"),  # filed behind: week 3 main
            _move(3, minutes(2025, 9, 19, 15), "w10"),  # filed right: week 3 late
        ],
    )
    league = ReplayLeague.build(season, stats)
    assert set(league.claims_by_run[3]) == {"w9"}
    assert set(league.late_claims_by_run[3]) == {"w10"}
    assert 4 not in league.claims_by_run
    assert 4 not in league.late_claims_by_run
    # The seat can't win the Wednesday claim's player in week 3, but can win Friday's.
    knowledge = Knowledge(stats)
    assert replay(league, 1, Plan({3: (Claim("w9", "r9", 5),)}), knowledge).adds == 0
    # Friday's loser is not in the Wednesday run: free for the seat there.
    assert replay(league, 1, Plan({3: (Claim("w10", "r9", 5),)}), knowledge).adds == 1


def test_the_check_reports_time_placed_and_fallback_claims() -> None:
    stats = make_stats()
    season = make_season(
        stats,
        claims=[
            _move(2, minutes(2025, 9, 17, 8), "a"),
            _move(3, minutes(2025, 9, 19, 15), "b"),
            _move(2, None, "c"),
        ],
        rosters={(2, w): [*make_season(stats).weeks[0].teams[1].players, "a", "b", "c"]
                 for w in (3, 4)},
    )  # fmt: skip
    check = leg_offset_check([season])
    assert (check.claims, check.by_time) == (3, 2)
    # The no-time claim is placed with the best offset (1): week 3, where he is on the roster.
    assert check.placed_on_roster == 3
    assert "2 of 3 claims placed by time" in check.summary()


class _Reports:
    """The two things the second look reads of the news: who plays late, and where."""

    late_teams = (frozenset({"LATE"}),) * 4

    def team(self, player: str, week: int) -> str:
        return "LATE"


def test_the_second_look_treats_thursday_claims_and_wednesday_claims_as_gone() -> None:
    from ontheclock.waivers.replay import _left_over

    stats = make_stats()
    season = make_season(
        stats,
        claims=[
            _move(2, minutes(2025, 9, 17, 8), "w9"),  # Wednesday: week 3 main run
            _move(3, minutes(2025, 9, 19, 15), "w10"),  # Friday: week 3 later run
        ],
    )
    league = ReplayLeague.build(season, stats)
    left = _left_over(league, _Reports(), 3, frozenset())  # type: ignore[arg-type]
    assert not {"w9", "w10"} & left
    # In a week with no claims on them both are open (nobody holds them in the draft).
    assert {"w9", "w10"} <= _left_over(league, _Reports(), 2, frozenset())  # type: ignore[arg-type]


def test_a_claim_is_believed_only_in_its_filed_week_or_the_one_after() -> None:
    # Week 3's Wednesday (17 Sep) filed under 2 or 3 is believed; under 1 or 4 it is not.
    wednesday = minutes(2025, 9, 17, 8)
    assert place(2025, _move(2, wednesday), 0).by_time
    assert place(2025, _move(3, wednesday), 0).by_time
    assert not place(2025, _move(1, wednesday), 0).by_time
    assert not place(2025, _move(4, wednesday), 0).by_time
    # Week 1's own Wednesday filed under week 0 is the first week that counts.
    assert place(2025, _move(0, minutes(2025, 9, 3, 8)), 1).week == 1
    # A run before week 1 (week 0 or less by time) is never taken by time.
    assert not place(2025, _move(0, minutes(2025, 8, 27, 8)), 1).by_time


def test_the_fallback_offset_reaches_the_replay_and_counts_as_a_main_run() -> None:
    stats = make_stats()
    # No time, filed under week 2: offset 1 puts it in week 3's main run, offset 0 in week 2's.
    season = make_season(stats, claims=[_move(2, None, "w9")])
    assert set(ReplayLeague.build(season, stats, leg_offset=1).claims_by_run) == {3}
    plain = ReplayLeague.build(season, stats)
    assert set(plain.claims_by_run) == {2}
    assert not plain.late_claims_by_run


def test_the_check_counts_every_player_of_a_move_placed_by_time() -> None:
    stats = make_stats()
    two = _move(2, minutes(2025, 9, 17, 8)).model_copy(
        update={"adds": {"w9": 2, "w10": 2}, "roster_ids": (2,)}
    )
    check = leg_offset_check([make_season(stats, claims=[two])])
    assert (check.claims, check.by_time) == (2, 2)
