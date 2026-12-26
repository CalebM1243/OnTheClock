"""An ESPN league's title odds on this week's lineups (issue #949)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.playoff_odds import espn_report_and_inputs, keep_espn_odds
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.playoffodds.espn import EspnGame
from ontheclock.playoffodds.espn_title import (
    KeptLines,
    espn_bracket,
    espn_team_lines,
    get_lines_store_of,
    keep_espn_lines,
)
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.unit.test_espn_sleeper_word import _games, _player
from tests.unit.test_playoff_odds_espn_bracket import W, _b, _snapshot

NOW = datetime(2026, 12, 20, tzinfo=UTC)
READ = datetime(2026, 12, 26, 12, tzinfo=UTC)
ROUTE = "/api/v1/espn/leagues/123456/playoff-odds"


def _history(**extra: Any) -> Any:
    """Four teams, three regular weeks, semifinals (week 4) undecided; id = strength."""
    return _snapshot(4, 4, [], [_b(4, 4, 1), _b(4, 3, 2)], season=2026, **extra)


def _waivers(out: tuple[int, ...] = (), **change: Any) -> EspnWaiverSnapshot:
    """The week-4 waivers read: every team has one starter (slot 4) and a bench player."""
    players = []
    for t in range(1, 5):
        status = "OUT" if t in out else "ACTIVE"
        players.append(_player(t * 10, 10.0 + 5 * t, status))
        players.append(_player(t * 10 + 1, 3.0))
    raw: dict[str, Any] = {
        "season": 2026,
        "period": 4,
        "teamId": 3,
        "opponentTeamId": 2,
        "lineupSlotCounts": {"4": 1, "20": 1},
        "regularWeeks": 3,
        "playoffTeams": 4,
        "finalScoringPeriod": 5,
        "teams": [
            {"id": t, "players": [t * 10, t * 10 + 1], "starters": [t * 10]} for t in range(1, 5)
        ],
        "players": players,
    }
    return EspnWaiverSnapshot.model_validate(raw | change)


def _inputs() -> Any:
    report, inputs = espn_report_and_inputs(_history(), NOW)
    assert report is not None
    assert inputs is not None
    return inputs


def _lines(snapshot: EspnWaiverSnapshot | None = None) -> KeptLines:
    kept = espn_team_lines(snapshot or _waivers(), READ - timedelta(hours=20), None, {}, _games())
    assert kept is not None
    return kept


def _by(bracket: Any) -> dict[int, Any]:
    return {t.team: t for t in bracket.teams}


def test_the_title_odds_use_this_weeks_lineups() -> None:
    bracket = espn_bracket(_inputs(), NOW, _lines())
    assert bracket is not None
    assert bracket.basis == "lineup"
    assert bracket.note is None
    by = _by(bracket)
    assert sum(t.title for t in by.values()) == pytest.approx(1.0)
    assert bracket.week == 4


def test_a_star_out_this_week_lowers_this_weeks_chance_and_names_the_hole() -> None:
    healthy = _by(espn_bracket(_inputs(), NOW, _lines()))
    hurt_bracket = espn_bracket(_inputs(), NOW, _lines(_waivers(out=(3,))))
    assert hurt_bracket is not None
    hurt = _by(hurt_bracket)
    assert hurt[3].win_this < healthy[3].win_this
    assert hurt[3].title < healthy[3].title
    assert hurt[3].holes
    assert hurt[2].win_this > healthy[2].win_this
    assert sum(t.title for t in hurt.values()) == pytest.approx(1.0)


def test_the_projection_equals_the_lineup_tabs_for_the_persons_team_and_the_opponent() -> None:
    from ontheclock.lineups.advice import set_lineup_points
    from ontheclock.lineups.espn import espn_week
    from ontheclock.lineups.live import live_week

    snapshot = _waivers(out=(3,))
    games = _games()
    mine = live_week(
        espn_week(snapshot, READ - timedelta(hours=20), None, {}, games),
        games,
        READ - timedelta(hours=20),
    )
    mine_points = set_lineup_points(mine).mean
    bracket = espn_bracket(_inputs(), NOW, _lines(snapshot))
    assert bracket is not None
    assert _by(bracket)[3].projected == pytest.approx(mine_points, abs=0.1)
    other = live_week(
        espn_week(snapshot, READ - timedelta(hours=20), None, {}, games, as_team=2),
        games,
        READ - timedelta(hours=20),
    )
    assert _by(bracket)[2].projected == pytest.approx(set_lineup_points(other).mean, abs=0.1)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"week": 3}, "another week"),
        ({"week": 5}, "another week"),
        ({"season": 2025}, "another season"),
        ({"lines": {}}, "No lineups"),
    ],
)
def test_a_read_that_does_not_fit_gives_points_with_a_note(
    change: dict[str, Any], message: str
) -> None:
    lines = replace(_lines(), **change)
    bracket = espn_bracket(_inputs(), NOW, lines)
    assert bracket is not None
    assert bracket.basis == "points"
    assert bracket.note is not None
    assert message in bracket.note
    assert sum(t.title for t in bracket.teams) == pytest.approx(1.0)


def test_no_read_is_todays_points_answer_without_a_note() -> None:
    bracket = espn_bracket(_inputs(), NOW, None)
    assert bracket is not None
    assert bracket.basis == "points"
    assert bracket.note is None


def test_a_round_of_several_weeks_stays_on_points_with_a_note() -> None:
    _, inputs = espn_report_and_inputs(_history(playoff_round_weeks=[1, 2]), NOW)
    assert inputs is not None
    bracket = espn_bracket(inputs, NOW, _lines())
    assert bracket is not None
    assert bracket.basis == "points"
    assert bracket.note is not None
    assert "several weeks" in bracket.note


def test_a_team_missing_from_the_read_uses_points_and_says_so() -> None:
    lines = _lines()
    partial = replace(lines, lines={t: v for t, v in lines.lines.items() if t != 1})
    bracket = espn_bracket(_inputs(), NOW, partial)
    assert bracket is not None
    assert bracket.basis == "lineup"
    assert bracket.note is not None
    assert "couldn't read" in bracket.note
    assert sum(t.title for t in bracket.teams) == pytest.approx(1.0)


def test_a_finished_league_shows_one_champion_whatever_the_lineups_say() -> None:
    semis = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    final = [EspnGame(5, 4, 3, 130.0, 110.0)]
    snap = _snapshot(
        4, 4, [*semis, *final], [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3, W)], season=2026
    )
    _, inputs = espn_report_and_inputs(snap, NOW)
    assert inputs is not None
    lines = _lines(_waivers(out=(4,)))  # the lineups would make team 4 the underdog
    bracket = espn_bracket(inputs, NOW, lines)
    assert bracket is not None
    assert bracket.round == "done"
    assert bracket.note is None  # lineups have nothing to say about a finished league
    assert {t.team: t.state for t in bracket.teams}[4] == "champion"
    assert [t.state for t in bracket.teams].count("champion") == 1


def test_a_read_from_the_regular_season_makes_no_lines() -> None:
    assert espn_team_lines(_waivers(period=3), READ, None, {}, _games()) is None


def test_either_read_first_gives_the_same_answer_and_the_route_works_it_out_once() -> None:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    report, inputs = espn_report_and_inputs(_history(), NOW)
    assert report is not None
    waivers = _waivers(out=(3,))
    with TestClient(app) as api:
        keep_espn_lines(
            app,
            "testclient",
            "123456",
            waivers,
            READ - timedelta(hours=20),
            0.0,
            None,
            {},
            _games(),
        )
        assert api.get(ROUTE).status_code == 404  # lineups alone are not odds
        keep_espn_odds(app, "testclient", "123456", 2026, report, inputs=inputs)
        first = api.get(ROUTE, params={"team": 3}).json()
        assert first["bracket"]["basis"] == "lineup"
        assert first["bracket"]["teams"][0]["title"] > 0
        again = api.get(ROUTE, params={"team": 3}).json()
        assert again == first

    other = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(other) as api:
        keep_espn_odds(other, "testclient", "123456", 2026, report, inputs=inputs)
        before = api.get(ROUTE, params={"team": 3}).json()
        assert before["bracket"]["basis"] == "points"
        keep_espn_lines(
            other,
            "testclient",
            "123456",
            waivers,
            READ - timedelta(hours=20),
            0.0,
            None,
            {},
            _games(),
        )
        after = api.get(ROUTE, params={"team": 3}).json()
        assert after == first  # the newer read is picked up, whichever came first
        assert get_lines_store_of(other).count("testclient") == 1


def test_erasing_an_account_erases_the_lines_kept_for_it() -> None:
    from ontheclock.account_data import caller_key

    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app):
        store = get_lines_store_of(app)
        store.put(caller_key(7), "123456", _lines())
        store.put(caller_key(8), "123456", _lines())
        app.state.account_data.forget(7)
        assert store.get(caller_key(7), "123456") is None
        assert store.get(caller_key(8), "123456") is not None


def test_the_kept_answer_is_reused_until_either_read_is_renewed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    real = espn_bracket

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    report, inputs = espn_report_and_inputs(_history(), NOW)
    at = READ - timedelta(hours=20)
    with TestClient(app) as api:
        keep_espn_odds(app, "testclient", "123456", 2026, report, inputs=inputs)
        keep_espn_lines(app, "testclient", "123456", _waivers(), at, 0.0, None, {}, _games())
        monkeypatch.setattr("ontheclock.api.playoff_odds.espn_bracket", counted)
        for _ in range(3):
            assert api.get(ROUTE).status_code == 200
        assert len(calls) == 1
        keep_espn_lines(
            app, "testclient", "123456", _waivers(out=(3,)), at, 0.0, None, {}, _games()
        )
        api.get(ROUTE)
        api.get(ROUTE)
        assert len(calls) == 2
        keep_espn_odds(app, "testclient", "123456", 2026, report, inputs=inputs)
        api.get(ROUTE)
        assert len(calls) == 3


def test_a_guillotine_league_makes_no_lines() -> None:
    assert espn_team_lines(_waivers(leagueType=6), READ, None, {}, _games()) is None
    app = create_app(Settings(environment="test"))
    keep_espn_lines(app, "me", "1", _waivers(leagueType=6), READ, 0.0, None, {}, _games())
    assert get_lines_store_of(app).count("me") == 0


def test_one_teams_failure_keeps_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    from ontheclock.lineups.espn import espn_week

    real = espn_week

    def broken(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("as_team") == 1:
            raise IndexError("a roster nobody can read")
        return real(*args, **kwargs)

    monkeypatch.setattr("ontheclock.playoffodds.espn_title.espn_week", broken)
    kept = _lines()
    assert sorted(kept.lines) == [2, 3, 4]


def test_a_week_in_play_whose_scores_cannot_be_read_says_so() -> None:
    kickoff = READ - timedelta(hours=3)
    kept = espn_team_lines(_waivers(), READ, None, {}, _games(kickoff=kickoff))
    assert kept is not None
    assert kept.note == (
        "We couldn't read some games' scores, so the chances are from before kickoff."
    )
    bracket = espn_bracket(_inputs(), NOW, kept)
    assert bracket is not None
    assert bracket.note == kept.note
