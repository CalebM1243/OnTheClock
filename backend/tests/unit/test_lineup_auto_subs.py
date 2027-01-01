"""Which Sleeper auto-sub to name for a Questionable starter (docs/LINEUP.md, #1036)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.api.lineup import lineup_out
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import Knockout, LineupTeam, LineupWeek, Live
from ontheclock.lineups.subs import auto_subs, valid_max_subs
from ontheclock.waivers.live import QUESTIONABLE_SHARE, LivePlayer
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _matchups
from tests.unit.test_trades_api import LEAGUE, ROUTE, league

__all__ = ["league"]

EARLY = datetime(2026, 11, 8, 18, 0, tzinfo=UTC)
LATE = EARLY + timedelta(hours=3)
NIGHT = EARLY + timedelta(hours=7)
KICKOFFS = {"EAR": EARLY, "LAT": LATE, "NGT": NIGHT}


def _p(
    pid: str,
    team: str = "EAR",
    points: float = 10.0,
    position: Position = Position.WR,
    injury: str | None = None,
    **extra: Any,
) -> LivePlayer:
    return LivePlayer(
        player_id=pid, name=pid, position=position, team=team, injury=injury,
        this_week=points, per_game=points, **extra,
    )  # fmt: skip


def _q(pid: str, team: str = "EAR", points: float = 20.0, position: Position = Position.WR) -> Any:
    """Questionable with the inactive list not out: counted for less."""
    return _p(pid, team, points, position, "Questionable", share=QUESTIONABLE_SHARE, plays=0.75)


def _week(
    players: list[LivePlayer],
    mine: tuple[str, ...],
    bench: tuple[str, ...],
    seats: tuple[RosterSlot, ...],
    *,
    max_subs: int | None = 1,
    ir: tuple[str, ...] = (),
    **extra: Any,
) -> LineupWeek:
    return LineupWeek(
        week=9,
        seats=seats,
        players={p.player_id: p for p in players},
        mine=LineupTeam("1", "Mine", (*mine, *bench), mine, in_slot_order=True, ir=ir),
        opponent=None,
        max_subs=max_subs,
        **extra,
    )


def _pairs(week: LineupWeek, kickoffs: dict[str, datetime] = KICKOFFS) -> list[tuple[str, str]]:
    best = advise(week).after
    return [(a.starter, a.sub) for a in auto_subs(week, best, kickoffs)]


WR2 = (RosterSlot.WR, RosterSlot.WR)


def test_one_pair_is_named_with_the_starters_kickoff() -> None:
    week = _week([_q("a"), _p("b", "LAT", 9), _p("c", "LAT", 12)], ("a", "c"), ("b",), WR2)
    found = auto_subs(week, advise(week).after, KICKOFFS)
    assert [(s.starter, s.sub, s.before) for s in found] == [("a", "b", EARLY)]


def test_two_starters_wanting_the_same_sub_best_total_wins() -> None:
    # Both Questionable starters can use x (best) or y; only the best two subs fill both.
    week = _week(
        [_q("a"), _q("b", "LAT"), _p("x", "NGT", 9), _p("y", "NGT", 5), _p("z", "NGT", 1)],
        ("a", "b"), ("x", "y", "z"), WR2, max_subs=2,
    )  # fmt: skip
    assert sorted(_pairs(week)) == [("a", "x"), ("b", "y")] or sorted(_pairs(week)) == [
        ("a", "y"),
        ("b", "x"),
    ]
    assert {s for _, s in _pairs(week)} == {"x", "y"}


def test_a_sub_only_one_starter_can_use_goes_to_that_starter() -> None:
    # b kicks off late, so only the night sub fits b; a takes the other.
    week = _week(
        [_q("a"), _q("b", "NGT"), _p("x", "NGT", 9), _p("y", "LAT", 5)],
        ("a", "b"), ("x", "y"), WR2, max_subs=2,
    )  # fmt: skip
    assert _pairs(week) == [("a", "y"), ("b", "x")]


def test_more_starters_than_max_subs_keeps_the_best_subs() -> None:
    week = _week(
        [_q("a"), _q("b", "LAT"), _p("x", "NGT", 3), _p("y", "NGT", 9)],
        ("a", "b"), ("x", "y"), WR2, max_subs=1,
    )  # fmt: skip
    pairs = _pairs(week)
    assert len(pairs) == 1
    assert pairs[0][1] == "y"
    assert pairs[0][0] == "a"  # tie on worth: the earlier kickoff first


def test_flex_and_superflex_slots_decide_who_fits() -> None:
    seats = (RosterSlot.QB, RosterSlot.SUPER_FLEX)
    week = _week(
        [_q("qa", position=Position.QB), _p("w", "LAT", 8), _p("q2", "LAT", 7, Position.QB)],
        ("qa", "w"), ("q2",), seats,
    )  # fmt: skip
    # qa sits in the QB seat: a quarterback fits it. (w is healthy, so not a starter to cover.)
    assert _pairs(week) == [("qa", "q2")]
    flex = _week(
        [
            _p("r", "EAR", 9, Position.RB),
            _q("t", position=Position.TE),
            _p("k", "LAT", 4, Position.QB),
        ],
        ("r", "t"), ("k",), (RosterSlot.RB, RosterSlot.FLEX),
    )  # fmt: skip
    # A quarterback doesn't fit a FLEX seat.
    assert _pairs(flex) == []
    ok = replace(
        flex,
        players={**flex.players, "k": _p("k", "LAT", 4, Position.RB)},
    )
    assert _pairs(ok) == [("t", "k")]


def test_a_sub_who_kicks_off_earlier_is_refused_and_the_same_time_is_allowed() -> None:
    week = _week([_q("a", "LAT"), _p("b", "EAR", 9)], ("a",), ("b",), (RosterSlot.WR,))
    assert _pairs(week) == []
    same = _week([_q("a", "LAT"), _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,))
    assert _pairs(same) == [("a", "b")]


def test_a_questionable_sub_counts_at_his_marked_down_number() -> None:
    week = _week(
        [_q("a"), _q("s1", "LAT", 14), _p("s2", "LAT", 10)],
        ("a",), ("s1", "s2"), (RosterSlot.WR,),
    )  # fmt: skip
    # 14 * 0.63 = 8.8 < 10, so the healthy sub is named.
    assert _pairs(week) == [("a", "s2")]


@pytest.mark.parametrize("why", ["ir", "started", "zero", "out", "no_kickoff", "no_position"])
def test_players_who_cannot_be_named(why: str) -> None:
    sub = _p("b", "LAT", 9)
    extra: dict[str, Any] = {}
    kicks = dict(KICKOFFS)
    if why == "ir":
        extra["ir"] = ("b",)
    elif why == "started":
        extra["live"] = Live(started=frozenset({"b"}))
    elif why == "zero":
        sub = _p("b", "LAT", 0.0)
    elif why == "out":
        sub = _p("b", "LAT", 9, injury="Out")
    elif why == "no_kickoff":
        sub = _p("b", "XXX", 9)
    else:
        sub = replace(sub, position=None)
    week = _week([_q("a"), sub], ("a",), ("b",), (RosterSlot.WR,), **extra)
    assert _pairs(week, kicks) == []


def test_a_player_the_changes_bring_in_is_never_a_sub() -> None:
    # c is empty-seat cover in the lineup shown; the bench has only c's replacement.
    week = _week(
        [_q("a"), _p("c", "LAT", 9), _p("d", "LAT", 3)],
        ("a", "0"), ("c", "d"), WR2,
    )  # fmt: skip
    best = advise(week).after
    assert {p for _, p in best} >= {"a", "c"}
    assert [(s.starter, s.sub) for s in auto_subs(week, best, KICKOFFS)] == [("a", "d")]


def test_the_inactive_list_being_out_or_kickoff_passed_drops_the_pair() -> None:
    settled = replace(_q("a"), share=1.0, doubt_settled=True)
    week = _week([settled, _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,))
    assert _pairs(week) == []
    started = _week(
        [_q("a"), _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,),
        live=Live(started=frozenset({"a"})),
    )  # fmt: skip
    assert _pairs(started) == []
    # His game is not among the games still to start.
    assert _pairs(started, {"LAT": LATE}) == []


def test_an_out_starter_is_a_hole_and_not_covered() -> None:
    week = _week(
        [_p("a", injury="Out"), _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,)
    )  # fmt: skip
    assert _pairs(week) == []


@pytest.mark.parametrize("bad", [None, 0, -1, 1.5, "2", True, {}])
def test_a_max_subs_that_is_not_a_whole_number_of_one_or_more_is_nothing(bad: Any) -> None:
    assert valid_max_subs({"max_subs": bad}) is None
    assert valid_max_subs({}) is None
    assert valid_max_subs(None) is None
    assert valid_max_subs({"max_subs": 3}) == 3


def test_the_answer_leaves_the_field_out_when_empty_and_names_pairs_otherwise() -> None:
    week = _week([_q("a"), _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,))
    dumped = lineup_out(week, KICKOFFS).model_dump(mode="json", by_alias=True)
    assert dumped["autoSubs"][0]["starter"]["playerId"] == "a"
    assert dumped["autoSubs"][0]["sub"]["playerId"] == "b"
    none = lineup_out(replace(week, max_subs=None), KICKOFFS).model_dump(mode="json", by_alias=True)
    assert "autoSubs" not in none


def _with_settings(fake: FakeSleeperAPI, **settings: Any) -> None:
    base = fake.responses[f"/league/{LEAGUE}"]
    fake.responses[f"/league/{LEAGUE}"] = {
        **base,
        "settings": {**base["settings"], **settings},
    }


@pytest.mark.parametrize(
    "settings",
    [{}, {"max_subs": 0}, {"max_subs": 1.5}, {"max_subs": "x"}, {"max_subs": 2, "best_ball": 1},
     {"max_subs": 2, "type": 3}],
)  # fmt: skip
def test_leagues_without_auto_subs_get_no_block_and_no_error(
    league: FakeSleeperAPI, settings: dict[str, Any]
) -> None:
    _with_settings(league, **settings)
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(["q1", "r1", "0", "0"], [])
    with _api() as api:
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    assert "autoSubs" not in response.json()


def test_a_league_with_auto_subs_reads_its_limit(league: FakeSleeperAPI) -> None:
    _with_settings(league, max_subs=2)
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(["q1", "r1", "w1", "0"], [])
    with _api() as api:
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text


def test_only_a_plain_sleeper_league_gets_a_limit() -> None:
    from ontheclock.lineups.sleeper import _max_subs

    assert _max_subs({"settings": {"max_subs": 2}}) == 2
    assert _max_subs({"settings": {"max_subs": 2, "best_ball": 1}}) is None
    assert _max_subs({"settings": {"max_subs": 2, "type": 3}}) is None
    assert _max_subs({"settings": {"max_subs": 0}}) is None
    assert _max_subs({"settings": "oops"}) is None
    assert _max_subs({}) is None


FLEX_SEATS = (RosterSlot.WR, RosterSlot.FLEX)


def test_a_small_swap_the_page_does_not_list_is_not_in_the_lineup_it_names_subs_for() -> None:
    # The set starter is healthy and a Questionable bench player is a little better: the
    # page says the lineup is fine, and he isn't starting, so no one is covered.
    week = _week(
        [_p("Healthy", "LAT", 12.0), _q("BenchQ", "EAR", 20.0), _p("Third", "LAT", 5)],
        ("Healthy",), ("BenchQ", "Third"), (RosterSlot.WR,),
    )  # fmt: skip
    assert advise(week).fine
    assert _pairs(week) == []
    assert lineup_out(week, KICKOFFS).auto_subs == []


def test_a_questionable_set_starter_is_covered_when_a_small_swap_is_not_listed() -> None:
    week = _week(
        [_q("StartQ", "EAR", 20.0), _p("BenchH", "LAT", 12.9), _p("Third", "LAT", 5)],
        ("StartQ",), ("BenchH", "Third"), (RosterSlot.WR,),
    )  # fmt: skip
    assert advise(week).fine
    assert _pairs(week) == [("StartQ", "BenchH")]


@pytest.mark.parametrize("healthy", [13.0, 12.0])
def test_the_slot_is_where_the_starter_is_set_not_a_fresh_seating(healthy: float) -> None:
    # Q is set at FLEX, H at WR; a running back fits FLEX.
    week = _week(
        [_p("H", "LAT", healthy), _q("Q", "EAR", 22.0), _p("RB", "LAT", 8, Position.RB)],
        ("H", "Q"), ("RB",), FLEX_SEATS,
    )  # fmt: skip
    assert _pairs(week) == [("Q", "RB")]


def test_a_sub_who_does_not_fit_the_slot_the_starter_is_set_in_is_not_named() -> None:
    # Q is set at WR (a fresh seating would put him at FLEX): a running back can't go there.
    week = _week(
        [_q("Q", "EAR", 20.0), _p("H", "LAT", 13), _p("RB", "LAT", 8, Position.RB)],
        ("Q", "H"), ("RB",), FLEX_SEATS,
    )  # fmt: skip
    assert _pairs(week) == []


def test_the_seat_of_a_player_a_change_brings_in_is_the_one_he_replaces() -> None:
    # The change starts WR2 for the Out starter, in his seat; a running back set at FLEX is
    # Questionable and the bench running back fits only FLEX.
    week = _week(
        [
            _p("Gone", "EAR", 10.0, injury="Out"),
            _q("Q", "EAR", 20.0, Position.RB),
            _p("WR2", "LAT", 9.0),
            _p("RB", "LAT", 8, Position.RB),
        ],
        ("Gone", "Q"), ("WR2", "RB"), FLEX_SEATS,
    )  # fmt: skip
    assert advise(week).changes or advise(week).holes
    assert _pairs(week) == [("Q", "RB")]


@pytest.mark.parametrize(
    "starter",
    [
        # Not Questionable, though counted for less (rain).
        _p("a", "EAR", 20.0, share=0.9),
        # Questionable, the inactive list is out (so the number is no longer marked down).
        replace(_q("a"), doubt_settled=True),
        # Questionable and counted in full.
        _p("a", "EAR", 20.0, injury="Questionable", share=1.0),
        # Questionable, doubt settled, and still counted for less (e.g. rain).
        replace(_q("a"), doubt_settled=True, share=0.5),
    ],
)
def test_only_an_open_doubt_gets_a_sub(starter: LivePlayer) -> None:
    week = _week([starter, _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,))
    assert _pairs(week) == []


def test_no_one_is_named_for_a_team_that_is_out_or_in_a_guillotine_league() -> None:
    week = _week([_q("a"), _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,))
    best = advise(week).after
    assert auto_subs(week, best, KICKOFFS)
    assert auto_subs(replace(week, out=True), best, KICKOFFS) == []
    assert auto_subs(replace(week, knockout=Knockout(())), best, KICKOFFS) == []


def test_the_earlier_kickoff_goes_first_not_the_smaller_id() -> None:
    # One sub for two starters of equal worth: the earlier game's starter gets him, though
    # his id sorts later.
    week = _week(
        [_q("a", "LAT"), _q("b", "EAR"), _p("x", "NGT", 9), _p("y", "NGT", 9)],
        ("a", "b"), ("x", "y"), WR2, max_subs=1,
    )  # fmt: skip
    assert _pairs(week) == [("b", "x")]
    two = replace(week, max_subs=2)
    assert _pairs(two) == [("b", "x"), ("a", "y")]


def test_the_answer_carries_the_starters_kickoff() -> None:
    week = _week([_q("a"), _p("b", "LAT", 9)], ("a",), ("b",), (RosterSlot.WR,))
    dumped = lineup_out(week, KICKOFFS).model_dump(mode="json", by_alias=True)
    assert datetime.fromisoformat(dumped["autoSubs"][0]["before"]) == EARLY
    assert dumped["autoSubs"][0]["starter"]["kickoff"] is not None


def test_a_hole_fix_takes_the_seat_of_the_player_he_replaces() -> None:
    # Both starters are Out. The page says to start N1 at FLEX and N2 at WR; a fresh seating
    # would give the narrower WR seat to the better player.
    week = _week(
        [
            _p("G2", "EAR", 10, Position.TE, "Out"),
            _p("G1", "EAR", 10, Position.WR, "Out"),
            _p("N1", "LAT", 9),
            _p("N2", "LAT", 8),
        ],
        ("G2", "G1"), ("N1", "N2"), (RosterSlot.FLEX, RosterSlot.WR),
    )  # fmt: skip
    advice = advise(week)
    assert [(h.slot, h.fix and h.fix.start) for h in advice.holes] == [
        ("FLEX", "N1"),
        ("WR", "N2"),
    ]
    assert advice.after == (("FLEX", "N1"), ("WR", "N2"))


def test_listed_changes_take_the_seats_of_the_players_they_replace() -> None:
    week = _week(
        [_p("S1", "EAR", 3), _p("S2", "EAR", 4), _p("N1", "LAT", 15), _p("N2", "LAT", 14)],
        ("S1", "S2"), ("N1", "N2"), (RosterSlot.FLEX, RosterSlot.WR),
    )  # fmt: skip
    advice = advise(week)
    assert [(c.start, c.sit) for c in advice.changes] == [("N1", "S1"), ("N2", "S2")]
    assert advice.after == (("FLEX", "N1"), ("WR", "N2"))


def test_a_started_player_keeps_his_seat_and_the_other_starter_is_covered() -> None:
    week = _week(
        [_p("L", "THU", 14), _q("Q", "EAR"), _p("b", "LAT", 9)],
        ("L", "Q"), ("b",), WR2, live=Live(started=frozenset({"L"})),
    )  # fmt: skip
    kickoffs = {"EAR": EARLY, "LAT": LATE}
    assert advise(week).after == (("WR", "L"), ("WR", "Q"))
    assert [(s.starter, s.sub) for s in auto_subs(week, advise(week).after, kickoffs)] == [
        ("Q", "b")
    ]
