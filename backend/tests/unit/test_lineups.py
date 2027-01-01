"""The Lineup tab's odds and advice (docs/LINEUP.md)."""

from __future__ import annotations

import itertools
import random
import time
from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import MIN_GAIN, Swap, advise
from ontheclock.lineups.league import LineupTeam, LineupWeek
from ontheclock.lineups.odds import (
    SPREAD,
    Spread,
    likely_range,
    player_spread,
    total,
    win_chance,
)
from ontheclock.waivers.live import LivePlayer

QB, RB, WR, TE = Position.QB, Position.RB, Position.WR, Position.TE


def pl(pid: str, pos: Position | None, pts: float, injury: str | None = None) -> LivePlayer:
    return LivePlayer(pid, pid, pos, "KC", injury, pts, pts)


def week(
    seats: tuple[RosterSlot, ...],
    mine: list[LivePlayer],
    set_to: list[str] | None,
    theirs: list[LivePlayer] | None = None,
    their_set: list[str] | None = None,
    **extra: object,
) -> LineupWeek:
    players = {p.player_id: p for p in [*mine, *(theirs or [])]}
    opponent = None
    if theirs is not None:
        opponent = LineupTeam(
            "2", "Them", tuple(p.player_id for p in theirs),
            tuple(their_set if their_set is not None else [p.player_id for p in theirs]),
            in_slot_order=True,
        )  # fmt: skip
    return LineupWeek(
        week=9,
        seats=seats,
        players=players,
        mine=LineupTeam(
            "1",
            "Me",
            tuple(p.player_id for p in mine),
            None if set_to is None else tuple(set_to),
            in_slot_order=True,
        ),
        opponent=opponent,
        **extra,  # type: ignore[arg-type]
    )


# ------------------------------------------------------------------------------ odds


def test_the_spread_table_is_the_fitted_one() -> None:
    assert SPREAD == {
        QB: (50.0, 0.6),
        RB: (3.6, 4.4),
        WR: (6.7, 3.9),
        TE: (0.0, 4.5),
        Position.K: (22.0, 0.0),
        Position.DEF: (11.3, 3.3),
    }
    assert player_spread(RB, 10).variance == pytest.approx(47.6)
    assert player_spread(TE, 0.1).variance == 2.0  # the floor
    assert player_spread(WR, 0) == Spread(0.0, 0.0)
    assert player_spread(WR, -3) == Spread(0.0, 0.0)
    assert player_spread(WR, float("nan")) == Spread(0.0, 0.0)
    assert player_spread(None, 10) == player_spread(Position.LB, 10) == player_spread(WR, 10)


def test_ranges() -> None:
    low, high = likely_range(QB, 20)
    assert (low, high) == pytest.approx((20 - 1.2816 * 62**0.5, 20 + 1.2816 * 62**0.5))
    low, high = likely_range(WR, 10)
    assert (low, high) == pytest.approx((2.881, 18.975), abs=0.01)  # leans upward
    assert high - 10 > 10 - low
    assert likely_range(RB, 0) == (0.0, 0.0)
    assert likely_range(TE, 0.2)[0] >= 0


def test_a_hand_worked_matchup() -> None:
    mine = total([player_spread(WR, 10), player_spread(TE, 8.1)])
    theirs = total([player_spread(WR, 16.5)] * 2)
    assert win_chance(mine, theirs) == pytest.approx(0.160, abs=0.001)


def test_no_spread_at_all() -> None:
    nothing = Spread(0.0, 0.0)
    assert win_chance(nothing, nothing) == 0.5
    assert win_chance(Spread(1.0, 0.0), nothing) == 1.0
    assert win_chance(nothing, Spread(1.0, 0.0)) == 0.0


def test_odds_are_probabilities_that_flip_and_rise_with_points() -> None:
    rng = random.Random(1)  # noqa: S311 - made-up rosters
    for _ in range(5000):
        a, b = (Spread(rng.uniform(0, 1000), rng.uniform(0, 1000)) for _ in range(2))
        p = win_chance(a, b)
        assert 0.0 <= p <= 1.0
        assert win_chance(b, a) == pytest.approx(1.0 - p, abs=1e-9)
        assert win_chance(Spread(a.mean + rng.uniform(0, 100), a.variance), b) >= p - 1e-12


def test_identical_lineups_are_even() -> None:
    a = total([player_spread(RB, 12), player_spread(QB, 20)])
    assert win_chance(a, a) == 0.5


# ------------------------------------------------------- the worked cases of issue 515

SEATS = (RosterSlot.WR, RosterSlot.SUPER_FLEX)


def case(te: float, qb: float, opp: float) -> LineupWeek:
    mine = [pl("w", WR, 10), pl("te", TE, te), pl("qb", QB, qb)]
    start = "te" if te > qb else "qb"
    theirs = [pl("o1", WR, opp), pl("o2", WR, opp)]
    return week(SEATS, mine, ["w", start], theirs)


def test_an_underdog_is_offered_more_upside() -> None:
    advice = advise(case(8.1, 8.0, 16.5))
    assert advice.upside is not None
    assert advice.odds_best is not None
    assert advice.upside.swap.odds is not None
    assert (advice.upside.swap.start, advice.upside.swap.sit) == ("qb", "te")
    assert advice.upside.kind == "more upside"
    assert advice.odds_best == pytest.approx(0.160, abs=0.001)
    assert advice.odds_best + advice.upside.swap.odds == pytest.approx(0.168, abs=0.001)


def test_a_favorite_is_offered_the_safer_player() -> None:
    advice = advise(case(8.0, 8.1, 1.5))
    assert advice.upside is not None
    assert advice.odds_best is not None
    assert advice.upside.swap.odds is not None
    assert (advice.upside.swap.start, advice.upside.swap.sit) == ("te", "qb")
    assert advice.upside.kind == "safer"
    assert advice.odds_best == pytest.approx(0.911, abs=0.001)
    assert advice.odds_best + advice.upside.swap.odds == pytest.approx(0.927, abs=0.001)


def test_an_even_matchup_has_no_swap() -> None:
    advice = advise(case(8.1, 8.0, 9))
    assert advice.upside is None
    assert [(s.start, s.sit) for s in advice.close_calls] == [("qb", "te")]


def test_a_small_rise_is_never_upside() -> None:
    for opp in [x / 2 for x in range(0, 60)]:
        advice = advise(case(8.1, 8.0, opp))
        assert advice.upside is None or (advice.upside.swap.odds or 0.0) >= MIN_GAIN


# ----------------------------------------------------------------------------- holes


@pytest.mark.parametrize(
    ("set_to", "extra", "reason"),
    [
        (["q", "0"], [], "empty"),
        (["q", "hurt"], [pl("hurt", RB, 12, "Out")], "Out"),
        (["q", "bye"], [pl("bye", RB, 0)], "no game or no points projected"),
    ],
)
def test_holes_are_found_and_filled(
    set_to: list[str], extra: list[LivePlayer], reason: str
) -> None:
    seats = (RosterSlot.QB, RosterSlot.RB)
    mine = [pl("q", QB, 20), pl("r", RB, 9), *extra]
    advice = advise(week(seats, mine, set_to, [pl("oq", QB, 18)], ["oq", "0"]))
    (hole,) = advice.holes
    assert (hole.slot, hole.reason) == ("RB", reason)
    assert hole.fix is not None
    assert hole.fix.start == "r"
    assert hole.fix.points == pytest.approx(9)
    assert hole.fix.odds is not None
    assert hole.fix.odds > 0
    assert advice.changes == ()
    assert advice.odds_best is not None
    assert advice.odds_set is not None
    assert advice.odds_best > advice.odds_set


def test_a_hole_nobody_can_fill() -> None:
    seats = (RosterSlot.QB, RosterSlot.RB)
    advice = advise(week(seats, [pl("q", QB, 20), pl("w", WR, 9)], ["q", "0"]))
    (hole,) = advice.holes
    assert hole.fix is None
    assert hole.player is None
    assert advice.odds_set is None  # no opponent


def test_the_opponents_hole_gets_a_second_number() -> None:
    seats = (RosterSlot.WR,)
    theirs = [pl("o", WR, 0), pl("ob", WR, 10)]
    advice = advise(week(seats, [pl("w", WR, 10)], ["w"], theirs, ["o"]))
    assert advice.odds_set is not None
    assert advice.odds_set > 0.9
    assert advice.odds_if_they_fix == pytest.approx(0.5)


def test_a_tie_keeps_who_is_set() -> None:
    advice = advise(week((RosterSlot.WR,), [pl("a", WR, 10), pl("b", WR, 10.01)], ["a"]))
    assert advice.changes == ()
    assert advice.best == (("WR", "a"),)


def test_changes_are_paired_and_largest_first() -> None:
    seats = (RosterSlot.RB, RosterSlot.WR)
    mine = [pl("r1", RB, 5), pl("w1", WR, 5), pl("r2", RB, 9), pl("w2", WR, 15)]
    advice = advise(week(seats, mine, ["r1", "w1"]))
    assert [(s.start, s.sit) for s in advice.changes] == [("w2", "w1"), ("r2", "r1")]
    assert (advice.points_set, advice.points_best) == (10, 24)


def test_unknown_starters_are_not_compared() -> None:
    # ESPN's read comes through the extension, so an update can fix it: the note says so.
    espn = week((RosterSlot.WR,), [pl("a", WR, 10)], None)
    advice = advise(replace(espn, mine=replace(espn.mine, in_slot_order=False)))
    assert not advice.starters_known
    assert (advice.changes, advice.holes) == ((), ())
    assert "Update the extension" in advice.notes[0]
    # Sleeper's read doesn't: no note about an extension it never uses.
    sleeper = advise(week((RosterSlot.WR,), [pl("a", WR, 10)], None))
    assert not sleeper.starters_known
    assert not any("extension" in note for note in sleeper.notes)


def test_odd_rosters_get_an_answer() -> None:
    seats = (RosterSlot.QB, RosterSlot.FLEX)
    advice = advise(week(seats, [], ["ghost", "0"], [], []))
    assert [h.fix for h in advice.holes] == [None, None]
    assert advice.best == (("QB", None), ("FLEX", None))
    assert advice.odds_best == 0.5
    lone = advise(week(seats, [pl("x", None, 10)], ["x", "0"]))
    assert lone.best == (("QB", None), ("FLEX", None))


# ------------------------------------------------------------ search and speed


def brute_best(seats: tuple[RosterSlot, ...], players: list[LivePlayer]) -> float:
    best = 0.0
    for size in range(1, min(len(seats), len(players)) + 1):
        for chosen in itertools.combinations(players, size):
            for order in itertools.permutations(range(len(seats)), size):
                if all(p.position in seats[i].eligible for p, i in zip(chosen, order, strict=True)):
                    best = max(best, sum(p.this_week for p in chosen))
                    break
    return best


def test_flex_chains_match_brute_force() -> None:
    rng = random.Random(515)  # noqa: S311 - made-up rosters
    slots = [
        RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE,
        RosterSlot.FLEX, RosterSlot.SUPER_FLEX,
    ]  # fmt: skip
    for _ in range(200):
        seats = tuple(rng.choice(slots) for _ in range(rng.randint(1, 4)))
        mine = [
            pl(f"p{i}", rng.choice([QB, RB, WR, TE]), float(rng.randint(1, 30)))
            for i in range(rng.randint(1, 6))
        ]
        set_to = [p.player_id for p in mine[: len(seats)]]
        advice = advise(week(seats, mine, set_to))
        assert advice.points_best == pytest.approx(brute_best(seats, mine))


def test_any_roster_gets_an_answer_and_legal_suggestions() -> None:
    rng = random.Random(2)  # noqa: S311 - made-up rosters
    starting = [s for s in RosterSlot if s is not RosterSlot.BENCH]

    def team(prefix: str) -> list[LivePlayer]:
        return [
            pl(
                f"{prefix}{i}",
                rng.choice([QB, RB, WR, TE, Position.K, Position.DEF, None]),
                rng.choice([0.0, -1.0, rng.uniform(0, 60)]),
                rng.choice([None, None, "Out"]),
            )
            for i in range(rng.randint(0, 10))
        ]

    for _ in range(200):
        seats = tuple(rng.choice(starting) for _ in range(rng.randint(1, 8)))
        mine, theirs = team("m"), team("o")
        ids = [p.player_id for p in mine] + ["0"]
        set_to = [rng.choice(ids) for _ in seats]
        advice = advise(week(seats, mine, set_to, theirs))
        for value in (advice.odds_set, advice.odds_best):
            assert value is not None
            assert 0.0 <= value <= 1.0
        assert advice.upside is None or (advice.upside.swap.odds or 0.0) >= MIN_GAIN
        seated = [p for _, p in advice.best if p is not None]
        assert len(seated) == len(set(seated))
        by_id = {p.player_id: p for p in mine}
        for slot, player in advice.best:
            if player is not None:
                assert by_id[player].position in RosterSlot(slot).eligible


def test_a_big_league_is_quick() -> None:
    seats = tuple([RosterSlot.QB, RosterSlot.FLEX, RosterSlot.FLEX, RosterSlot.SUPER_FLEX] * 4)
    rng = random.Random(1)  # noqa: S311 - made-up rosters
    mine = [pl(f"m{i}", rng.choice([QB, RB, WR, TE]), rng.uniform(1, 25)) for i in range(32)]
    theirs = [pl(f"o{i}", rng.choice([QB, RB, WR, TE]), rng.uniform(1, 25)) for i in range(32)]
    built = week(seats, mine, [p.player_id for p in mine[:16]], theirs,
                 [p.player_id for p in theirs[:16]])  # fmt: skip
    # This thread's CPU time, so other work on the runner doesn't count. It takes about
    # 0.03 s, and seven times that under coverage, which CI runs: the limit is for work
    # that grows out of hand, not for a slow runner.
    started = time.thread_time()
    advise(built)
    assert time.thread_time() - started < 1.0


# ------------------------------------------------ every step listed can be seated


def test_a_shuffle_is_named() -> None:
    seats = (RosterSlot.RB, RosterSlot.FLEX)
    mine = [pl("hurt", RB, 10, "Out"), pl("flexed", RB, 9), pl("wr", WR, 8)]
    advice = advise(week(seats, mine, ["hurt", "flexed"]))
    (hole,) = advice.holes
    assert hole.fix is not None
    assert (hole.fix.start, hole.fix.moves) == ("wr", (("flexed", "RB"),))


def test_changes_keep_positions_together() -> None:
    seats = (RosterSlot.QB, RosterSlot.SUPER_FLEX, RosterSlot.RB)
    mine = [
        pl("q1", QB, 10), pl("r1", RB, 5), pl("r2", RB, 6),
        pl("q2", QB, 24), pl("r3", RB, 20),
    ]  # fmt: skip
    advice = advise(week(seats, mine, ["q1", "r1", "r2"]))
    assert all(c.points > 0 for c in advice.changes)


def test_a_hole_is_never_filled_by_somebody_who_cannot_sit_there() -> None:
    seats = (RosterSlot.QB, RosterSlot.WR)
    advice = advise(week(seats, [pl("w1", WR, 10), pl("w2", WR, 9)], ["0", "w1"]))
    (hole,) = advice.holes
    assert (hole.slot, hole.fix) == ("QB", None)


def test_a_fix_is_listed_under_the_hole_it_fills() -> None:
    seats = (RosterSlot.RB, RosterSlot.RB, RosterSlot.WR)
    mine = [pl("r", RB, 8.2), pl("w", WR, 9.6)]
    advice = advise(week(seats, mine, ["0", "0", "0"]))
    listed = {(h.slot, h.fix and h.fix.start) for h in advice.holes}
    assert listed == {("RB", "r"), ("WR", "w"), ("RB", None)}


def _check_steps(week_: LineupWeek) -> None:
    """Follow the steps seat by seat, as a person would: every move named is possible and
    the player coming in ends up with a legal seat."""
    advice = advise(week_)
    mine = week_.players
    assert week_.mine.starters is not None

    def points(p: str) -> float:
        known = mine[p]
        return 0.0 if known.chance == 0.0 else max(known.this_week, 0.0)

    def follow(
        seats: list[str | None],
        start: str,
        sit: str | None,
        slot_named: str | None,
        moves: tuple[tuple[str, str], ...],
    ) -> list[str | None]:
        out = [None if p == sit else p for p in seats]
        vacated = None
        for player, slot in moves:
            assert mine[player].position in RosterSlot(slot).eligible
            free = next(i for i, p in enumerate(out) if p is None and week_.seats[i].value == slot)
            vacated = out.index(player)
            out[vacated] = None
            out[free] = player
        if vacated is None:  # straight in: the slot the step is about, else any
            open_to = [
                i
                for i, p in enumerate(out)
                if p is None and mine[start].position in week_.seats[i].eligible
            ]
            assert open_to, (start, sit, moves)
            named = [i for i in open_to if week_.seats[i].value == slot_named]
            if sit is None:  # a hole fix with no moves goes into the hole it is under
                assert named, (start, slot_named)
            vacated = (named or open_to)[0]
        assert mine[start].position in week_.seats[vacated].eligible, (start, sit, moves)
        out[vacated] = start
        return out

    seats = [p if p != "0" and points(p) > 0 else None for p in week_.mine.starters]
    end = {p for p in seats if p is not None}
    for hole in advice.holes:
        if hole.fix is not None:
            assert hole.fix.start is not None
            assert hole.fix.points > 0
            seats = follow(seats, hole.fix.start, None, hole.slot, hole.fix.moves)
            end.add(hole.fix.start)
    for change in advice.changes:
        assert change.start is not None
        assert change.sit is not None
        assert change.points >= 0
        sat = None
        if change.sit in seats:
            sat = week_.seats[seats.index(change.sit)].value
        follow(seats, change.start, change.sit, sat, change.moves)
        end = (end - {change.sit}) | {change.start}
    assert sum(points(p) for p in end) == pytest.approx(advice.points_best)


def test_all_the_steps_add_up_to_the_best_lineup(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every step listed, however small (the limits have their own tests below).
    monkeypatch.setattr("ontheclock.lineups.advice.WORTH_CHANGING", 0.0)
    monkeypatch.setattr("ontheclock.lineups.advice.SMALL_CHANGE", 0.0)
    rng = random.Random(4)  # noqa: S311 - made-up rosters
    slots = [
        RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.WR, RosterSlot.WR,
        RosterSlot.TE, RosterSlot.FLEX, RosterSlot.SUPER_FLEX, RosterSlot.K,
    ]  # fmt: skip
    for _ in range(5000):
        seats = tuple(rng.sample(slots, rng.randint(1, len(slots))))
        mine = [
            pl(f"p{i}", rng.choice([QB, RB, WR, TE, Position.K]), rng.choice(
                [0.0, round(rng.uniform(1, 30), 1)]
            ))
            for i in range(rng.randint(1, 16))
        ]  # fmt: skip
        # A legal set lineup: a random player who fits, or nobody, in each seat.
        set_to: list[str] = []
        for slot in seats:
            fit = [p for p in mine if p.position in slot.eligible and p.player_id not in set_to]
            empty = not fit or rng.random() < 0.15
            set_to.append("0" if empty else rng.choice(fit).player_id)
        _check_steps(week(seats, mine, set_to))


# ------------------------------------------------ changes too small to act on (issue 662)


def wrs(*points: float) -> list[LivePlayer]:
    return [pl(f"w{i}", WR, p) for i, p in enumerate(points)]


def pairs(swaps: tuple[Swap, ...]) -> list[tuple[str | None, str | None]]:
    return [(s.start, s.sit) for s in swaps]


@pytest.mark.parametrize(
    ("better", "fine"),
    [(10.99, True), (11.0, False)],
)
def test_under_a_point_in_all_the_lineup_is_fine(better: float, fine: bool) -> None:
    advice = advise(week((RosterSlot.WR,), wrs(10.0, better), ["w0"], wrs(10.0, better)))
    assert advice.fine is fine
    listed, close = pairs(advice.changes), pairs(advice.close_calls)
    assert listed == ([] if fine else [("w1", "w0")])
    if fine:
        assert close == [("w1", "w0")]
        assert advice.close_calls[0].points == pytest.approx(0.99)
    # The best lineup and the odds are the same either way.
    assert advice.best == (("WR", "w1"),)
    assert advice.points_best == pytest.approx(better)
    assert advice.odds_best is not None
    assert advice.odds_set is not None
    assert advice.odds_best > advice.odds_set


def test_small_changes_count_together() -> None:
    seats = (RosterSlot.WR, RosterSlot.WR)
    advice = advise(week(seats, wrs(10.0, 10.0, 10.6, 10.6), ["w0", "w1"]))
    assert not advice.fine
    assert len(advice.changes) == 2


def test_a_small_change_beside_a_big_one_is_a_close_call() -> None:
    seats = (RosterSlot.QB, RosterSlot.WR)
    mine = [pl("q0", QB, 15), pl("q1", QB, 20), *wrs(10.0, 10.4)]
    advice = advise(week(seats, mine, ["q0", "w0"]))
    assert not advice.fine
    assert pairs(advice.changes) == [("q1", "q0")]
    assert pairs(advice.close_calls)[0] == ("w1", "w0")
    # Nothing else is measured against a player who isn't being started.
    assert all(sit != "w1" for _, sit in pairs(advice.close_calls))
    assert dict(advice.best)["WR"] == "w1"


def test_a_change_of_half_a_point_is_listed() -> None:
    seats = (RosterSlot.QB, RosterSlot.WR)
    mine = [pl("q0", QB, 15), pl("q1", QB, 20), *wrs(10.0, 10.5)]
    advice = advise(week(seats, mine, ["q0", "w0"]))
    assert pairs(advice.changes) == [("q1", "q0"), ("w1", "w0")]


def test_changes_that_are_only_worth_it_together_are_not_all_hidden() -> None:
    seats = (RosterSlot.WR, RosterSlot.WR, RosterSlot.WR)
    mine = wrs(10.0, 10.0, 10.0, 10.4, 10.4, 10.4)
    advice = advise(week(seats, mine, ["w0", "w1", "w2"]))
    assert not advice.fine
    assert len(advice.changes) == 3


def test_a_hole_is_shown_however_little_it_is_worth() -> None:
    seats = (RosterSlot.QB, RosterSlot.WR)
    mine = [pl("q", QB, 20), pl("r", RB, 9), *wrs(0.3), pl("w1", WR, 0.0)]
    advice = advise(week(seats, mine, ["q", "w1"]))
    assert not advice.fine
    (hole,) = advice.holes
    assert hole.fix is not None
    assert hole.fix.start == "w0"
    assert hole.fix.points == pytest.approx(0.3)


def test_no_lineup_set_is_never_called_fine() -> None:
    advice = advise(week((RosterSlot.WR,), wrs(10.0, 10.4), None))
    assert not advice.fine
    assert advice.changes == ()


def test_a_set_lineup_that_cannot_be_seated_is_not_called_fine() -> None:
    mine = [pl("r", RB, 10), *wrs(10.4)]
    advice = advise(week((RosterSlot.WR,), mine, ["r"]))
    assert not advice.fine


def test_a_small_step_the_others_need_stays_listed() -> None:
    # Both running backs take the two super flex seats, so the quarterback has to sit: the
    # receiver who replaces him adds only 0.1, but the lineup doesn't fit without him.
    flex, sflex = RosterSlot.REC_FLEX, RosterSlot.SUPER_FLEX
    seats = (flex, sflex, RosterSlot.WR, flex, sflex)
    set_to = [
        pl("t1", TE, 28), pl("t2", TE, 2), pl("w", WR, 9), pl("t3", TE, 1), pl("qb", QB, 4)
    ]  # fmt: skip
    bench = [pl("new", WR, 4.1), pl("r1", RB, 29), pl("r2", RB, 10)]
    advice = advise(week(seats, [*set_to, *bench], [p.player_id for p in set_to]))
    gains = {s.start: s.points for s in advice.changes}
    assert gains["new"] == pytest.approx(0.1)
    assert set(gains) == {"new", "r1", "r2"}


def test_a_total_of_a_point_survives_float_sums() -> None:
    assert 4.1 - 3.1 < 1.0  # what the rounding is for
    advice = advise(week((RosterSlot.WR,), wrs(3.1, 4.1), ["w0"]))
    assert not advice.fine
    assert pairs(advice.changes) == [("w1", "w0")]


def test_every_small_swap_is_a_close_call_largest_first() -> None:
    seats = (RosterSlot.WR,) * 6
    old = [10.0] * 6
    new = [10.01 + x for x in (0.05, 0.15, 0.1, 0.2, 0.08, 0.12)]
    advice = advise(week(seats, wrs(*old, *new), [f"w{i}" for i in range(6)]))
    assert advice.fine
    gains = [s.points for s in advice.close_calls]
    assert len(gains) == 6  # more than the usual four
    assert gains == sorted(gains, reverse=True)


def test_random_lineups_keep_the_rules_about_small_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = random.Random(662)  # noqa: S311 - made-up rosters
    slots = [
        RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.WR, RosterSlot.WR,
        RosterSlot.TE, RosterSlot.FLEX, RosterSlot.SUPER_FLEX, RosterSlot.REC_FLEX,
    ]  # fmt: skip
    limits = "ontheclock.lineups.advice."
    seen: set[str] = set()
    # A tiny rise counts here, so the riskier pick turns up often enough to be checked.
    monkeypatch.setattr(limits + "MIN_GAIN", 0.0001)
    for _ in range(600):
        seats = tuple(rng.sample(slots, rng.randint(2, 7)))
        spread = rng.choice([1, 6])
        mine = [
            pl(f"p{i}", rng.choice([QB, RB, WR, TE]), round(10 + rng.uniform(-spread, spread), 2))
            for i in range(rng.randint(4, 14))
        ]
        used: list[str] = []
        for seat in seats:
            fit = [p.player_id for p in mine if p.position in seat.eligible]
            fit = [p for p in fit if p not in used]
            used.append(rng.choice(fit) if fit and rng.random() > 0.05 else "0")
        theirs = rng.choice([2.0, 10.0, 20.0])
        rivals = [pl(f"o{i}", WR, theirs) for i in range(len(seats))]
        made_up = week(seats, mine, used, rivals)
        a = advise(made_up)
        with monkeypatch.context() as patch:
            patch.setattr(limits + "WORTH_CHANGING", 0.0)
            patch.setattr(limits + "SMALL_CHANGE", 0.0)
            b = advise(made_up)
        assert (a.best, a.points_best, a.odds_best, a.odds_set, a.holes) == (
            b.best, b.points_best, b.odds_best, b.odds_set, b.holes
        )  # fmt: skip
        listed, every = set(pairs(a.changes)), set(pairs(b.changes))
        aside = every - listed
        assert listed <= every
        assert aside <= set(pairs(a.close_calls))
        gain = sum(s.points for s in b.changes)
        if a.fine:
            assert gain < 1
            assert not a.changes
            assert not a.holes
            seen.add("fine")
        elif b.changes and not a.holes:
            assert gain >= 1 - 1e-6
            assert a.changes
        # Who starts once the holes are filled and the listed changes made.
        after = {p for p in used if p != "0"}
        after |= {h.fix.start for h in a.holes if h.fix is not None and h.fix.start}
        for change in a.changes:
            after = (after - {change.sit}) | {change.start or ""}
        for call in a.close_calls:
            assert call.sit in after
            if (call.start, call.sit) not in aside:
                assert call.start not in after
        if a.upside is not None:
            assert a.upside.swap.sit in after
            assert a.upside.swap.start not in after
            seen.add("upside")
        if aside and a.changes:
            seen.add("some aside")
    assert seen == {"fine", "upside", "some aside"}


def test_a_hole_counts_toward_the_total_but_never_makes_it_fine() -> None:
    seats = (RosterSlot.QB, RosterSlot.WR)
    mine = [pl("q0", QB, 15), pl("q1", QB, 15.6), *wrs(0.3), pl("out", WR, 9.0, "Out")]
    advice = advise(week(seats, mine, ["q0", "out"]))  # 0.9 in all, with the hole
    assert not advice.fine
    assert len(advice.holes) == 1
    assert pairs(advice.changes) == [("q1", "q0")]


def test_close_calls_are_measured_from_the_lineup_that_stays() -> None:
    advice = advise(week((RosterSlot.WR,), wrs(10.0, 10.4, 8.0), ["w0"]))
    assert advice.fine
    assert pairs(advice.close_calls) == [("w1", "w0"), ("w2", "w0")]
    assert [c.points for c in advice.close_calls] == pytest.approx([0.4, -2.0])


def test_the_riskier_pick_is_measured_from_the_lineup_that_stays() -> None:
    # The quarterback projects 0.1 more, so he is in the best lineup, but the tight end is
    # set: a favorite is not told to start the player already starting.
    mine = [pl("w", WR, 10), pl("te", TE, 8.0), pl("qb", QB, 8.1)]
    advice = advise(week(SEATS, mine, ["w", "te"], [pl("o1", WR, 1.5), pl("o2", WR, 1.5)]))
    assert advice.fine
    assert advice.upside is None


def test_the_riskier_pick_is_priced_from_the_lineup_that_stays() -> None:
    seats = (*SEATS, RosterSlot.K)
    mine = [pl("w", WR, 10), pl("te", TE, 8.1), pl("qb", QB, 8.0), pl("r0", Position.K, 10)]
    theirs = [pl(f"o{i}", WR, 16.5) for i in range(3)]
    set_to = ["w", "te", "r0"]
    alone = advise(week(seats, mine, set_to, theirs)).upside
    beside = advise(week(seats, [*mine, pl("r1", Position.K, 10.4)], set_to, theirs))
    assert beside.fine
    assert alone is not None
    assert beside.upside is not None
    assert beside.upside.swap.odds == pytest.approx(alone.swap.odds)


def test_a_small_swap_beside_a_hole_is_a_close_call() -> None:
    seats = (RosterSlot.QB, RosterSlot.WR)
    mine = [pl("q0", QB, 15), pl("q1", QB, 15.4), *wrs(3.0), pl("out", WR, 9.0, "Out")]
    advice = advise(week(seats, mine, ["q0", "out"]))
    assert not advice.fine
    assert len(advice.holes) == 1
    assert advice.changes == ()
    assert pairs(advice.close_calls)[0] == ("q1", "q0")


def test_a_close_call_never_brings_back_a_player_a_listed_change_benched() -> None:
    advice = advise(week((RosterSlot.WR,), wrs(10.0, 11.5, 9.0), ["w0"]))
    assert pairs(advice.changes) == [("w1", "w0")]
    assert all(call.start != "w0" for call in advice.close_calls)
    assert ("w0", "w1") not in pairs(advice.close_calls)


def test_the_riskier_pick_never_brings_back_a_player_a_listed_change_benched() -> None:
    mine = [pl("w0", WR, 6.3), pl("qb", QB, 5.9), pl("w1", WR, 8.6)]
    theirs = [pl("o1", WR, 8.5), pl("o2", WR, 17.8)]
    advice = advise(week(SEATS, mine, ["w0", "qb"], theirs))
    assert pairs(advice.changes) == [("w1", "qb")]
    assert advice.upside is None  # without the rule: start qb for w0


def test_a_close_call_that_costs_over_three_points_is_not_shown() -> None:
    advice = advise(week((RosterSlot.WR,), wrs(10.0, 10.4, 6.9, 7.1), ["w0"]))
    assert advice.fine
    shown = {c.start: c.points for c in advice.close_calls}
    assert shown["w3"] == pytest.approx(-2.9)
    assert "w2" not in shown  # -3.1


def test_no_close_calls_when_every_swap_is_far_from_close() -> None:
    advice = advise(week((RosterSlot.WR,), wrs(20.0, 5.0), ["w0"]))
    assert advice.close_calls == ()


def test_small_swaps_set_aside_still_lead_the_close_calls() -> None:
    advice = advise(week((RosterSlot.WR,), wrs(10.0, 10.4, 5.0), ["w0"]))
    assert advice.fine
    assert pairs(advice.close_calls)[0] == ("w1", "w0")
