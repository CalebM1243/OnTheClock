"""Title odds once the playoffs start (issue #949): the bracket and the chances. Pure."""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from typing import Any, ClassVar

import pytest

from ontheclock.playoffodds.bracket import (
    EXACT_TEAMS,
    Field,
    Forecast,
    Game,
    Parsed,
    beat_chance,
    field_from_seeds,
    field_from_sleeper,
    round_name,
    title_odds,
    win_this_round,
)

SEED = {t: t - 1 for t in range(1, 11)}


def level(_team: int, _r: int) -> tuple[float, float]:
    return 100.0, 800.0


def by_seed(means: dict[int, float], var: float = 800.0) -> Forecast:
    def forecast(team: int, _r: int) -> tuple[float, float]:
        return means.get(team, 100.0), var

    return forecast


def six_team_bracket(
    *, w1: int | None = None, w2: int | None = None, final: int | None = None
) -> list[dict[str, Any]]:
    """Sleeper's six-team winners bracket: 1 and 2 rest, 3v6 and 4v5, then 1 plays the
    winner of 4v5 and 2 the winner of 3v6, then the final (and a third-place game)."""
    return [
        {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": w1, "l": None},
        {"r": 1, "m": 2, "t1": 4, "t2": 5, "w": w2, "l": None},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}, "w": None, "l": None},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}, "w": None, "l": None},
        {
            "r": 3, "m": 5, "t1": None, "t2": None, "t1_from": {"w": 3}, "t2_from": {"w": 4},
            "w": final, "l": None, "p": 1,
        },
        {
            "r": 3, "m": 6, "t1": None, "t2": None, "t1_from": {"l": 3}, "t2_from": {"l": 4},
            "w": None, "l": None, "p": 3,
        },
    ]  # fmt: skip


def sleeper(raw: object, *, reseed: bool = False, weeks: Sequence[int] = ()) -> Parsed:
    return field_from_sleeper(raw, seed=SEED, reseed=reseed, week_counts=weeks)


def seeded(
    n: int,
    results: Sequence[dict[int, float]] = (),
    *,
    weeks: Sequence[int] = (),
    reseed: bool = False,
) -> Parsed:
    return field_from_seeds(
        list(range(1, n + 1)),
        playoff_teams=n,
        week_counts=weeks,
        reseed=reseed,
        results=results,
    )


def pairs(field: Field) -> list[set[int | None]]:
    return [{g.a, g.b} for g in field.games]


class TestTheOdds:
    def test_two_level_teams_are_even(self) -> None:
        field = Field((Game(1, 2),), 0, 1, SEED)
        assert title_odds(field, level) == pytest.approx({1: 0.5, 2: 0.5})

    def test_four_level_teams_have_a_quarter_each(self) -> None:
        field = Field((Game(1, 4), Game(2, 3)), 0, 2, SEED)
        odds = title_odds(field, level)
        assert odds == pytest.approx({1: 0.25, 2: 0.25, 3: 0.25, 4: 0.25})

    def test_six_level_teams_the_byes_have_a_quarter_the_rest_an_eighth(self) -> None:
        parsed = sleeper(six_team_bracket(), weeks=(1, 1, 1))
        assert parsed.champion is None
        assert parsed.field is not None
        odds = title_odds(parsed.field, level)
        assert odds[1] == pytest.approx(0.25)
        assert odds[2] == pytest.approx(0.25)
        for team in (3, 4, 5, 6):
            assert odds[team] == pytest.approx(0.125)
        assert sum(odds.values()) == pytest.approx(1.0)

    def test_a_seven_point_edge_is_57_percent_in_one_week(self) -> None:
        spread = 0.22 * 127.0
        field = Field((Game(1, 2),), 0, 1, SEED)

        def forecast(team: int, _r: int) -> tuple[float, float]:
            return (128.0 if team == 1 else 121.0), spread**2

        assert beat_chance(field, forecast, 0, 1, 2) == pytest.approx(0.57, abs=0.005)
        assert title_odds(field, forecast)[1] == pytest.approx(0.57, abs=0.005)

    def test_a_two_week_game_adds_the_edge_and_the_variance(self) -> None:
        field = Field((Game(1, 2),), 0, 1, SEED, week_counts=(2,))
        one = beat_chance(field, lambda t, r: (128.0 if t == 1 else 121.0, 784.0), 0, 1, 2)
        two = beat_chance(field, lambda t, r: (256.0 if t == 1 else 242.0, 1568.0), 0, 1, 2)
        assert one < two  # the same weekly edge over two weeks is worth more
        assert two == pytest.approx(0.5987, abs=0.001)
        # week one already played: its points count and add no variance
        half = beat_chance(field, lambda t, r: (256.0 if t == 1 else 242.0, 784.0), 0, 1, 2)
        assert two < half

    def test_a_decided_game_is_certain_and_the_loser_is_out(self) -> None:
        field = Field((Game(1, 2, winner=2),), 0, 1, SEED)
        assert title_odds(field, level) == {2: 1.0}

    def test_teams_that_are_out_are_left_out_and_the_rest_add_to_one(self) -> None:
        parsed = sleeper(six_team_bracket(w1=6, w2=4), weeks=(1, 1, 1))
        assert parsed.field is not None
        odds = title_odds(parsed.field, by_seed({}))
        assert set(odds) == {1, 2, 4, 6}
        assert sum(odds.values()) == pytest.approx(1.0)
        assert round_name(parsed.field) == "semifinals"
        assert parsed.out == {3: 0, 5: 0}

    def test_a_tie_goes_to_the_better_seed_when_nothing_is_uncertain(self) -> None:
        field = Field((Game(2, 1),), 0, 1, SEED)
        assert beat_chance(field, lambda t, r: (100.0, 0.0), 0, 1, 2) == 1.0
        assert beat_chance(field, lambda t, r: (100.0, 0.0), 0, 2, 1) == 0.0
        assert beat_chance(field, lambda t, r: (90.0 if t == 1 else 100.0, 0.0), 0, 1, 2) == 0.0

    def test_a_star_out_lowers_the_week_in_full_and_later_weeks_by_a_share(self) -> None:
        field = Field((Game(1, 2),), 0, 2, SEED)

        def forecast(team: int, r: int) -> tuple[float, float]:
            # Team 1 loses a 20-point man: all of it this round, a third of it the next.
            return (100.0 - (20.0 if r == 0 else 6.6)) if team == 1 else 100.0, 800.0

        assert beat_chance(field, forecast, 0, 1, 2) < beat_chance(field, forecast, 1, 1, 2) < 0.5

    def test_win_this_round_names_the_opponent_and_a_bye(self) -> None:
        parsed = sleeper(six_team_bracket(), weeks=(1, 1, 1))
        assert parsed.field is not None
        this = win_this_round(parsed.field, by_seed({3: 120.0}))
        assert this[1] == (None, 1.0)
        assert this[2] == (None, 1.0)
        assert this[3][0] == 6
        assert this[3][1] > 0.5
        assert this[6][1] == pytest.approx(1 - this[3][1])

    def test_a_decided_game_shows_as_won_or_lost(self) -> None:
        field = Field((Game(1, 2, winner=2),), 0, 1, SEED)
        assert win_this_round(field, level) == {1: (2, 0.0), 2: (1, 1.0)}

    def test_a_bigger_reseeding_field_is_drawn_the_same_every_time(self) -> None:
        assert EXACT_TEAMS == 8
        teams = list(range(1, 11))
        games = tuple(Game(teams[i], teams[-1 - i]) for i in range(5))
        field = Field(games, 0, 4, SEED, reseed=True)
        a = title_odds(field, by_seed({t: 110.0 - t for t in teams}))
        b = title_odds(field, by_seed({t: 110.0 - t for t in teams}))
        assert a == b
        assert sum(a.values()) == pytest.approx(1.0)
        assert a[1] > a[6]

    def test_a_reseeding_field_of_eight_is_followed_path_by_path(self) -> None:
        games = (Game(1, 8), Game(4, 5), Game(2, 7), Game(3, 6))
        reseeded = Field(games, 0, 3, SEED, reseed=True)
        fixed = Field(games, 0, 3, SEED, reseed=False)
        forecast = by_seed({t: 120.0 - 4 * t for t in range(1, 9)})
        a, b = title_odds(reseeded, forecast), title_odds(fixed, forecast)
        assert sum(a.values()) == pytest.approx(1.0)
        assert sum(b.values()) == pytest.approx(1.0)
        assert a != b
        # equal teams: reseeding changes nothing about who is likely
        assert title_odds(reseeded, level) == pytest.approx(title_odds(fixed, level))


class TestReseedAndTheRules:
    ROUND_ONE: ClassVar[dict[int, float]] = {
        1: 9.0,
        8: 0.0,
        4: 9.0,
        5: 0.0,
        3: 0.0,
        6: 9.0,
        2: 9.0,
        7: 0.0,
    }

    def test_reseeding_changes_the_second_round_pairs(self) -> None:
        fixed = seeded(8, [self.ROUND_ONE], weeks=(1, 1, 1)).field
        reseeded = seeded(8, [self.ROUND_ONE], weeks=(1, 1, 1), reseed=True).field
        assert fixed is not None
        assert reseeded is not None
        assert pairs(fixed) == [{1, 4}, {6, 2}]  # the bracket's own meeting
        assert pairs(reseeded) == [{1, 6}, {2, 4}]  # best seed left against the worst
        assert pairs(fixed) != pairs(reseeded)

    @pytest.mark.parametrize(
        ("n", "first", "name"),
        [
            (4, [{1, 4}, {2, 3}], "semifinals"),
            (5, [{1, None}, {4, 5}, {2, None}, {3, None}], "quarterfinals"),
            (6, [{1, None}, {4, 5}, {2, None}, {3, 6}], "quarterfinals"),
            (7, [{1, None}, {4, 5}, {2, 7}, {3, 6}], "quarterfinals"),
            (8, [{1, 8}, {4, 5}, {2, 7}, {3, 6}], "quarterfinals"),
        ],
    )
    def test_four_to_eight_teams_with_byes(
        self, n: int, first: list[set[int | None]], name: str
    ) -> None:
        parsed = seeded(n)
        assert parsed.champion is None
        assert parsed.field is not None
        assert pairs(parsed.field) == first
        odds = title_odds(parsed.field, level)
        assert sum(odds.values()) == pytest.approx(1.0)
        assert round_name(parsed.field) == name

    def test_rounds_of_two_weeks_and_a_two_week_final(self) -> None:
        field = seeded(4, weeks=(1, 2)).field
        assert field is not None
        assert field.weeks_in(0) == 1
        assert field.weeks_in(1) == 2
        long = seeded(4, weeks=(2, 2)).field
        assert long is not None
        assert long.weeks_in(0) == 2
        assert long.weeks_in(1) == 2

    def test_a_finished_bracket_names_its_champion(self) -> None:
        parsed = seeded(4, [{1: 5, 4: 1, 2: 3, 3: 4}, {1: 9, 3: 2}])
        assert parsed.field is None
        assert parsed.champion == 1
        assert parsed.out == {4: 0, 2: 0, 3: 1}
        assert round_name(parsed.field) == "done"

    def test_a_tied_round_goes_to_the_higher_seed(self) -> None:
        parsed = seeded(4, [{1: 5, 4: 5, 2: 7, 3: 7}])
        assert parsed.field is not None
        assert pairs(parsed.field) == [{1, 2}]

    def test_the_teams_out_say_which_round_they_lost_in(self) -> None:
        parsed = seeded(6, [{4: 5, 5: 9, 3: 9, 6: 1}])
        assert parsed.out == {4: 0, 6: 0}


class TestSleeperBracket:
    def test_a_third_place_game_is_ignored(self) -> None:
        field = sleeper(six_team_bracket(w1=6, w2=4)).field
        assert field is not None
        assert {t for g in field.games for t in (g.a, g.b) if t} == {1, 2, 4, 6}
        assert pairs(field) == [{1, 4}, {2, 6}]

    def test_the_championship_is_found_without_the_marker(self) -> None:
        raw = six_team_bracket()
        for g in raw:
            g.pop("p", None)
        field = sleeper(raw).field
        assert field is not None
        assert field.round_index == 0
        assert field.rounds == 3

    def test_a_consolation_bracket_game_is_never_followed(self) -> None:
        raw = [*six_team_bracket(), {"r": 1, "m": 7, "t1": 9, "t2": 10, "w": None, "l": None}]
        field = sleeper(raw).field
        assert field is not None
        assert 9 not in field.teams()

    def test_a_hand_changed_pairing_is_followed(self) -> None:
        raw = six_team_bracket(w1=6, w2=4)
        raw[2]["t1"], raw[3]["t1"] = 2, 1  # the commissioner swapped the byes' opponents
        field = sleeper(raw).field
        assert field is not None
        assert pairs(field) == [{2, 4}, {1, 6}]

    def test_a_decided_final_is_the_champion(self) -> None:
        parsed = sleeper(six_team_bracket(w1=6, w2=4, final=4))
        assert parsed.field is None
        assert parsed.champion == 4

    def test_round_two_is_the_current_round_after_round_one(self) -> None:
        raw = six_team_bracket(w1=6, w2=4)
        raw[2]["t2"], raw[3]["t2"] = 4, 6  # Sleeper fills in the teams as rounds finish
        field = sleeper(raw).field
        assert field is not None
        assert field.round_index == 1
        assert round_name(field) == "semifinals"

    def test_a_decided_game_in_the_round_is_certain(self) -> None:
        raw = six_team_bracket(w1=6, w2=4)
        raw[2].update(t2=4, w=1)
        raw[3]["t2"] = 6
        field = sleeper(raw).field
        assert field is not None
        odds = title_odds(field, level)
        assert odds[1] == pytest.approx(0.5)
        assert 4 not in odds
        assert odds[2] == pytest.approx(0.25)
        assert odds[6] == pytest.approx(0.25)

    @pytest.mark.parametrize("raw", [None, [], {}, "x", [{"m": "a"}], [{"m": 1, "r": 1}], [1, 2]])
    def test_an_answer_that_is_not_a_bracket_is_refused(self, raw: object) -> None:
        with pytest.raises(ValueError, match=r"."):
            sleeper(raw)

    def test_a_game_that_names_a_missing_feeder_is_refused(self) -> None:
        raw = [{"r": 2, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1}]
        with pytest.raises(ValueError, match="does not list"):
            sleeper(raw)

    def test_a_loop_in_the_links_does_not_hang(self) -> None:
        raw = [
            {"r": 2, "m": 1, "t1_from": {"w": 2}, "t2_from": {"w": 2}, "p": 1},
            {"r": 1, "m": 2, "t1_from": {"w": 1}, "t2": 5, "t1": None},
        ]
        with contextlib.suppress(ValueError):
            sleeper(raw)


def test_round_names() -> None:
    def mk(i: int, n: int) -> Field:
        return Field((Game(1, 2),), i, n, SEED)

    assert [round_name(mk(i, 3)) for i in range(3)] == ["quarterfinals", "semifinals", "final"]
    assert round_name(mk(0, 4)) == "round 1"
    assert round_name(None) == "done"


def test_settling_a_round_keeps_the_pairings_and_sends_the_winners_on() -> None:
    from ontheclock.playoffodds.bracket import Field, Game, Parsed, settle_round

    seed = {t: i for i, t in enumerate([4, 3, 2, 1])}
    field = Field((Game(4, 2), Game(3, 1)), 0, 2, seed)
    got = settle_round(Parsed(field, None, {}), {4: 80.0, 2: 100.0, 3: 120.0, 1: 130.0})
    assert got.out == {4: 0, 3: 0}
    assert got.field is not None
    assert got.field.round_index == 1
    assert got.field.games == (Game(2, 1),)
    # a tie goes to the higher seed, and the final decides the champion
    final = settle_round(got, {2: 100.0, 1: 100.0})
    assert final.field is None
    assert final.champion == 2  # seed 2 is better than seed 3 (team 1)
    assert final.out[1] == 1


def test_settling_keeps_a_game_the_platform_decided_and_a_bye() -> None:
    from ontheclock.playoffodds.bracket import Field, Game, Parsed, settle_round

    seed = {t: i for i, t in enumerate([1, 2, 3, 4])}
    field = Field((Game(1, None), Game(3, 4, winner=4)), 0, 2, seed)
    got = settle_round(Parsed(field, None, {}), {})
    assert got.out == {3: 0}
    assert got.field is not None
    assert got.field.games == (Game(1, 4),)
    assert settle_round(Parsed(None, 7, {}), {}).champion == 7


def test_settling_sends_the_winners_on_best_seed_against_worst_in_a_reseeding_bracket() -> None:
    from ontheclock.playoffodds.bracket import Field, Game, Parsed, settle_round

    seed = {t: t for t in range(8)}
    games = (Game(0, 7), Game(3, 4), Game(1, 6), Game(2, 5))
    scored = {t: 100.0 - t for t in range(8)} | {7: 200.0}  # 7 upsets 0
    for reseed, expected in ((True, {(1, 7), (2, 3)}), (False, {(7, 3), (1, 2)})):
        got = settle_round(Parsed(Field(games, 0, 3, seed, reseed), None, {}), scored)
        assert got.field is not None
        assert {frozenset((g.a, g.b)) for g in got.field.games} == {
            frozenset(pair) for pair in expected
        }


def test_an_odd_bracket_whose_games_feed_each_other_is_refused_at_once() -> None:
    from ontheclock.playoffodds.bracket import field_from_sleeper

    seed = {t: t for t in range(1, 5)}
    loop = [
        {"r": 2, "m": 1, "t1_from": {"w": 2}, "t2_from": {"w": 2}, "w": None, "p": 1},
        {"r": 1, "m": 2, "t1_from": {"w": 1}, "t2_from": {"w": 1}, "w": None},
    ]
    with pytest.raises(ValueError, match="feeds two others"):
        field_from_sleeper(loop, seed=seed, reseed=False, week_counts=(1, 1))
    # a chain of games that each feed the one above twice (22 games would take seconds)
    chain = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "w": None}] + [
        {"r": 1, "m": m, "t1_from": {"w": m - 1}, "t2_from": {"w": m - 1}, "w": None}
        for m in range(2, 61)
    ]
    chain[-1]["p"] = 1
    with pytest.raises(ValueError, match="feeds two others"):
        field_from_sleeper(chain, seed=seed, reseed=False, week_counts=(1,))
