"""ESPN leagues with an extra win for the week's top half, and with three or more
divisions: what the extension's history must carry into Playoff odds, Luck and What if."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.api.playoff_odds import espn_report
from ontheclock.backtest.season import SeasonFormat
from ontheclock.luck.compute import luck_of
from ontheclock.playoffodds.espn import espn_games
from ontheclock.transactions.espn import EspnHistorySnapshot, espn_schedule

NOW = datetime(2026, 12, 9, tzinfo=UTC)
TEAMS, WEEKS, REGULAR = 12, 13, 14


def _pairs(week: int) -> list[tuple[int, int]]:
    ring = [1, *(((n + week - 1) % (TEAMS - 1)) + 2 for n in range(TEAMS - 1))]
    return [(ring[i], ring[-1 - i]) for i in range(TEAMS // 2)]


def _snapshot(**league: Any) -> EspnHistorySnapshot:
    """Team ``t`` scores ``80 + 5t`` every week: 12 wins every game, 1 loses every game,
    and teams 7 to 12 are the top half every week. One regular week is left."""
    division = league.pop("division", None)
    games = [
        {"week": w, "home": h, "away": a, "homeScore": 80 + 5 * h, "awayScore": 80 + 5 * a}
        for w in range(1, WEEKS + 1)
        for h, a in _pairs(w)
    ]
    return EspnHistorySnapshot.model_validate({
        "season": 2026, "lineupSlotCounts": {"2": 1}, "moves": [], "players": [],
        "weeks": [
            {"week": w, "teams": [{"id": t, "players": [t], "starters": [t],
                                   "points": {str(t): 80 + 5 * t}} for t in range(1, TEAMS + 1)]}
            for w in range(1, WEEKS + 1)
        ],
        "games": games,
        "pairings": [{"week": REGULAR, "home": h, "away": a} for h, a in _pairs(REGULAR)],
        "regularWeeks": REGULAR, "playoffTeams": 4,
        "teams": [{"id": t, "name": f"Team {t}", **({} if division is None else
                                                   {"division": division(t)})}
                  for t in range(1, TEAMS + 1)],
        **league,
    })  # fmt: skip


def test_the_extra_win_for_the_top_half_is_in_the_record() -> None:
    usual, table = (luck_of(espn_schedule(s)) for s in (_snapshot(), _snapshot(medianGame=True)))
    assert usual is not None
    assert table is not None
    plain = {t.team: t for t in usual.teams}
    assert table.median_game  # the page then says so (MEDIAN_NOTE)
    for team in table.teams:
        top = team.team > TEAMS // 2
        assert team.wins == plain[team.team].wins + (WEEKS if top else 0)
        assert team.losses == plain[team.team].losses + (0 if top else WEEKS)


def test_every_division_sends_its_winner_to_the_playoffs() -> None:
    """Four divisions, four playoff places: each division's winner is in, however poor
    its record. Teams 1 to 3 (the three lowest scores) are one division."""
    report = espn_report(_snapshot(division=lambda t: (t - 1) // 3), NOW)
    assert report is not None
    odds = {t.team: t.playoffs[-1] for t in report.teams}
    for first in (1, 4, 7, 10):
        assert sum(odds[t] for t in range(first, first + 3)) == pytest.approx(1.0)
    assert odds[3] > 0.5
    assert odds[11] < 0.5  # the second best team of all, behind 12 in its division


def test_a_league_with_neither_setting_and_one_division_is_as_before() -> None:
    plain = espn_report(_snapshot(), NOW)
    one = espn_report(_snapshot(division=lambda _: 0), NOW)
    assert plain is not None
    assert one is not None
    assert plain.teams == one.teams
    assert not espn_schedule(_snapshot()).median_game


def test_a_week_with_a_team_missing_counts_no_median_and_gives_no_error() -> None:
    snapshot = _snapshot(medianGame=True)
    # Team 1 has no game and no lineup in week 1, as a team that sat out would.
    games = [g for g in snapshot.games if not (g.week == 1 and 1 in (g.home, g.away))]
    first = snapshot.weeks[0].model_copy(update={"teams": snapshot.weeks[0].teams[1:]})
    cut = snapshot.model_copy(update={"games": games, "weeks": [first, *snapshot.weeks[1:]]})
    schedule = espn_schedule(cut)
    assert 1 not in schedule.median_scores
    assert set(schedule.median_scores) == set(range(2, WEEKS + 1))
    assert luck_of(schedule) is not None


def test_a_bye_in_an_odd_league_is_scored_from_the_starters() -> None:
    snapshot = _snapshot(medianGame=True)
    games = [g for g in snapshot.games if not (g.week == 1 and 1 in (g.home, g.away))]
    schedule = espn_schedule(snapshot.model_copy(update={"games": games}))
    assert schedule.median_scores[1][1] == 85.0


@pytest.mark.parametrize("division", [-1, "east", 1_000_000])
def test_a_bad_division_is_refused(division: object) -> None:
    with pytest.raises(ValidationError):
        _snapshot(division=lambda _: division)


def test_two_week_playoff_rounds_change_the_title_chance_before_the_playoffs() -> None:
    one = espn_report(_snapshot(), NOW)
    two = espn_report(_snapshot(playoffRoundWeeks=[2, 2]), NOW)
    assert one is not None
    assert two is not None
    assert [t.title for t in one.teams] != [t.title for t in two.teams]


def _format(monkeypatch: pytest.MonkeyPatch, snapshot: EspnHistorySnapshot) -> SeasonFormat:
    """The season's rules as Playoff odds gets them from ``snapshot``."""
    seen: list[SeasonFormat] = []

    def keep(*args: Any, **kwargs: Any) -> Any:
        made = espn_games(*args, **kwargs)
        seen.append(made[0].fmt)
        return made

    monkeypatch.setattr("ontheclock.api.playoff_odds.espn_games", keep)
    assert espn_report(snapshot, NOW) is not None
    return seen[0]


def test_the_extra_win_and_reseeding_reach_playoff_odds(monkeypatch: pytest.MonkeyPatch) -> None:
    plain = _format(monkeypatch, _snapshot())
    assert (plain.median_game, plain.reseed) == (False, False)
    fmt = _format(monkeypatch, _snapshot(medianGame=True, playoffReseed=True))
    assert (fmt.median_game, fmt.reseed) == (True, True)


def test_round_weeks_are_used_only_when_there_is_one_per_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _format(monkeypatch, _snapshot(playoffRoundWeeks=[2, 2])).round_weeks == (2, 2)
    wrong = _format(monkeypatch, _snapshot(playoffRoundWeeks=[2, 2, 2]))
    assert wrong.round_weeks == _format(monkeypatch, _snapshot()).round_weeks


def test_round_weeks_are_left_alone_once_the_regular_season_is_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def over(**league: Any) -> EspnHistorySnapshot:
        snapshot = _snapshot(**league)
        last = snapshot.weeks[-1].model_copy(update={"week": REGULAR})
        return snapshot.model_copy(update={"weeks": [*snapshot.weeks, last]})

    usual = _format(monkeypatch, over()).round_weeks
    assert _format(monkeypatch, over(playoffRoundWeeks=[2, 2])).round_weeks == usual
