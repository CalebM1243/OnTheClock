"""Title odds through the route, on a made-up four-team Sleeper league (issue #949)."""

from __future__ import annotations

from typing import Any

import pytest

LEAGUE = "1180000000000000777"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds"
# Weeks 1-3 are the regular season (teams 4 and 3 win most), weeks 4-5 the playoffs.
PAIRS = {1: [(1, 2), (3, 4)], 2: [(1, 3), (2, 4)], 3: [(1, 4), (2, 3)]}
SCORE = {1: 90.0, 2: 100.0, 3: 110.0, 4: 120.0}


def _matchups(week: int, points: dict[int, float], pairs: list[tuple[int, int]]) -> list[Any]:
    out = []
    for m, (a, b) in enumerate(pairs, start=1):
        for t in (a, b):
            out.append(
                {"roster_id": t, "matchup_id": m, "points": points.get(t, 0.0), "starters": [],
                 "players": [], "players_points": {}}
            )  # fmt: skip
    return out


def _loser(winner: int | None, a: int, b: int) -> int | None:
    return None if winner is None else (b if winner == a else a)


def _bracket(semi: tuple[int | None, int | None], final: int | None = None) -> list[dict[str, Any]]:
    """Four teams: 1 plays 4, 2 plays 3 (seeds 4,3,2,1 give 4v1 and 3v2), then the final."""
    w1, w2 = semi
    return [
        {"r": 1, "m": 1, "t1": 4, "t2": 1, "w": w1, "l": _loser(w1, 4, 1)},
        {"r": 1, "m": 2, "t1": 3, "t2": 2, "w": w2, "l": _loser(w2, 3, 2)},
        {"r": 2, "m": 3, "t1": w1, "t2": w2, "t1_from": {"w": 1}, "t2_from": {"w": 2},
         "w": final, "l": None, "p": 1},
        {"r": 2, "m": 4, "t1": None, "t2": None, "t1_from": {"l": 1}, "t2_from": {"l": 2},
         "w": None, "l": None, "p": 3},
    ]  # fmt: skip


def _league(
    fake: Any,
    *,
    week: int,
    season_type: str = "regular",
    status: str = "in_season",
    semi_points: dict[int, float] | None = None,
    final_points: dict[int, float] | None = None,
    bracket: Any = ...,
    settings: dict[str, Any] | None = None,
) -> None:
    r = fake.responses
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE, "season": "2026", "status": status, "total_rosters": 4,
        "roster_positions": ["QB"], "scoring_settings": {},
        "settings": {"type": 0, "playoff_week_start": 4, "playoff_teams": 4, **(settings or {})},
    }  # fmt: skip
    r[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": i, "owner_id": str(i), "settings": {}} for i in range(1, 5)
    ]
    r["/state/nfl"] = {"season": "2026", "season_type": season_type, "week": week}
    for w, pairs in PAIRS.items():
        r[f"/league/{LEAGUE}/matchups/{w}"] = _matchups(w, SCORE if w < week else {}, pairs)
    r[f"/league/{LEAGUE}/matchups/4"] = _matchups(4, semi_points or {}, [(4, 1), (3, 2)])
    r[f"/league/{LEAGUE}/matchups/5"] = _matchups(5, final_points or {}, [(1, 3)])
    if bracket is not ...:
        r[f"/league/{LEAGUE}/winners_bracket"] = bracket
    r["/user/alice"] = {"user_id": "3", "username": "alice"}


def _api() -> Any:
    from fastapi.testclient import TestClient

    from ontheclock.config import Settings
    from ontheclock.main import create_app

    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _get(fake: Any) -> dict[str, Any]:
    with _api() as api:
        response = api.get(ROUTE, params={"user": "alice"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _by_team(bracket: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {t["team"]: t for t in bracket["teams"]}


def test_the_regular_season_has_no_bracket_and_reads_no_playoff_week(fake_sleeper: Any) -> None:
    _league(fake_sleeper, week=3)
    body = _get(fake_sleeper)
    assert body["bracket"] is None
    assert body["inSeason"] is True
    assert not any("winners_bracket" in c or c.endswith(("/4", "/5")) for c in fake_sleeper.calls)


def test_the_semifinals_before_kickoff_follow_the_real_bracket(fake_sleeper: Any) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))
    body = _get(fake_sleeper)
    bracket = body["bracket"]
    assert bracket["round"] == "semifinals"
    assert bracket["week"] == 4
    assert bracket["basis"] == "points"
    assert bracket["twoWeek"] is False
    teams = _by_team(bracket)
    assert sum(t["title"] for t in teams.values()) == pytest.approx(1.0)
    assert all(t["state"] == "in" for t in teams.values())
    assert teams[4]["opponent"] == 1
    assert teams[3]["opponent"] == 2
    assert teams[4]["title"] > teams[3]["title"] > teams[2]["title"] > teams[1]["title"]
    assert teams[4]["winThis"] > 0.5 > teams[1]["winThis"]
    assert teams[4]["winThis"] + teams[1]["winThis"] == pytest.approx(1.0)
    assert teams[4]["projected"] > teams[1]["projected"]
    assert bracket["teams"][0]["team"] == 4  # best first
    # the weekly chart keeps its meaning: odds after each regular week
    assert body["weeks"] == [1, 2, 3]
    assert body["inSeason"] is False


def test_a_team_that_lost_is_out_and_the_final_has_two_teams(fake_sleeper: Any) -> None:
    _league(
        fake_sleeper,
        week=5,
        semi_points={4: 80.0, 1: 130.0, 3: 120.0, 2: 100.0},
        bracket=_bracket((1, 3)),
    )
    bracket = _get(fake_sleeper)["bracket"]
    teams = _by_team(bracket)
    assert bracket["round"] == "final"
    assert bracket["week"] == 5
    assert teams[4]["state"] == "out"
    assert teams[4]["outRound"] == "semifinals"
    assert teams[4]["title"] == 0.0
    assert teams[2]["state"] == "out"
    assert teams[2]["outRound"] == "semifinals"
    assert teams[1]["state"] == "in"
    assert teams[3]["state"] == "in"
    assert teams[1]["title"] + teams[3]["title"] == pytest.approx(1.0)
    assert teams[1]["opponent"] == 3


def test_a_failed_bracket_read_is_rebuilt_from_the_seeds_and_says_so(fake_sleeper: Any) -> None:
    _league(
        fake_sleeper,
        week=5,
        semi_points={4: 80.0, 1: 130.0, 3: 120.0, 2: 100.0},
    )
    fake_sleeper.broken[f"/league/{LEAGUE}/winners_bracket"] = 500
    bracket = _get(fake_sleeper)["bracket"]
    teams = _by_team(bracket)
    assert bracket["round"] == "final"
    assert "could not be read" in bracket["note"]
    assert "rebuilt from the seeds" not in bracket["caveats"]  # the note says it once
    assert teams[1]["state"] == "in"
    assert teams[3]["state"] == "in"
    assert teams[4]["outRound"] == "semifinals"


def test_an_answer_that_is_not_a_bracket_is_rebuilt_too(fake_sleeper: Any) -> None:
    _league(fake_sleeper, week=4, bracket={"nonsense": True})
    bracket = _get(fake_sleeper)["bracket"]
    assert bracket["round"] == "semifinals"
    assert "rebuilt from the seeds" in bracket["caveats"]
    assert sum(t["title"] for t in bracket["teams"]) == pytest.approx(1.0)


def test_a_finished_league_has_one_champion(fake_sleeper: Any) -> None:
    _league(
        fake_sleeper,
        week=18,
        season_type="post",
        status="complete",
        semi_points={4: 80.0, 1: 130.0, 3: 120.0, 2: 100.0},
        final_points={1: 99.0, 3: 140.0},
        bracket=_bracket((1, 3), final=3),
    )
    bracket = _get(fake_sleeper)["bracket"]
    teams = _by_team(bracket)
    assert bracket["round"] == "done"
    assert bracket["week"] is None
    assert teams[3]["state"] == "champion"
    assert teams[3]["title"] == 1.0
    assert teams[1]["state"] == "out"
    assert teams[1]["outRound"] == "final"
    assert sum(t["title"] for t in teams.values()) == 1.0


def test_nothing_more_is_read_before_the_playoffs_start(fake_sleeper: Any) -> None:
    _league(fake_sleeper, week=4, bracket=_bracket((None, None)))
    _get(fake_sleeper)
    assert f"/league/{LEAGUE}/matchups/5" not in fake_sleeper.calls


@pytest.mark.parametrize(
    "bracket",
    [
        [{"r": "two", "m": 1, "t1": 4, "t2": 1, "w": None, "l": None, "p": 1}],
        [{"r": 1, "m": 1, "t1": 4, "t2": 99, "w": None, "l": None, "p": 1}],
        [{"r": 1, "m": 1, "t1": 4, "t2": 4, "w": None, "l": None, "p": 1}],
    ],
    ids=["round-not-a-number", "team-not-in-league", "team-twice"],
)
def test_an_odd_bracket_is_rebuilt_not_an_error(fake_sleeper: Any, bracket: Any) -> None:
    _league(fake_sleeper, week=4, bracket=bracket)
    body = _get(fake_sleeper)
    assert body["bracket"]["round"] == "semifinals"
    assert "rebuilt from the seeds" in body["bracket"]["caveats"]
    assert sum(t["title"] for t in body["bracket"]["teams"]) == pytest.approx(1.0)


def test_a_week_that_is_over_but_not_decided_in_the_bracket_is_settled_from_the_points(
    fake_sleeper: Any,
) -> None:
    _league(
        fake_sleeper,
        week=5,
        semi_points={4: 80.0, 1: 130.0, 3: 120.0, 2: 100.0},
        bracket=_bracket((None, None)),
    )
    bracket = _get(fake_sleeper)["bracket"]
    teams = _by_team(bracket)
    assert bracket["round"] == "final"
    assert teams[4]["state"] == "out"
    assert teams[2]["state"] == "out"
    assert teams[1]["state"] == "in"
    assert teams[3]["state"] == "in"


def test_a_round_sleeper_has_not_decided_keeps_its_own_pairings(fake_sleeper: Any) -> None:
    """A hand-changed bracket (4 plays 2 and 3 plays 1): the round is settled from the
    points on those pairings, not on the ones the seeds would give."""
    own = [
        {"r": 1, "m": 1, "t1": 4, "t2": 2, "w": None, "l": None},
        {"r": 1, "m": 2, "t1": 3, "t2": 1, "w": None, "l": None},
        {"r": 2, "m": 3, "t1": None, "t2": None, "t1_from": {"w": 1}, "t2_from": {"w": 2},
         "w": None, "l": None, "p": 1},
    ]  # fmt: skip
    _league(
        fake_sleeper,
        week=5,
        semi_points={4: 80.0, 1: 130.0, 3: 120.0, 2: 100.0},
        bracket=own,
    )
    bracket = _get(fake_sleeper)["bracket"]
    teams = _by_team(bracket)
    assert bracket["round"] == "final"
    assert "rebuilt from the seeds" not in bracket["caveats"]
    assert [teams[t]["state"] for t in (1, 2, 3, 4)] == ["in", "in", "out", "out"]
    assert teams[2]["opponent"] == 1
