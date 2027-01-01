"""Injury luck (issue #2311): a made-up league worked out by hand."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.luck.health import (
    AFTER_FAILURE_S,
    EVERY_S,
    Files,
    HealthStore,
    health_of,
    healths_of,
)
from ontheclock.luck.injuries import Health, InjuryBase, InjuryLuck, injury_luck
from ontheclock.main import create_app
from ontheclock.nflverse.cache import NflverseError
from ontheclock.transactions.grade import SeasonData
from ontheclock.waivers.replay import lineup_seats

WEEKS = (1, 2, 3, 4, 5, 6)


def _base() -> InjuryBase:
    """Two teams that start two running backs. ``A`` (20 a game) is out in weeks 3 and 5,
    has his bye in week 4 and is traded to team 2 before week 5. ``C`` is a third-string
    back, ``F`` has played two games. A free running back scores 6."""
    teams = {w: {1: {"A", "B", "C", "F"}, 2: {"D", "E"}} for w in (1, 2, 3, 4)}
    teams |= {w: {1: {"B", "C", "F"}, 2: {"A", "D", "E"}} for w in (5, 6)}
    played = {
        "A": {1: 20.0, 2: 20.0, 6: 20.0},
        "B": dict.fromkeys(WEEKS, 10.0),
        "C": {1: 4.0, 2: 4.0, 4: 4.0},
        "D": dict.fromkeys(WEEKS, 12.0),
        "E": dict.fromkeys(WEEKS, 8.0),
        "F": {1: 9.0, 2: 9.0},
    }
    data = SeasonData(
        lineup_seats(["RB", "RB", "BN"]),
        dict.fromkeys(played, Position.RB),
        {w: {t: frozenset(r) for t, r in found.items()} for w, found in teams.items()},
        {w: {p: by[w] for p, by in played.items() if w in by} for w in WEEKS},
        {w: {Position.RB: 6.0} for w in WEEKS},
    )
    return InjuryBase(data, WEEKS, {p: f"Player {p}" for p in played})


def _health(weeks: tuple[int, ...] = WEEKS) -> Health:
    hurt = {"A": frozenset({3, 5}), "C": frozenset({3}), "F": frozenset({3})}
    return Health(hurt, frozenset("ABCDF"), frozenset(weeks))


def _sums(luck: InjuryLuck) -> dict[int, float]:
    return {t.team: t.points for t in luck.teams}


def test_the_week_out_costs_the_team_that_had_him() -> None:
    luck = injury_luck(_base(), _health())
    # A: 20 a game against a free back's 6 = 14, once for each team. C would not have
    # started, F has too few games, and the bye (week 4) costs nothing.
    assert _sums(luck) == {1: 14.0, 2: 14.0}
    first = next(t for t in luck.teams if t.team == 1)
    assert [(p.name, p.weeks, p.points) for p in first.players] == [("Player A", (3,), 14.0)]
    assert [(p.player, p.weeks) for p in first.too_few] == [("F", (3,))]
    for team in luck.teams:
        assert team.points == sum(p.points for p in team.players) == sum(team.by_week.values())
    assert (luck.matched, luck.unmatched) == (5, 1)  # E is in no file
    assert luck.missing_weeks == ()


def test_a_week_the_files_lack_is_not_counted() -> None:
    luck = injury_luck(_base(), _health((1, 2, 3, 4, 6)))
    assert _sums(luck) == {1: 14.0, 2: 0.0}
    assert luck.missing_weeks == (5,)


def _roster(
    week: int, player: str, status: str = "ACT", code: str = "A01", game: str = "REG"
) -> dict[str, str]:
    return {
        "game_type": game, "week": str(week), "team": "KC", "status": status,
        "status_description_abbr": code, "gsis_id": f"g{player}", "sleeper_id": f"{player}.0",
    }  # fmt: skip


def _report(week: int, player: str, status: str, words: str = "Knee") -> dict[str, str]:
    return {
        "game_type": "REG", "week": str(week), "gsis_id": f"g{player}",
        "report_status": status, "report_primary_injury": words,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("status", "code", "report", "hurt"),
    [
        ("RES", "R01", None, True),
        ("RES", "R04", None, True),
        ("RES", "R48", None, True),
        ("RES", "R40", None, False),  # a reserve code we can't name
        ("RES", "A01", "Out", True),
        ("INA", "A01", "Out", True),
        ("INA", "A01", "Questionable", True),
        ("INA", "A01", None, False),  # healthy and inactive
        ("ACT", "A01", "Questionable", False),
        ("DEV", "P01", "Out", False),
        ("CUT", "R01", None, False),
        ("EXE", "E02", None, False),
    ],
)
def test_who_counts_as_out_hurt(status: str, code: str, report: str | None, hurt: bool) -> None:
    listed = [] if report is None else [_report(1, "7", report)]
    found = health_of([_roster(1, "7", status, code)], listed)
    assert (1 in found.hurt.get("7", ())) is hurt
    assert found.known == {"7"}
    assert found.weeks == {1}


def test_a_rest_day_and_the_playoffs_count_for_nothing() -> None:
    rest = _report(1, "7", "Out", "Not injury related - personal matter")
    found = health_of([_roster(1, "7", "INA"), _roster(19, "7", "RES", "R01", "WC")], [rest])
    assert found.hurt == {}
    assert found.weeks == {1}


def _files(health: Health | None = None) -> Files:
    found = health or _health()
    return Files(found, found)


def test_the_files_are_read_once_a_day_and_a_failure_keeps_the_last() -> None:
    now = [0.0]
    reads: list[int] = []
    broken = [True]

    def read(season: int) -> Files:
        reads.append(season)
        if broken[0]:
            raise NflverseError("down")
        return _files()

    store = HealthStore(read, lambda: now[0])
    assert store.get(2026) is None
    assert store.get(2026) is None
    assert len(reads) == 1
    broken[0] = False
    now[0] += AFTER_FAILURE_S
    assert store.get(2026) == _files()
    broken[0] = True
    now[0] += EVERY_S
    assert store.get(2026) == _files()
    assert len(reads) == 3


def test_espn_players_are_matched_by_their_espn_number() -> None:
    row = _roster(1, "7", "RES", "R01") | {"espn_id": "4001"}
    assert health_of([row], [], "espn_id").hurt == {"4001": {1}}


def test_one_reading_of_the_files_gives_both_sites_players() -> None:
    rows = [
        _roster(1, "7", "RES", "R01") | {"espn_id": "4001"},
        _roster(2, "7", "ACT") | {"espn_id": "4001"},
        _roster(2, "8", "INA") | {"espn_id": ""},
    ]
    listed = [_report(2, "8", "Doubtful")]
    # An iterator gives its rows once, as a file does.
    both = healths_of(iter(rows), iter(listed), ("sleeper_id", "espn_id"))
    assert both == [health_of(rows, listed), health_of(rows, listed, "espn_id")]
    assert both[0].hurt == {"7": {1}, "8": {2}}
    assert both[1].known == {"4001"}


def _history() -> dict[str, Any]:
    """An ESPN league of two teams over four weeks; player 1 scores nothing in week 4."""

    def week(n: int) -> dict[str, Any]:
        teams = []
        for team, players in ((1, [1, 2, 5]), (2, [3, 4])):
            points = {str(p): 20.0 if p == 1 else 5.0 for p in players if not (p == 1 and n == 4)}
            teams.append(
                {"id": team, "players": players, "starters": players[:2], "points": points}
            )
        return {"week": n, "teams": teams}

    return {
        "season": 2026,
        "lineupSlotCounts": {"2": 2, "20": 2},
        "weeks": [week(n) for n in (1, 2, 3, 4)],
        "moves": [],
        "players": [{"id": i, "fullName": f"P{i}", "defaultPositionId": 2} for i in range(1, 6)],
    }


ESPN = "/api/v1/espn/leagues/555/"


def _served(files: Files | None) -> FastAPI:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))

    def read(_season: int) -> Files:
        if files is None:
            raise NflverseError("down")
        return files

    app.state.injury_health = HealthStore(read)
    return app


def test_an_espn_league_is_counted_from_its_history() -> None:
    health = Health({"1": frozenset({4})}, frozenset("12345"), frozenset((1, 2, 3, 4)))
    nothing = Health({}, frozenset(), frozenset())
    with TestClient(_served(Files(sleeper=nothing, espn=health))) as api:
        assert api.get(ESPN + "injury-luck").status_code == 404
        assert api.post(ESPN + "transactions", json=_history()).status_code == 200
        answer = api.get(ESPN + "injury-luck")
        assert answer.status_code == 200, answer.text
        body = answer.json()
    # Player 1 averages 20; no free player's score is known in a league this small.
    assert [(t["team"], t["points"], t["place"]) for t in body["teams"]] == [
        (1, 0.0, 1),
        (2, 0.0, 1),
    ]
    assert body["weeks"] == [1, 2, 3, 4]
    assert body["missingWeeks"] == []
    assert (body["matched"], body["unmatched"]) == (5, 0)


def test_unreadable_files_are_said_so() -> None:
    with TestClient(_served(None)) as api:
        assert api.post(ESPN + "transactions", json=_history()).status_code == 200
        down = api.get(ESPN + "injury-luck")
    assert down.status_code == 503
    assert "injury files" in down.json()["detail"]


@pytest.mark.parametrize("path", ["sleeper/leagues/123/", "espn/leagues/555/"])
def test_no_key_no_answer(path: str) -> None:
    with TestClient(create_app(Settings(environment="test", api_token=SecretStr("k" * 32)))) as api:
        assert api.get(f"/api/v1/{path}injury-luck").status_code == 401
