"""The facts of one finished week (docs/STORY.md)."""

from __future__ import annotations

import itertools
import random
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.luck.compute import TeamLuck
from ontheclock.rivalry.compute import Game as HistoryGame
from ontheclock.story.facts import (
    StoryBook,
    WeekFacts,
    _awards,
    _race,
    best_swap,
    story_of,
    week_facts,
    with_history,
)
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.whatif import Game, Schedule
from tests.unit.story_helpers import League, league


def book(lg: League, through: int | None = None, **kw: object) -> StoryBook:
    return story_of(
        lg.data,
        lg.schedule,
        lg.names,
        lg.team_names,
        season=2026,
        finished_through=through if through is not None else max(lg.data.weeks),
        **kw,  # type: ignore[arg-type]
    )


def side_by_team(facts: WeekFacts) -> dict[int, object]:
    return {s.team: s for g in facts.games for s in (g.first, g.second)}


# ---------------------------------------------------------------- the games


def test_points_add_up_to_the_starters_and_the_winner_is_first() -> None:
    lg = league(1)
    facts = book(lg).weeks[3]
    assert facts.games
    for g in facts.games:
        for s in (g.first, g.second):
            assert s.points == pytest.approx(sum(p.points for p in s.starters), abs=0.15)
            assert len(s.starters) == 9
            assert len(s.bench) == 6
        assert g.first.points >= g.second.points
        assert g.margin == pytest.approx(g.first.points - g.second.points, abs=0.11)
        assert g.winner == g.first.team
    margins = [g.margin for g in facts.games]
    assert margins == sorted(margins)


def test_a_tie_has_no_winner_and_lists_the_lower_team_first() -> None:
    lg = league(2)
    games = tuple(
        Game(g.week, g.home, g.away, 100.0, 100.0)
        if g.week == 2 and g.home == min(g.home, g.away)
        else g
        for g in lg.schedule.games
    )
    lg.schedule = replace(lg.schedule, games=games)
    facts = book(lg).weeks[2]
    tied = [g for g in facts.games if g.margin == 0]
    assert tied
    for g in tied:
        assert g.winner is None
        assert g.first.team < g.second.team


def test_team_names_never_account_names() -> None:
    lg = league(3)
    lg.team_names = {1: "Sofa Kings"}
    facts = book(lg).weeks[1]
    names = {s.team: s.name for g in facts.games for s in (g.first, g.second)}
    assert names[1] == "Sofa Kings"
    assert all(n == f"Team {t}" for t, n in names.items() if t != 1)


def test_records_after_the_week_are_the_regular_season_record() -> None:
    lg = league(4)
    facts = book(lg).weeks[3]
    for g in facts.games:
        for s in (g.first, g.second):
            assert s.record is not None
            assert s.record.wins + s.record.losses + s.record.ties == 3


def test_a_playoff_week_is_marked_and_does_not_change_the_records() -> None:
    lg = league(5, weeks=6, regular_weeks=4)
    b = book(lg)
    assert not b.weeks[4].playoff
    assert b.weeks[5].playoff
    assert b.weeks[6].playoff
    reg = {t.team: t.record for t in b.weeks[4].table}
    assert {t.team: t.record for t in b.weeks[5].table} == reg
    assert b.weeks[5].playoff_scores_known
    assert all(t.race is None for t in b.weeks[5].table)


def test_teams_without_a_game_are_listed_not_given_a_loss() -> None:
    lg = league(6, weeks=5, regular_weeks=4)
    gone = next(g for g in lg.schedule.games if g.week == 5)
    lg.schedule = replace(lg.schedule, games=tuple(g for g in lg.schedule.games if g != gone))
    facts = book(lg).weeks[5]
    played = {g.first.team for g in facts.games} | {g.second.team for g in facts.games}
    assert set(facts.idle) == set(range(1, 9)) - played
    assert facts.idle
    assert {t.team for t in facts.table} == set(range(1, 9))


@pytest.mark.parametrize("seed", range(6))
def test_a_playoff_week_gives_awards_only_to_teams_with_a_game(seed: int) -> None:
    lg = league(seed, teams=12, weeks=5, regular_weeks=4)
    week5 = [g for g in lg.schedule.games if g.week == 5]
    keep = week5[:4]
    lg.schedule = replace(
        lg.schedule, games=tuple(g for g in lg.schedule.games if g.week != 5 or g in keep)
    )
    facts = book(lg).weeks[5]
    idle = set(facts.idle)
    assert len(idle) == 4
    for a in facts.awards:
        assert not idle & {e.team for e in a.entries}, a.kind
    playing = {t.team for t in facts.table} - idle
    lowest = min(t.points for t in facts.table if t.team in playing and t.points is not None)
    low = next(a for a in facts.awards if a.kind == "low_score")
    assert low.entries[0].points == lowest


def test_a_history_without_playoff_games_says_so() -> None:
    lg = league(7, weeks=6, regular_weeks=4)
    lg.schedule = replace(lg.schedule, games=tuple(g for g in lg.schedule.games if g.week <= 4))
    assert not book(lg, 4).weeks[4].playoff_scores_known


# ---------------------------------------------------------------- the bench


def test_left_on_bench_and_the_best_lineup_match_a_search() -> None:
    lg = league(8)
    facts = book(lg).weeks[2]
    for g in facts.games:
        for s in (g.first, g.second):
            assert s.best_points is not None
            assert s.left_on_bench is not None
            assert s.best_points >= s.points - 0.05
            assert s.left_on_bench == pytest.approx(s.best_points - s.points, abs=0.15) or (
                s.left_on_bench == 0.0
            )
        lost = g.first if g.winner is None else g.second
        if lost.best_lineup_wins:
            assert lost.best_points is not None
            assert lost.best_points > g.first.points


def brute_best_swap(lg: League, week: int, team: int) -> float:
    data = lg.data
    pts = data.points[week]
    lineup = sorted(data.starters[week][team])
    bench = sorted(data.rosters[week][team] - data.starters[week][team])
    seats = data.seats

    def legal(players: list[str]) -> bool:
        for perm in itertools.permutations(range(len(seats)), len(players)):
            if all(
                data.positions[p] in seats[s].eligible for p, s in zip(players, perm, strict=True)
            ):
                return True
        return False

    best = 0.0
    for out in lineup:
        for into in bench:
            new = [into if p == out else p for p in lineup]
            gain = pts[into] - pts[out]
            if gain > best and legal(new):
                best = gain
    return best


def test_the_swap_is_the_biggest_legal_gain() -> None:
    lg = league(9, teams=4, weeks=2)
    facts = book(lg).weeks[1]
    for g in facts.games:
        for s in (g.first, g.second):
            want = brute_best_swap(lg, 1, s.team)
            if want < 0.05:
                assert s.swap is None
            else:
                assert s.swap is not None
                assert s.swap.gain == pytest.approx(want, abs=0.06)


def test_a_swap_can_not_put_a_kicker_in_a_running_back_seat() -> None:
    lg = league(10, teams=2, weeks=1)
    data = lg.data
    kicker = next(p for p, pos in data.positions.items() if pos.value == "K")
    # Give team 1's bench a kicker who outscores everyone: he may only replace a kicker.
    bench_k = "9999"
    data.positions[bench_k] = data.positions[kicker]  # type: ignore[index]
    data.points[1][bench_k] = 99.0  # type: ignore[index]
    lineup = sorted(data.starters[1][1])
    found = best_swap([(p, data.points[1][p]) for p in lineup], [(bench_k, 99.0)], data)
    assert found is not None
    assert data.positions[found[0]].value == "K"


def test_a_swap_that_flips_a_loss_says_so_and_a_win_never_does() -> None:
    lg = league(11, teams=4, weeks=3)
    for w in book(lg).weeks.values():
        for g in w.games:
            assert not (g.first.swap and g.first.swap.flips and g.winner is not None)
            if g.second.swap and g.second.swap.flips:
                assert g.second.points + g.second.swap.gain > g.first.points


def test_unknown_starter_positions_give_no_swap() -> None:
    lg = league(12, teams=2, weeks=1)
    first = sorted(lg.data.starters[1][1])[0]
    del lg.data.positions[first]  # type: ignore[attr-defined]
    facts = book(lg).weeks[1]
    side = next(s for g in facts.games for s in (g.first, g.second) if s.team == 1)
    assert side.swap is None


def test_a_team_with_no_lineup_has_no_bench_numbers() -> None:
    lg = league(13, teams=4, weeks=2)
    lg.data.starters[2][1] = frozenset()  # type: ignore[index]
    facts = book(lg).weeks[2]
    side = next(s for g in facts.games for s in (g.first, g.second) if s.team == 1)
    assert side.best_points is None
    assert side.left_on_bench is None
    assert side.swap is None
    assert not side.best_lineup_wins


# ---------------------------------------------------------------- awards


def award(facts: WeekFacts, kind: str):  # type: ignore[no-untyped-def]
    return next((a for a in facts.awards if a.kind == kind), None)


@given(st.integers(0, 10_000))
@settings(max_examples=40, deadline=None)
def test_awards_agree_with_a_direct_search(seed: int) -> None:
    lg = league(seed, teams=6, weeks=3)
    facts = book(lg).weeks[2]
    scores = {s.team: s.points for g in facts.games for s in (g.first, g.second)}
    high, low = award(facts, "high_score"), award(facts, "low_score")
    assert high
    assert low
    assert {e.team for e in high.entries} == {
        t for t, s in scores.items() if s == max(scores.values())
    }
    assert {e.team for e in low.entries} == {
        t for t, s in scores.items() if s == min(scores.values())
    }
    winners = {g.first.team: g.first.points for g in facts.games if g.winner is not None}
    lucky = award(facts, "luckiest_win")
    assert lucky
    for e in lucky.entries:
        assert e.points == min(winners.values())
        assert e.count == sum(1 for o, s in scores.items() if o != e.team and s > e.points)
    losers = {g.second.team: g.second.points for g in facts.games if g.winner is not None}
    tough = award(facts, "toughest_loss")
    assert tough
    for e in tough.entries:
        assert e.points == max(losers.values())
        assert e.count == sum(1 for o, s in scores.items() if o != e.team and s < e.points)
    top = award(facts, "top_starter")
    assert top
    best = max(p.points for g in facts.games for s in (g.first, g.second) for p in s.starters)
    assert all(e.points == best for e in top.entries)
    bench = award(facts, "left_on_bench")
    most = max(
        (s.left_on_bench or 0.0 for g in facts.games for s in (g.first, g.second)), default=0.0
    )
    if most > 0:
        assert bench
        assert all(e.points == most for e in bench.entries)
    else:
        assert bench is None


def test_a_tie_for_high_score_names_every_team() -> None:
    lg = league(14, teams=4, weeks=1)
    scores = {t: 100.0 for t in range(1, 5)}
    games = tuple(
        Game(1, g.home, g.away, scores[g.home], scores[g.away]) for g in lg.schedule.games
    )
    lg.schedule = replace(lg.schedule, games=games)
    facts = book(lg).weeks[1]
    high = award(facts, "high_score")
    assert high
    assert {e.team for e in high.entries} == {1, 2, 3, 4}
    assert all(g.winner is None for g in facts.games)
    lucky = award(facts, "luckiest_win")
    assert lucky is None  # nobody won


# ---------------------------------------------------------------- table, power, race


def test_the_table_has_every_team_with_a_power_rank_and_luck() -> None:
    facts = book(league(15)).weeks[4]
    assert [t.team for t in facts.table if t.rank is not None] != []
    assert {t.team for t in facts.table} == set(range(1, 9))
    ranks = [t.rank for t in facts.table]
    assert ranks == sorted(ranks)  # type: ignore[type-var]
    assert all(t.expected_wins is not None and t.luck is not None for t in facts.table)
    later, earlier = book(league(15)).weeks[4], book(league(15)).weeks[3]
    prev = {t.team: t.rank for t in earlier.table}
    assert {t.team: t.previous_rank for t in later.table} == prev


def test_a_median_league_counts_the_median_game_and_marks_who_beat_it() -> None:
    lg = league(16, median=True)
    facts = book(lg).weeks[3]
    assert facts.median is not None
    for g in facts.games:
        for s in (g.first, g.second):
            assert s.above_median == (s.points > facts.median + 1e-9)
            assert s.record is not None
            assert s.record.wins + s.record.losses + s.record.ties == 6


def test_a_league_with_no_games_gives_scores_and_awards_only() -> None:
    lg = league(17, games=False)
    facts = book(lg).weeks[2]
    assert not facts.guillotine
    assert not facts.games
    assert not facts.next_games
    kinds = {a.kind for a in facts.awards}
    assert {"high_score", "low_score", "top_starter"} <= kinds
    assert "luckiest_win" not in kinds
    assert "toughest_loss" not in kinds
    assert len(facts.table) == 8
    assert all(t.points is not None for t in facts.table)
    assert all(t.record is None for t in facts.table)


def test_players_carry_what_their_pictures_need() -> None:
    lg = league(18, teams=8, weeks=2)
    plain = book(lg).weeks[1]
    starters = plain.games[0].first.starters
    ids = [p.player_id for p in starters]
    assert all(ids)
    assert len(set(ids)) == len(ids)
    assert all(p.nfl_team is None for p in starters)
    everyone = {p.player_id for g in plain.games for s in (g.first, g.second) for p in s.starters}
    told = story_of(
        lg.data,
        lg.schedule,
        lg.names,
        {t: f"Team {t}" for t in range(1, 9)},
        season=2026,
        finished_through=2,
        nfl_teams={p: "BUF" for p in everyone if p},
    ).weeks[1]
    assert all(p.nfl_team == "BUF" for p in told.games[0].first.starters)
    top = award(told, "top_starter")
    assert top is not None
    assert all(e.player_id in everyone and e.nfl_team == "BUF" for e in top.entries)
    high = award(told, "high_score")
    assert high is not None
    assert all(e.player_id is None and e.nfl_team is None for e in high.entries)


def test_odd_team_counts_and_byes() -> None:
    lg = league(18, teams=7, weeks=4)
    facts = book(lg).weeks[2]
    assert len(facts.games) == 3
    assert len(facts.idle) == 1


def test_a_week_nobody_scored_has_no_facts() -> None:
    lg = league(19, weeks=3)
    assert week_facts(9, lg.data, lg.schedule, lg.names, {}, season=2026) is None


def test_only_finished_weeks_get_facts_and_later_games_cannot_leak() -> None:
    lg = league(20, weeks=6)
    b3 = book(lg, 3)
    assert b3.finished == [1, 2, 3]
    b6 = book(lg, 6)
    assert b3.weeks[3] == replace(b6.weeks[3], next_games=b3.weeks[3].next_games)


def test_next_games_come_from_the_pairings_given() -> None:
    lg = league(21)
    b = book(lg, 4, upcoming={5: [(2, 7), (1, 3)]})
    nxt = b.weeks[4].next_games
    assert [(n.first, n.second) for n in nxt] == [(1, 3), (2, 7)]
    assert nxt[0].first_record is not None
    assert not book(lg, 4).weeks[4].next_games


def certainly_in_or_out(lg: League, week: int, rng: random.Random) -> None:
    """Play out the weeks left at random: a team called in must finish in the top k on
    wins even if every tie goes against it, a team called out must finish below them."""
    sched = lg.schedule
    luck_wins = {
        t.team: t.record.wins + t.record.ties / 2
        for t in book(lg, week).weeks[week].table
        if t.record
    }
    facts = book(lg, week).weeks[week]
    calls = {t.team: t.race for t in facts.table if t.race}
    k = sched.playoff_teams
    assert k is not None
    left = sched.regular_weeks - week
    teams = sorted(luck_wins)
    for _ in range(30):
        wins = dict(luck_wins)
        for _w in range(left):
            order = teams[:]
            rng.shuffle(order)
            for a, b in zip(order[::2], order[1::2], strict=False):
                wins[a if rng.random() < 0.5 else b] += 1
        for t, call in calls.items():
            above = sum(1 for o in teams if o != t and wins[o] > wins[t])
            tied_or_above = sum(1 for o in teams if o != t and wins[o] >= wins[t])
            if call == "in":
                assert tied_or_above < k, (t, wins)
            else:
                assert above >= k, (t, wins)


@given(st.integers(0, 5000), st.integers(2, 6))
@settings(max_examples=40, deadline=None)
def test_certainly_in_or_out_is_never_contradicted(seed: int, week: int) -> None:
    lg = league(seed, teams=8, weeks=8, regular_weeks=8)
    certainly_in_or_out(lg, week, random.Random(seed))  # noqa: S311


def test_the_race_names_teams_late_in_a_season() -> None:
    lg = league(22, teams=8, weeks=10, regular_weeks=10)
    assert any(t.race for t in book(lg, 9).weeks[9].table)
    assert not any(t.race for t in book(lg, 1).weeks[1].table)


def test_no_race_is_certain_where_division_winners_get_in() -> None:
    lg = league(22, teams=8, weeks=10, regular_weeks=10)
    told = story_of(
        lg.data, lg.schedule, lg.names, lg.team_names,
        season=2026, finished_through=9, by_record=False,
    )  # fmt: skip
    assert not any(t.race for t in told.weeks[9].table)


def test_the_race_needs_the_playoff_size() -> None:
    lg = league(23, playoff_teams=None, weeks=6)
    assert not any(t.race for t in book(lg).weeks[5].table)
    assert _race({}, lg.schedule, 3) == {}


def tl(team: int, wins: int, ties: int = 0) -> TeamLuck:
    return TeamLuck(team, wins, 0, ties, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, ())


def race_rules(k: int, *, median: bool = False, regular: int = 10) -> Schedule:
    return Schedule((), regular, k, median)


def test_a_team_with_exactly_k_teams_out_of_its_reach_is_out_and_with_one_fewer_is_not() -> None:
    # Nothing left to play; k = 2. Team 3 has 3 wins, team 4 ties it, 1 and 2 are above.
    luck = {t.team: t for t in (tl(1, 9), tl(2, 8), tl(3, 3), tl(4, 3), tl(5, 1))}
    assert _race(luck, race_rules(2), 10)[3] == "out"
    # Only one team (1) above team 3: it still has a team level with it and two behind
    # it could not catch up, so it is neither in nor out.
    luck = {t.team: t for t in (tl(1, 9), tl(2, 3), tl(3, 3), tl(4, 3), tl(5, 1))}
    assert 3 not in _race(luck, race_rules(2), 10)


def test_a_median_league_has_two_games_a_week_left() -> None:
    # Week 9 of 10 done, k = 1. With the median game each team can still win two more:
    # the one with 6 wins can reach the leader's 8, so nobody is in and only the 0 is out.
    luck = {t.team: t for t in (tl(1, 8), tl(2, 6), tl(3, 0))}
    assert _race(luck, race_rules(1, median=True), 9) == {3: "out"}
    # One game a week: the leader is already in and team 2 is out.
    assert _race(luck, race_rules(1), 9) == {1: "in", 2: "out", 3: "out"}


def test_a_tie_counts_as_half_a_win_in_the_race() -> None:
    # Teams 1 (6 wins) and 2 (5 wins, 2 ties) are level at 6; team 3 has 5 and is out.
    luck = {t.team: t for t in (tl(1, 6), tl(2, 5, 2), tl(3, 5))}
    assert _race(luck, race_rules(1), 10) == {3: "out"}


def test_a_game_after_the_finished_weeks_leaves_no_trace_in_the_facts() -> None:
    lg = league(24, weeks=6, regular_weeks=4)
    b4, b6 = book(lg, 4), book(lg, 6)
    assert b4.weeks[4].playoff_scores_known is False
    assert b6.weeks[6].playoff_scores_known is True
    assert b4.weeks[4].table == book(lg, 4).weeks[4].table
    # The regular season's last week reads the same whether or not later weeks have games.
    assert b4.weeks[4] == replace(
        b6.weeks[4], next_games=b4.weeks[4].next_games, playoff_scores_known=False
    )


def test_a_very_close_game_keeps_the_hundredths() -> None:
    lg = league(25, weeks=1)
    first = lg.schedule.games[0]
    close = replace(first, home_score=112.72, away_score=112.68)
    lg.schedule = replace(lg.schedule, games=(close, *lg.schedule.games[1:]))
    g = next(
        x
        for x in book(lg).weeks[1].games
        if {x.first.team, x.second.team} == {first.home, first.away}
    )
    assert g.margin == 0.04
    assert (g.first.points, g.second.points) == (112.72, 112.68)


# ---------------------------------------------------------------- head-to-head history


def hist(*rows: tuple[int, int, int, int, float, float]) -> list[HistoryGame]:
    return [HistoryGame(*r) for r in rows]


def test_series_counts_meetings_the_run_and_the_run_it_ended() -> None:
    lg = league(24, teams=4, weeks=3)
    facts = book(lg).weeks[3]
    g = facts.games[0]
    a, b = sorted((g.first.team, g.second.team))
    first_won = g.first.team == a
    past = [(2024, w, a, b, 90.0, 100.0) for w in (1, 2, 3)] + [(2025, 1, a, b, 90.0, 100.0)]
    now = (
        2026,
        3,
        a,
        b,
        g.first.points if first_won else g.second.points,
        g.second.points if first_won else g.first.points,
    )
    out = with_history(facts, hist(*past, now))
    s = out.games[0].series
    assert s is not None
    if g.winner == a:
        assert (s.first_wins, s.second_wins) == (1, 4)
        assert s.run_before == 4 * -1
        assert s.run_after == 1
        assert s.ended_run == 4
    else:
        assert (s.first_wins, s.second_wins) == (4, 1)
        assert s.run_before == 4
        assert s.run_after == -1
        assert s.ended_run == 0


def test_a_game_missing_from_the_history_gets_no_record() -> None:
    lg = league(25, teams=4, weeks=3)
    facts = book(lg).weeks[3]
    out = with_history(facts, hist((2024, 1, 1, 2, 80.0, 90.0)))
    assert all(g.series is None for g in out.games if {g.first.team, g.second.team} != {1, 2})


def test_no_history_changes_nothing_and_playoffs_get_none() -> None:
    lg = league(26, weeks=6, regular_weeks=4)
    facts = book(lg).weeks[5]
    assert with_history(facts, []) is facts
    games = [
        (2026, g.week, g.first.team, g.second.team, g.first.points, g.second.points)
        for g in facts.games
    ]
    assert all(g.series is None for g in with_history(facts, hist(*games)).games)


def test_next_game_series_counts_through_this_week_only() -> None:
    lg = league(27, teams=4, weeks=3)
    facts = book(lg, 3, upcoming={4: [(1, 2)]}).weeks[3]
    out = with_history(
        facts,
        hist((2025, 5, 1, 2, 100.0, 90.0), (2026, 2, 1, 2, 80.0, 90.0), (2026, 4, 1, 2, 99.0, 1.0)),
    )
    s = out.next_games[0].series
    assert s is not None
    assert (s.first_wins, s.second_wins, s.run_after) == (1, 1, -1)


def test_a_week_nobody_can_win_an_award_in_has_none() -> None:
    """A playoff week whose teams with a game have all been emptied (issue #2177): it gave
    a crash, not a week without awards."""
    data = SeasonData(seats=(), positions={}, rosters={}, points={}, replacement={})
    assert _awards((), {}, {}, 15, data, {}, {}, {}) == ()
