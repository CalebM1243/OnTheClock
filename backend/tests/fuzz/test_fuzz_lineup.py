"""Property tests: any league's week gives lineup advice that can be followed, and a chance
to win that adds up (issue #2177)."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.advice import Advice, advise
from ontheclock.lineups.league import LineupWeek, Live
from ontheclock.lineups.odds import Spread, win_chance
from ontheclock.lineups.sleeper import sleeper_week
from tests.fuzz.season_strategies import CASE_MS, ME, TIME_LIMIT, DrawnLeague, leagues
from tests.fuzz.strategies import examples

EPS = 1e-6


def week_of(drawn: DrawnLeague, user: str = ME) -> LineupWeek:
    week = sleeper_week(
        league=drawn.league,
        rosters=drawn.rosters,
        users=drawn.users,
        matchups=drawn.matchups,
        week=drawn.week,
        players=drawn.players,
        projections_at=None,
        user_id=user,
    )
    if not drawn.started:
        return week
    live = Live(drawn.started, drawn.share, drawn.scores, scores=True)
    return replace(week, live=live)


def check_advice(week: LineupWeek, advice: Advice) -> None:
    if week.out:
        return
    assert [slot for slot, _ in advice.best] == [s.value for s in week.seats]
    seated = [p for _, p in advice.best if p is not None]
    assert not [p for p, n in Counter(seated).items() if n > 1], "a player twice"
    for slot, player_id in advice.best:
        if player_id is None:
            continue
        assert player_id in week.mine.active, "not on my team"
        player = week.players.get(player_id)
        if player is not None and player_id not in (week.live.started if week.live else ()):
            assert player.position in RosterSlot(slot).eligible, "in a spot he can't fill"
    for odds in (advice.odds_set, advice.odds_best, advice.odds_if_they_fix):
        assert odds is None or 0.0 <= odds <= 1.0
    assert advice.points_best >= advice.points_set - EPS, "advised scores less than set"


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(150), deadline=CASE_MS)
@given(leagues())
def test_every_week_gives_a_lineup_that_can_be_followed(drawn: DrawnLeague) -> None:
    week = week_of(drawn)
    check_advice(week, advise(week))


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(100), deadline=CASE_MS)
@given(leagues(max_teams=8))
def test_the_two_sides_chances_add_up_to_one(drawn: DrawnLeague) -> None:
    mine = week_of(drawn)
    if mine.opponent is None or mine.knockout is not None or mine.best_ball:
        return
    theirs = week_of(drawn, user=f"u{mine.opponent.team_id}")
    a, b = advise(mine).odds_set, advise(theirs).odds_set
    if a is not None and b is not None:
        assert a + b == pytest.approx(1.0, abs=1e-4)


spreads = st.builds(
    Spread,
    mean=st.floats(-1e4, 1e4, allow_nan=False),
    variance=st.floats(0.0, 1e8, allow_nan=False),
)


@settings(max_examples=examples(200), deadline=CASE_MS)
@given(spreads, spreads)
def test_the_win_chance_is_a_chance_and_both_sides_sum_to_one(a: Spread, b: Spread) -> None:
    mine, theirs = win_chance(a, b), win_chance(b, a)
    assert 0.0 <= mine <= 1.0
    assert mine + theirs == pytest.approx(1.0, abs=1e-9)


ODD = st.one_of(
    st.none(), st.booleans(), st.integers(-5, 40), st.text(max_size=3), st.just([]), st.just({})
)


@pytest.mark.timeout(TIME_LIMIT)
@settings(max_examples=examples(150), deadline=CASE_MS)
@given(leagues(max_teams=6), st.data())
def test_a_broken_league_answer_is_refused_and_never_crashes(
    drawn: DrawnLeague, data: st.DataObject
) -> None:
    league, rosters = dict(drawn.league), [dict(r) for r in drawn.rosters]
    target = data.draw(st.sampled_from([league, *rosters]))
    key = data.draw(st.sampled_from(sorted(target)))
    if data.draw(st.booleans()):
        del target[key]
    else:
        target[key] = data.draw(ODD)
    broken = replace(drawn, league=league, rosters=rosters, started=frozenset())
    try:
        week = week_of(broken)
        advise(week)
    except (ValueError, NotFoundError, UnexpectedPayloadError):
        pass  # what the routes turn into words
