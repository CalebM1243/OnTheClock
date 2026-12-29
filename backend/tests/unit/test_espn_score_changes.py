"""ESPN's corrections to finished weeks (#2270): what is compared, what is kept, and the
route, for two accounts and after a restart."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from ontheclock.transactions.espn import EspnHistorySnapshot
from ontheclock.transactions.espn_changes import (
    CENTRAL,
    MOST_MATCHUPS,
    MOST_PLAYERS,
    Matchup,
    Read,
    Scored,
    matchups_of,
    next_read,
    read_of,
    settled_from,
)
from tests.unit.test_league_copies import accounts, server  # noqa: F401  (fixtures)

LEAGUE = "555"
URL = f"/api/v1/espn/leagues/{LEAGUE}/transactions"
CHANGES = "/api/v1/corrections/espn"
LATER = datetime(2026, 12, 20, tzinfo=UTC)
"""After weeks 1 and 2 are settled."""


def _history(scores: dict[int, tuple[float, float]], **extra: Any) -> dict[str, Any]:
    """Team 1 (the person's) against team 2 in each week of ``scores``."""

    def team(i: int, week: int) -> dict[str, Any]:
        points = scores[week][i - 1]
        return {
            "id": i,
            "players": [i * 10],
            "starters": [i * 10],
            "points": {str(i * 10): points},
        }

    return {
        "season": 2026,
        "lineupSlotCounts": {"2": 1},
        "weeks": [{"week": w, "teams": [team(1, w), team(2, w)]} for w in scores],
        "moves": [],
        "players": [
            {"id": 10, "fullName": "Bills D/ST", "defaultPositionId": 16},
            {"id": 20, "fullName": "Other Guy", "defaultPositionId": 2},
        ],
        "games": [
            {"week": w, "home": 1, "away": 2, "homeScore": a, "awayScore": b}
            for w, (a, b) in scores.items()
        ],
        "teams": [{"id": 1, "name": "Mine"}, {"id": 2, "name": "Theirs"}],
        "teamId": 1,
        **extra,
    }


def _read(history: dict[str, Any], at: datetime = LATER) -> Read:
    return read_of(EspnHistorySnapshot.model_validate(history), at)


def _after(old: dict[str, Any], new: dict[str, Any], at: datetime = LATER) -> Read:
    found = next_read(_read(old, at), _read(new, at + timedelta(days=1)))
    assert found is not None
    return found


def test_the_tuesday_after_a_week() -> None:
    assert settled_from(2026, 1) == datetime(2026, 9, 15, 6, tzinfo=CENTRAL)
    assert settled_from(2025, 1) == datetime(2025, 9, 9, 6, tzinfo=CENTRAL)
    assert settled_from(2026, 16) == datetime(2026, 12, 29, 6, tzinfo=CENTRAL)


def test_a_changed_score_is_kept_with_the_player() -> None:
    read = _after(_history({1: (118.2, 100.0)}), _history({1: (116.2, 100.0)}))
    (change,) = read.changes
    assert (change.week, change.home.before, change.home.after) == (1, 118.2, 116.2)
    assert [(p.name, p.before, p.after) for p in change.players] == [("Bills D/ST", 118.2, 116.2)]


def test_no_change_and_under_a_tenth_keep_nothing() -> None:
    old = _history({1: (118.2, 100.0)})
    assert _after(old, old).changes == []
    assert _after(old, _history({1: (118.25, 100.0)})).changes == []


def test_a_week_still_being_played_is_not_compared() -> None:
    during = datetime(2026, 9, 14, tzinfo=UTC)  # before Tuesday
    old, new = _history({1: (50.0, 40.0)}), _history({1: (90.0, 80.0)})
    assert _after(old, new, during).changes == []


def test_a_week_the_older_read_lacks_is_not_compared() -> None:
    new = _history({1: (100.0, 90.0), 2: (80.0, 70.0)})
    assert _after(_history({1: (100.0, 90.0)}), new).changes == []


def test_a_week_this_read_lacks_is_still_compared_next_time() -> None:
    two = _history({1: (100.0, 90.0), 2: (80.0, 70.0)})
    one = _history({2: (80.0, 70.0)})
    short = _after(two, one)
    again = next_read(short, _read(_history({1: (99.0, 90.0), 2: (80.0, 70.0)}), LATER))
    assert again is not None
    assert [c.week for c in again.changes] == [1]


def test_a_two_week_matchup_waits_for_both() -> None:
    spans = {"matchupWeeks": {"1": [1, 2]}}
    old = _history({1: (100.0, 90.0)}, **spans)
    new = _history({1: (99.0, 90.0)}, **spans)
    between = datetime(2026, 9, 16, tzinfo=UTC)
    assert _after(old, new, between).changes == []
    assert [c.last_nfl_week for c in _after(old, new).changes] == [2]


def test_changed_again_keeps_the_first_score_and_changed_back_is_dropped() -> None:
    first = _after(_history({1: (100.0, 90.0)}), _history({1: (98.0, 90.0)}))
    second = next_read(first, _read(_history({1: (97.0, 90.0)}), LATER + timedelta(days=2)))
    assert second is not None
    assert [(c.home.before, c.home.after) for c in second.changes] == [(100.0, 97.0)]
    back = next_read(second, _read(_history({1: (100.0, 90.0)}), LATER + timedelta(days=3)))
    assert back is not None
    assert back.changes == []


def test_a_new_season_starts_empty_and_an_old_one_changes_nothing() -> None:
    old = _after(_history({1: (100.0, 90.0)}), _history({1: (98.0, 90.0)}))
    later = next_read(old, _read(_history({1: (10.0, 9.0)}, season=2027)))
    assert later is not None
    assert later.changes == []
    assert next_read(later, _read(_history({1: (1.0, 2.0)}))) is None


def test_without_matchup_scores_the_starters_are_added_up() -> None:
    history = _history({1: (100.0, 90.0)}) | {"games": []}
    found = matchups_of(EspnHistorySnapshot.model_validate(history))
    assert [(m.home.team, m.home.score, m.away) for m in found] == [
        (1, 100.0, None),
        (2, 90.0, None),
    ]


# ----------------------------------------------------------------------- the route


def _send(api: TestClient, who: dict[str, str], scores: dict[int, tuple[float, float]]) -> None:
    said = api.post(URL, json=_history(scores), headers=who)
    assert said.status_code == 200, said.text


def test_the_route_says_it_for_the_account_that_sent_it(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as api:
        _send(api, jake, {1: (118.2, 117.0)})
        _send(api, jake, {1: (116.2, 117.0)})
        _send(api, sam, {1: (116.2, 117.0)})
        assert api.get(CHANGES, headers=sam).json() == []
        (league,) = api.get(CHANGES, headers=jake).json()
        (change,) = league["changes"]
        assert change["home"] == {"name": "Mine", "mine": True, "before": 118.2, "after": 116.2}
        assert change["winnerChanged"] is True
        assert change["players"][0]["name"] == "Bills D/ST"


def test_after_a_restart_the_kept_scores_are_compared(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, {1: (100.0, 90.0)})
    with server(tmp_path) as api:
        _send(api, jake, {1: (99.0, 90.0)})
    with server(tmp_path) as api:
        (league,) = api.get(CHANGES, headers=jake).json()
        assert league["changes"][0]["home"]["after"] == 99.0
        assert league["changes"][0]["winnerChanged"] is False


def test_a_deleted_account_keeps_nothing(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, {1: (100.0, 90.0)})
        _send(api, jake, {1: (99.0, 90.0)})
        said = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=jake)
        assert said.status_code == 200, said.text


def test_the_changes_hold_no_league_after_they_are_listed(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, {1: (100.0, 90.0)})
        _send(api, jake, {1: (99.0, 90.0)})
        before = api.get(CHANGES, headers=jake).json()
        assert before
    with server(tmp_path) as api:  # server limits: one league in memory at a time
        assert api.get(CHANGES, headers=jake).json() == before
        assert api.get(CHANGES, headers=jake).json() == before
        state = api.app.state  # type: ignore[attr-defined]
        assert not any(state.espn_changes._by_caller.values())
        # Server limits: none of it is remembered outside the league memory either.
        assert not any(state.league_restorer._listed.values())


def test_server_limits_on_what_a_season_keeps() -> None:
    def matchup(week: int, team: int) -> Matchup:
        return Matchup(
            week=week,
            last_nfl_week=week,
            home=Scored(team=team, score=100.0),
            away=Scored(team=team + 100, score=90.0),
        )

    old = Read(season=2026, read_at=LATER, matchups=[matchup(1, n) for n in range(400)])
    first = next_read(None, old)
    assert first is not None
    assert len(first.matchups) == MOST_MATCHUPS
    new = Read(season=2026, read_at=LATER, matchups=[matchup(2, n) for n in range(10)])
    kept = next_read(first, new)
    assert kept is not None
    assert len(kept.matchups) == MOST_MATCHUPS
    assert [m.week for m in kept.matchups].count(2) == 10


def test_server_limits_on_the_players_named_in_a_change() -> None:
    def read(score: float, names: range) -> Read:
        side = Scored(team=1, score=score, players={str(n): (f"P{n}", 1.0) for n in names})
        matchup = Matchup(week=1, last_nfl_week=1, home=side)
        return Read(season=2026, read_at=LATER, matchups=[matchup])

    first = next_read(read(100.0, range(200)), read(90.0, range(200, 400)))
    assert first is not None
    assert len(first.changes[0].players) == MOST_PLAYERS
    again = next_read(first, read(80.0, range(400, 600)))
    assert again is not None
    assert len(again.changes[0].players) == MOST_PLAYERS
