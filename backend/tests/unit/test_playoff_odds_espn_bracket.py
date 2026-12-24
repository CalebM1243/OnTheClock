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
