"""The playoffs as a drawn bracket (issue #2037): made-up leagues of 4, 6 and 8 teams."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.playoffodds.bracket import (
    field_from_seeds,
    field_from_sleeper,
    settle_round,
    win_this_round,
)
from ontheclock.playoffodds.rounds import BracketRound, RoundClock, draw_rounds
from tests.unit.test_title_odds_report import _bracket, _get, _league


def _clock(rounds: int, *, played: int = 0, weeks: int = 1) -> RoundClock:
    return RoundClock(
        name=lambda r: f"round {r + 1}",
        weeks=lambda r: tuple(range(15 + r * weeks, 15 + (r + 1) * weeks)),
        weeks_played=lambda r: max(min(played - r * weeks, weeks), 0),
        points=lambda team, r: 100.0 + team + r / 100,
    )


def _draw(parsed: Any, rounds: int, *, reseed: bool = False, **clock: Any) -> tuple[Any, ...]:
    return draw_rounds(
        parsed,
        rounds=rounds,
        seed={t: t - 1 for t in range(1, 9)},
        reseed=reseed,
        clock=_clock(rounds, **clock),
        chances={1: 0.75, 8: 0.25},
    )


def _pairs(round_: BracketRound) -> list[tuple[int | None, int | None, int | None]]:
    return [(g.a.team, None if g.b is None else g.b.team, g.winner) for g in round_.games]


def _rebuilt(teams: int, *results: dict[int, float], reseed: bool = False, weeks: int = 1) -> Any:
    rounds = 2 if teams == 4 else 3
    return field_from_seeds(
        list(range(1, 9)),
        playoff_teams=teams,
        week_counts=(weeks,) * rounds,
        reseed=reseed,
        results=results,
    )


def test_four_teams_before_a_game_name_who_the_final_waits_on() -> None:
    semis, final = _draw(_rebuilt(4), 2)
    assert _pairs(semis) == [(1, 4, None), (2, 3, None)]
    assert (semis.current, final.current) == (True, False)
    assert [g.a.seed for g in semis.games] == [1, 2]
    assert semis.games[0].a.chance == 0.75
    assert semis.games[0].a.points is None
    (game,) = final.games
    assert game.b is not None
    assert (game.a.team, game.b.team) == (None, None)
    assert (game.a.either, game.b.either) == ((1, 4), (2, 3))


def test_a_round_played_keeps_its_points_and_sends_the_winners_on() -> None:
    parsed = _rebuilt(4, {1: 90, 4: 120, 2: 100, 3: 80})
    semis, final = _draw(parsed, 2, played=1)
    assert _pairs(semis) == [(1, 4, 4), (2, 3, 2)]
    assert semis.games[0].a.points == 101.0
    assert semis.games[0].a.chance is None
    assert _pairs(final) == [(4, 2, None)]
    assert final.current


def test_six_teams_rest_the_top_two_and_feed_them_to_the_semifinals() -> None:
    quarters, semis, final = _draw(_rebuilt(6), 3)
    byes = [g.a.team for g in quarters.games if g.b is None]
    assert byes == [1, 2]
    assert [g.a.team for g in semis.games] == [1, 2]
    assert all(g.b is not None and g.b.team is None and len(g.b.either) == 2 for g in semis.games)
    assert final.games[0].a.either == ()


def test_eight_teams_draw_three_rounds_through_to_a_champion() -> None:
    first = {t: 200.0 - t for t in range(1, 9)}
    parsed = _rebuilt(8, first, first, first)
    assert parsed.champion == 1
    rounds = _draw(parsed, 3, played=3)
    assert [len(r.games) for r in rounds] == [4, 2, 1]
    assert rounds[-1].games[0].winner == 1
    assert not any(r.current for r in rounds)


def test_a_reseeding_league_leaves_later_pairings_open() -> None:
    quarters, semis, final = _draw(_rebuilt(8, reseed=True), 3, reseed=True)
    assert len(quarters.games) == 4
    assert all(g.a.team is None and g.a.either == () for g in semis.games)
    assert final.games[0].a.team is None


def test_a_two_week_round_says_how_far_it_is() -> None:
    semis, final = _draw(_rebuilt(4, weeks=2), 2, played=1, weeks=2)
    assert (semis.weeks, semis.weeks_played) == ((15, 16), 1)
    assert semis.games[0].a.points == 101.0
    assert final.weeks == (17, 18)


def test_a_hand_changed_sleeper_pairing_is_drawn_as_sleeper_has_it() -> None:
    raw = _bracket((None, None))
    raw[0].update(t1=4, t2=2)
    raw[1].update(t1=3, t2=1)
    seed = {4: 0, 3: 1, 2: 2, 1: 3}
    parsed = field_from_sleeper(raw, seed=seed, reseed=False, week_counts=(1, 1))
    semis, _ = _draw(parsed, 2)
    assert _pairs(semis) == [(1, 3, None), (2, 4, None)]  # the better seed first


def test_a_finished_sleeper_bracket_keeps_every_round() -> None:
    seed = {4: 0, 3: 1, 2: 2, 1: 3}
    raw = _bracket((4, 3), final=3)
    parsed = field_from_sleeper(raw, seed=seed, reseed=False, week_counts=(1, 1))
    semis, final = _draw(parsed, 2, played=2)
    assert _pairs(semis) == [(1, 4, 4), (2, 3, 3)]
    assert _pairs(final) == [(4, 3, 3)]


def test_settling_keeps_the_round_it_settled() -> None:
    before = _rebuilt(4)
    after = settle_round(before, {1: 50, 4: 60, 2: 70, 3: 40})
    assert [(g.a, g.b, g.winner) for g in after.played[0]] == [(1, 4, 4), (2, 3, 2)]
    assert before.field is not None
    assert set(win_this_round(before.field, lambda t, r: (100.0, 1.0))) == {1, 2, 3, 4}


def test_rounds_the_bracket_doesnt_name_are_not_drawn() -> None:
    parsed = _rebuilt(4, {1: 90, 4: 120, 2: 100, 3: 80})
    without = type(parsed)(parsed.field, parsed.champion, parsed.out)
    assert _draw(without, 2, played=1) == ()


def test_the_route_sends_the_rounds_with_the_same_chances(fake_sleeper: Any) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))
    bracket = _get(fake_sleeper)["bracket"]
    teams = {t["team"]: t for t in bracket["teams"]}
    semis, final = bracket["rounds"]
    assert bracket["reseed"] is False
    assert (semis["name"], semis["weeks"], semis["current"]) == ("semifinals", [4], True)
    for game in semis["games"]:
        for side in (game["a"], game["b"]):
            assert side["chance"] == pytest.approx(teams[side["team"]]["winThis"])
    assert final["games"][0]["a"]["either"] == [4, 1]


def test_the_route_draws_a_played_semifinal(fake_sleeper: Any) -> None:
    _league(
        fake_sleeper,
        week=5,
        semi_points={4: 80.0, 1: 130.0, 3: 120.0, 2: 100.0},
        bracket=_bracket((1, 3)),
    )
    semis, final = _get(fake_sleeper)["bracket"]["rounds"]
    assert semis["games"][0]["winner"] == 1
    assert semis["games"][0]["b"]["points"] == 130.0
    assert [final["games"][0]["a"]["team"], final["games"][0]["b"]["team"]] == [1, 3]


@pytest.mark.parametrize("teams", [4, 6, 8])
def test_a_rebuilt_bracket_draws_every_round_to_the_champion(teams: int) -> None:
    """ESPN and hand-rebuilt brackets: each week settled is kept for the drawing."""
    parsed = _rebuilt(teams)
    rounds = 2 if teams == 4 else 3
    for played in range(rounds):
        drawn = _draw(parsed, rounds, played=played)
        assert [r.current for r in drawn] == [r == played for r in range(rounds)]
        parsed = settle_round(parsed, {t: 200.0 - t for t in range(1, 9)})
    final = _draw(parsed, rounds, played=rounds)[-1]
    assert _pairs(final) == [(1, 2, 1)]
    assert final.games[0].a.chance is None
