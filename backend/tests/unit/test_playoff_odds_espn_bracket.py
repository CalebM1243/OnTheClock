"""An ESPN league's own winners bracket in the title odds (issue #949)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.api.playoff_odds import espn_report
from ontheclock.playoffodds.espn import EspnGame
from ontheclock.playoffodds.espn_bracket import EspnBracketGame, field_from_espn
from ontheclock.transactions.espn import EspnHistorySnapshot

NOW = datetime(2026, 12, 20, tzinfo=UTC)
W, L = "HOME", "AWAY"


def _regular(teams: int, weeks: int) -> list[EspnGame]:
    """A round-robin; team t scores 100 + 5t, so a higher id is a better seed."""
    ring = list(range(1, teams + 1))
    out = []
    for w in range(1, weeks + 1):
        for a in range(teams // 2):
            h, v = ring[a], ring[teams - 1 - a]
            out.append(EspnGame(w, h, v, 100.0 + 5 * h, 100.0 + 5 * v))
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return out


def _snapshot(
    teams: int,
    playoff_teams: int,
    played: list[EspnGame],
    bracket: list[SimpleNamespace] | None,
    **extra: Any,
) -> SimpleNamespace:
    regular = 3
    games = [*_regular(teams, regular), *played]
    last = max(g.week for g in games)
    return SimpleNamespace(
        weeks=[
            SimpleNamespace(week=w, teams=[SimpleNamespace(id=t) for t in range(1, teams + 1)])
            for w in range(1, last + 1)
        ],
        games=[
            SimpleNamespace(
                week=g.week,
                home=g.home,
                away=g.away,
                home_score=g.home_score,
                away_score=g.away_score,
            )
            for g in games
        ],
        regular_weeks=regular,
        playoff_teams=playoff_teams,
        teams=[],
        bracket=bracket,
        **extra,
    )


def _scored(snapshot: SimpleNamespace, week: int, points: dict[int, float]) -> SimpleNamespace:
    """``snapshot`` with each team's starter points in a scoring week (one starter each)."""
    teams = [
        SimpleNamespace(id=t, starters=[t], points={str(t): p}) for t, p in sorted(points.items())
    ]
    snapshot.weeks = [w for w in snapshot.weeks if w.week != week]
    snapshot.weeks.append(SimpleNamespace(week=week, teams=teams))
    return snapshot


def _b(week: int, home: int, away: int | None, winner: str = "UNDECIDED") -> SimpleNamespace:
    return SimpleNamespace(week=week, home=home, away=away, winner=winner)


def _report(snapshot: SimpleNamespace) -> Any:
    report = espn_report(snapshot, NOW)
    assert report is not None
    assert report.bracket is not None
    return report.bracket


def _by_team(bracket: Any) -> dict[int, Any]:
    return {t.team: t for t in bracket.teams}


def test_a_league_whose_bracket_was_read_drops_the_untested_note() -> None:
    semis = [EspnGame(4, 4, 1, 80.0, 130.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    listed = [_b(4, 4, 1, L), _b(4, 3, 2, W), _b(5, 1, 3)]
    bracket = _report(_snapshot(4, 4, semis, listed))
    assert bracket.caveats == ()
    assert bracket.round == "final"
    by = _by_team(bracket)
    assert by[4].state == by[2].state == "out"
    assert by[4].out_round == by[2].out_round == "semifinals"
    assert by[1].title + by[3].title == pytest.approx(1.0)
    assert by[1].opponent == 3
    assert by[3].opponent == 1


def test_a_decided_winner_beats_our_own_sum() -> None:
    # ESPN says team 1 won although team 4 scored more (a hand-set result).
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    bracket = _report(_snapshot(4, 4, semis, [_b(4, 4, 1, L), _b(4, 3, 2, W)]))
    by = _by_team(bracket)
    assert by[4].state == "out"
    assert by[1].state == "in"


def test_a_round_espn_lists_undecided_but_played_is_settled_from_points_with_ties_to_the_seed() -> (
    None
):
    semis = [EspnGame(4, 4, 1, 100.0, 100.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    bracket = _report(_snapshot(4, 4, semis, [_b(4, 4, 1), _b(4, 3, 2)]))
    by = _by_team(bracket)
    assert by[4].state == "in"  # a tie goes to the higher seed
    assert by[1].state == "out"
    assert bracket.round == "final"


def test_the_first_round_in_play_gives_chances_that_add_up_to_one() -> None:
    listed = [_b(4, 4, 1), _b(4, 3, 2)]
    bracket = _report(_snapshot(4, 4, [], listed))
    by = _by_team(bracket)
    assert bracket.round == "semifinals"
    assert sum(t.title for t in by.values()) == pytest.approx(1.0)
    assert by[4].win_this == pytest.approx(1 - by[1].win_this)
    assert by[4].title > by[1].title


def test_a_bye_team_waits_in_the_second_round() -> None:
    # Six teams: seeds 6 and 5 rest; 3 plays 4... seeds are 6,5,4,3,2,1.
    listed = [_b(4, 6, None), _b(4, 5, None), _b(4, 3, 2), _b(4, 4, 1)]
    bracket = _report(_snapshot(6, 6, [], listed))
    by = _by_team(bracket)
    assert by[6].win_this == 1.0
    assert by[6].opponent is None
    assert by[6].title > by[2].title
    assert sum(t.title for t in by.values()) == pytest.approx(1.0)


def test_a_bye_team_the_listing_leaves_out_is_still_in() -> None:
    listed = [_b(4, 3, 2), _b(4, 4, 1)]
    by = _by_team(_report(_snapshot(6, 6, [], listed)))
    assert by[6].state == by[5].state == "in"


def test_a_pairing_made_by_hand_is_played_as_espn_made_it() -> None:
    # Seeds 4,3,2,1: standard is 4v1 and 3v2; ESPN has 4v2 and 3v1.
    bracket = _report(_snapshot(4, 4, [], [_b(4, 4, 2), _b(4, 3, 1)]))
    by = _by_team(bracket)
    assert by[4].opponent == 2
    assert by[3].opponent == 1


def test_reseeding_pairs_the_best_seed_left_with_the_worst() -> None:
    # Six teams reseeding: 6,5 rest. Round 1: 4v1... seeds 6,5,4,3,2,1; 3v2 and 4v1 played.
    # Underdogs 2 and 1 win, so reseeding gives 6 v 1 and 5 v 2 (no reseed: 6 v 2... in order).
    played = [EspnGame(4, 3, 2, 100.0, 140.0), EspnGame(4, 4, 1, 100.0, 140.0)]
    listed = [_b(4, 6, None), _b(4, 5, None), _b(4, 3, 2, L), _b(4, 4, 1, L)]
    reseeded = _by_team(_report(_snapshot(6, 6, played, listed, playoff_reseed=True)))
    assert reseeded[6].opponent == 1
    assert reseeded[5].opponent == 2
    fixed = _by_team(_report(_snapshot(6, 6, played, listed, playoff_reseed=False)))
    assert fixed[6].opponent == 2
    assert fixed[5].opponent == 1


def test_a_finished_bracket_shows_one_champion() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    final = [EspnGame(5, 4, 3, 130.0, 110.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3, W)]
    bracket = _report(_snapshot(4, 4, [*semis, *final], listed))
    assert bracket.round == "done"
    assert bracket.final_week == 5
    by = _by_team(bracket)
    assert by[4].state == "champion"
    assert by[4].title == 1.0
    assert by[3].state == "out"
    assert by[3].out_round == "final"
    assert sum(t.title for t in by.values()) == 1.0


def test_a_two_week_final_counts_both_weeks() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3)]
    one = _by_team(_report(_snapshot(4, 4, semis, listed)))
    two = _by_team(_report(_snapshot(4, 4, semis, listed, playoff_round_weeks=[1, 2])))
    assert two[4].projected == pytest.approx(2 * one[4].projected, abs=0.2)
    assert two[4].title > one[4].title  # the better team is surer over more weeks
    assert two[4].title + two[3].title == pytest.approx(1.0)


@pytest.mark.parametrize(
    "listed",
    [
        [_b(4, 4, 1), _b(4, 3, 99)],  # a team that is not in the league
        [_b(4, 4, 1), _b(4, 3, 2), _b(4, 4, 1)],  # a pairing twice
        [_b(2, 4, 1), _b(2, 3, 2)],  # in the regular season
        [_b(6, 4, 1), _b(6, 3, 2)],  # does not start after the regular season
        [_b(4, 4, 1, "TIE")],  # unknown winner
    ],
)
def test_a_bracket_that_makes_no_sense_gives_the_seed_rebuild(listed: list[Any]) -> None:
    snap = _snapshot(
        4, 4, [EspnGame(4, 4, 1, 80.0, 130.0), EspnGame(4, 3, 2, 120.0, 100.0)], listed
    )
    bracket = _report(snap)
    assert "rebuilt from the seeds" in bracket.caveats
    assert "ESPN brackets are untested" in bracket.caveats


def test_an_older_extension_without_a_bracket_gives_the_seed_rebuild() -> None:
    snap = _snapshot(4, 4, [EspnGame(4, 4, 1, 80.0, 130.0)], None)
    bracket = _report(snap)
    assert "ESPN brackets are untested" in bracket.caveats


def test_the_field_stops_at_the_first_undecided_round() -> None:
    parsed = field_from_espn(
        [EspnBracketGame(4, 4, 1, W), EspnBracketGame(4, 3, 2)],
        seeded=[4, 3, 2, 1],
        playoff_teams=4,
        regular_weeks=3,
        reseed=False,
    )
    assert parsed.field is not None
    assert parsed.field.round_index == 0
    assert parsed.field.games[0].winner == 4
    assert parsed.field.games[1].winner is None


def test_the_extension_message_is_read_and_unknown_winners_refused() -> None:
    base: dict[str, Any] = {
        "season": 2026,
        "lineupSlotCounts": {"0": 1},
        "weeks": [{"week": 1, "teams": [{"id": 1, "players": [], "starters": [], "points": {}}]}],
        "moves": [],
        "players": [],
        "bracket": [{"week": 4, "home": 3, "away": 2, "winner": "HOME"}, {"week": 4, "home": 1}],
        "playoffReseed": True,
        "playoffRoundWeeks": [1, 2],
    }
    parsed = EspnHistorySnapshot.model_validate(base)
    assert parsed.bracket[0].winner == "HOME"
    assert parsed.bracket[1].away is None
    assert parsed.playoff_reseed is True
    assert parsed.playoff_round_weeks == [1, 2]
    base["bracket"] = [{"week": 4, "home": 3, "away": 2, "winner": "TIE"}]
    with pytest.raises(ValidationError):
        EspnHistorySnapshot.model_validate(base)


# ------------------------------------------------------------ the review of PR 1059


def test_the_field_is_the_teams_espn_names_not_the_ones_we_would_pick() -> None:
    # Four of six make it: ESPN has 6v2 and 5v4 (2 won a division), we would have 3 in.
    bracket = _report(_snapshot(6, 4, [], [_b(4, 6, 2), _b(4, 5, 4)]))
    assert bracket.caveats == ()
    by = _by_team(bracket)
    assert by[6].opponent == 2
    assert by[5].opponent == 4
    assert by[2].state == "in"
    assert by[3].state == "out"
    assert by[3].title == 0.0
    assert by[1].state == "out"


def test_byes_the_listing_leaves_out_go_to_the_best_seeds_not_named() -> None:
    # 6 teams make it; ESPN lists 5v2 and 3v1 only: 6 and 4 rest.
    by = _by_team(_report(_snapshot(6, 6, [], [_b(4, 5, 2), _b(4, 3, 1)])))
    assert by[6].opponent is None
    assert by[4].opponent is None
    assert by[6].win_this == by[4].win_this == 1.0


def test_a_bye_shares_a_half_with_a_game_when_the_pairings_are_not_ours() -> None:
    # 6 and 4 rest, 5v2 and 3v1: the two byes must not meet in the semifinals.
    listed = [_b(4, 6, None), _b(4, 4, None), _b(4, 5, 2), _b(4, 3, 1)]
    played = [EspnGame(4, 5, 2, 140.0, 100.0), EspnGame(4, 3, 1, 140.0, 100.0)]
    listed_done = [_b(4, 6, None), _b(4, 4, None), _b(4, 5, 2, W), _b(4, 3, 1, W)]
    by = _by_team(_report(_snapshot(6, 6, played, listed_done)))
    # Round 2: 6 plays the winner of 3v1 (team 3), 4 plays the winner of 5v2 (team 5).
    assert by[6].opponent == 3
    assert by[4].opponent == 5
    assert by[6].opponent != 4
    assert sum(t.title for t in by.values()) == pytest.approx(1.0)
    first = _by_team(_report(_snapshot(6, 6, [], listed)))
    assert sum(t.title for t in first.values()) == pytest.approx(1.0)
    assert first[6].title > first[1].title


def test_a_hand_made_pairing_with_byes_keeps_each_bye_beside_a_game() -> None:
    listed_done = [_b(4, 6, None), _b(4, 5, None), _b(4, 4, 2, W), _b(4, 3, 1, W)]
    played = [EspnGame(4, 4, 2, 140.0, 100.0), EspnGame(4, 3, 1, 140.0, 100.0)]
    by = _by_team(_report(_snapshot(6, 6, played, listed_done)))
    assert {by[6].opponent, by[5].opponent} == {3, 4}


def test_a_later_round_listed_with_one_side_each_is_not_known_yet() -> None:
    played = [EspnGame(4, 3, 2, 140.0, 100.0), EspnGame(4, 4, 1, 140.0, 100.0)]
    listed = [
        _b(4, 6, None),
        _b(4, 5, None),
        _b(4, 3, 2, W),
        _b(4, 4, 1, W),
        _b(5, 6, None),
        _b(5, 5, None),
    ]
    bracket = _report(_snapshot(6, 6, played, listed))
    assert bracket.round == "semifinals"
    by = _by_team(bracket)
    assert sum(1 for t in by.values() if t.state == "in") == 4
    assert by[6].opponent == 3
    assert by[5].opponent == 4


def test_a_round_listed_in_part_uses_what_is_known_and_fills_the_rest() -> None:
    played = [EspnGame(4, 3, 2, 140.0, 100.0), EspnGame(4, 4, 1, 140.0, 100.0)]
    listed = [
        _b(4, 6, None),
        _b(4, 5, None),
        _b(4, 3, 2, W),
        _b(4, 4, 1, W),
        _b(5, 6, 3),
    ]
    bracket = _report(_snapshot(6, 6, played, listed))
    assert bracket.caveats == ()
    by = _by_team(bracket)
    assert by[6].opponent == 3
    assert by[5].opponent == 4


def test_the_first_week_of_a_two_week_round_counts() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3)]
    first_week = [EspnGame(5, 3, 4, 160.0, 100.0)]
    snap = _snapshot(4, 4, [*semis, *first_week], listed, playoff_round_weeks=[1, 2])
    _scored(snap, 5, {3: 160.0, 4: 100.0})
    bracket = _report(snap)
    by = _by_team(bracket)
    assert by[3].title > 0.6 > 0.4 > by[4].title
    assert bracket.two_week is True
    assert bracket.week == 6  # the second week of the final is the one still to play
    # Team 3's projection is the 160 it scored plus a normal week.
    assert by[3].projected is not None
    assert by[3].projected > 160.0


def test_a_long_round_before_it_starts_is_two_weeks_and_says_so() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3)]
    bracket = _report(_snapshot(4, 4, semis, listed, playoff_round_weeks=[1, 2]))
    assert bracket.two_week is True
    assert bracket.week == 5


def test_a_one_week_round_before_a_two_week_final_is_still_settled_from_points() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    bracket = _report(
        _snapshot(4, 4, semis, [_b(4, 4, 1), _b(4, 3, 2)], playoff_round_weeks=[1, 2])
    )
    by = _by_team(bracket)
    assert by[1].state == by[2].state == "out"
    assert bracket.round == "final"


def test_a_round_of_two_weeks_is_not_settled_from_a_half_played_column() -> None:
    # The final's column holds 160 v 100 after week one: still undecided.
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3)]
    snap = _snapshot(4, 4, [*semis, EspnGame(5, 3, 4, 160.0, 100.0)], listed)
    snap.playoff_round_weeks = [1, 2]
    bracket = _report(snap)
    assert bracket.round == "final"
    assert _by_team(bracket)[3].state == "in"
    assert _by_team(bracket)[4].state == "in"


def _parse(listed: list[EspnBracketGame], playoff_teams: int = 4) -> Any:
    return field_from_espn(
        listed,
        seeded=[6, 5, 4, 3, 2, 1],
        playoff_teams=playoff_teams,
        regular_weeks=3,
        reseed=False,
    )


def _g(week: int, home: int, away: int | None, winner: str = "UNDECIDED") -> EspnBracketGame:
    return EspnBracketGame(week, home, away, winner)


@pytest.mark.parametrize(
    ("listed", "message"),
    [
        ([_g(4, 6, 5), _g(4, 4, 3), _g(5, 6, 4), _g(6, 6, 4)], "rounds do not make sense"),
        ([_g(4, 6, 5), _g(4, 4, 3), _g(6, 6, 4)], "gap"),
        ([_g(5, 6, 5), _g(5, 4, 3)], "do not start after the regular season"),
        ([_g(3, 6, 5), _g(3, 4, 3)], "regular season"),
        ([_g(4, 6, 6), _g(4, 4, 3)], "plays itself"),
        ([_g(4, 6, 99), _g(4, 4, 3)], "not in the league"),
        ([_g(4, 6, 5, "TIE"), _g(4, 4, 3)], "unknown winner"),
        ([_g(4, 6, 5), _g(4, 5, 4)], "plays twice"),
        ([_g(4, 6, 5), _g(4, 4, 3), _g(4, 2, 1)], "names more teams"),
        ([_g(4, 6, 5)], "does not match the size"),
    ],
)
def test_odd_listings_are_refused(listed: list[EspnBracketGame], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _parse(listed)


def test_a_later_round_naming_teams_that_are_out_is_refused() -> None:
    listed = [
        EspnBracketGame(4, 6, 5, W),
        EspnBracketGame(4, 4, 3, W),
        EspnBracketGame(5, 6, 3),  # team 3 lost
    ]
    with pytest.raises(ValueError, match="no longer in"):
        _parse(listed)


def test_resting_teams_are_ranked_before_every_game_in_the_first_round() -> None:
    # 6 and 3 rest (3 won a division); 5v2 and 4v1 are decided: each rested team meets a winner.
    played = [EspnGame(4, 5, 2, 140.0, 100.0), EspnGame(4, 4, 1, 140.0, 100.0)]
    listed = [_b(4, 6, None), _b(4, 3, None), _b(4, 5, 2, W), _b(4, 4, 1, W)]
    by = _by_team(_report(_snapshot(6, 6, played, listed)))
    assert by[6].opponent in (4, 5)
    assert by[3].opponent in (4, 5)
    assert by[6].opponent != by[3].opponent


def test_a_final_espn_decided_against_the_points_is_espns() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    final = [EspnGame(5, 4, 3, 100.0, 140.0)]  # 3 scored more, ESPN gave 4 the win
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3, W)]
    bracket = _report(_snapshot(4, 4, [*semis, *final], listed))
    assert bracket.round == "done"
    assert _by_team(bracket)[4].state == "champion"


def test_a_later_round_decided_against_the_points_is_espns_in_both_layouts() -> None:
    played = [EspnGame(4, 3, 2, 140.0, 100.0), EspnGame(4, 4, 1, 140.0, 100.0)]
    base = [_b(4, 6, None), _b(4, 5, None), _b(4, 3, 2, W), _b(4, 4, 1, W)]
    # 6v3 and 5v4 are the games the winners make; 6v4 and 5v3 are a hand-made layout.
    # Both rounds have the home side win although it scored less.
    for first, second in ((_b(5, 6, 3, W), _b(5, 5, 4, W)), (_b(5, 6, 4, W), _b(5, 5, 3, W))):
        week5 = [
            EspnGame(5, first.home, first.away, 100.0, 140.0),
            EspnGame(5, second.home, second.away, 100.0, 140.0),
        ]
        by = _by_team(_report(_snapshot(6, 6, [*played, *week5], [*base, first, second])))
        assert by[6].opponent == 5
        assert by[5].opponent == 6
        assert by[6].state == "in"
        assert by[5].state == "in"


def test_a_two_week_round_has_the_variance_of_two_weeks() -> None:
    from math import erf, sqrt

    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3)]
    by = _by_team(_report(_snapshot(4, 4, semis, listed, playoff_round_weeks=[1, 2])))
    sigma2 = (0.22 * 112.5) ** 2  # the league's average team score is 112.5
    gap = by[4].projected - by[3].projected
    # two weeks each: a variance of 2 x sigma2 a side
    expected = 0.5 * (1 + erf(gap / sqrt(4 * sigma2) / sqrt(2)))
    assert by[4].win_this == pytest.approx(expected, abs=0.01)


def test_a_one_week_final_is_not_settled_while_it_is_being_played() -> None:
    # Semifinals of two weeks (scoring weeks 4-5), a final of one (week 6). On the first
    # Sunday of the final its column already reads 30 to 10: the round is not over.
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    final = [EspnGame(5, 4, 3, 30.0, 10.0)]
    listed = [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3)]
    snap = _snapshot(4, 4, [*semis, *final], listed, playoff_round_weeks=[2, 1])
    bracket = _report(snap)
    assert bracket.round == "final"
    assert _by_team(bracket)[3].state == "in"
    assert _by_team(bracket)[3].title < 1.0


def test_the_forecast_of_a_long_round_counts_the_weeks_still_to_play() -> None:
    from ontheclock.playoffodds.espn import espn_games
    from ontheclock.playoffodds.title import espn_forecast

    games, done, ids = espn_games(
        _regular(4, 3), teams=[1, 2, 3, 4], finished=3, regular_weeks=3, playoff_teams=4
    )
    parsed = field_from_espn(
        [_g(4, 4, 1), _g(4, 3, 2)],
        seeded=[4, 3, 2, 1],
        playoff_teams=4,
        regular_weeks=3,
        reseed=False,
    )
    assert parsed.field is not None
    sigma2 = (0.22 * 112.5) ** 2
    scores = {(4, 5): 150.0}
    # A final of two weeks (round 1) with nothing played, then with team 4's first week in.
    none = espn_forecast(games, ids, parsed.field, done, [1, 2], finished=4, week_scores=scores)
    first = espn_forecast(games, ids, parsed.field, done, [1, 2], finished=5, week_scores=scores)
    mean, variance = none(4, 1)
    assert variance == pytest.approx(2 * sigma2)
    assert 220 < mean < 240  # two of its normal weeks (shrunk toward the league's)
    mean_one, variance_one = first(4, 1)
    assert variance_one == pytest.approx(sigma2)
    assert mean_one == pytest.approx(150.0 + mean / 2)


def test_the_loser_of_a_decided_game_is_out_in_its_round_while_others_are_open() -> None:
    bracket = _report(_snapshot(4, 4, [], [_b(4, 4, 1, W), _b(4, 3, 2)]))
    by = _by_team(bracket)
    assert bracket.round == "semifinals"
    assert by[1].state == "out"
    assert by[1].out_round == "semifinals"
    assert by[4].win_this == 1.0
    assert by[3].state == by[2].state == "in"


def test_espns_own_games_are_drawn_round_by_round_to_the_champion() -> None:
    """Issue #2037: the bracket is drawn from the games ESPN listed, a hand-made result
    and all, with the winner of each on to the next round."""
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    final = [EspnGame(5, 3, 1, 90.0, 110.0)]
    listed = [_b(4, 4, 1, L), _b(4, 3, 2, W), _b(5, 3, 1, L)]
    first, last = _report(_snapshot(4, 4, [*semis, *final], listed)).rounds
    # Team 4 is the top seed; team 1 won although it scored less, as ESPN says.
    assert [(g.a.team, g.b.team, g.winner) for g in first.games] == [(4, 1, 1), (3, 2, 3)]
    assert [(g.a.team, g.b.team, g.winner) for g in last.games] == [(1, 3, 1)]
    assert (first.weeks, last.weeks) == ((4,), (5,))
    assert first.games[0].a.points == 130.0
