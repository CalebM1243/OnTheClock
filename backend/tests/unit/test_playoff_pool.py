"""The playoff bracket and the pool (#2221): the bracket by hand, reseeding, the games
adding up, the same start giving the same answer, and the route before, during and after."""

from __future__ import annotations

import random
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.lineups import nfl_bracket, playoff_pool
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

AFC = ["KC", "BUF", "BAL", "HOU", "PIT", "LAC", "DEN"]
NFC = ["DET", "PHI", "LAR", "TB", "MIN", "WAS", "GB"]
"""Seeds one to seven of the made-up season."""


def row(
    round_: str,
    home: str,
    away: str,
    *,
    score: tuple[int, int] | None = None,
    line: float | None = None,
    week: int = 1,
) -> dict[str, str]:
    return {
        "season": "2026",
        "week": str(week),
        "game_type": round_,
        "home_team": home,
        "away_team": away,
        "home_score": "" if score is None else str(score[0]),
        "away_score": "" if score is None else str(score[1]),
        "spread_line": "" if line is None else str(line),
        "location": "Neutral" if round_ == "SB" else "Home",
    }


def regular() -> list[dict[str, str]]:
    """A season in which each club's record puts it in its seed: it beats a club outside
    the playoffs as often as its place says."""
    rows = []
    for order, outside in ((AFC, "NYJ"), (NFC, "NYG")):
        for place, team in enumerate(order):
            for week in range(1, 9):
                won = week <= 8 - place
                rows.append(
                    row(
                        "REG", team, outside, score=(21, 14) if won else (14, 21),
                        line=7.0 - place, week=week,
                    )
                )  # fmt: skip
    return rows


def first_round(**scores: tuple[int, int]) -> list[dict[str, str]]:
    return [
        row("WC", order[host], order[7 - host], score=scores.get(order[host]), week=19)
        for order in (AFC, NFC)
        for host in (1, 2, 3)
    ]


def parsed(rows: list[dict[str, str]]) -> list[nfl_bracket.Game]:
    return nfl_bracket.parse(rows, 2026)


def test_the_seeds_come_from_the_first_round_and_the_records() -> None:
    assert nfl_bracket.seeds(parsed(regular() + first_round())) == {"AFC": AFC, "NFC": NFC}


def test_nothing_before_the_first_round_is_set() -> None:
    assert nfl_bracket.seeds(parsed(regular())) is None
    assert nfl_bracket.play_out(parsed(regular())) is None


def test_the_expected_games_add_up_to_the_games_to_be_played() -> None:
    clubs = nfl_bracket.play_out(parsed(regular() + first_round()), runs=2000)
    assert clubs is not None

    assert sum(c.games_left for c in clubs) == pytest.approx(2 * 13)
    assert sum(c.champion for c in clubs) == pytest.approx(1.0)
    assert sum(c.super_bowl for c in clubs) == pytest.approx(2.0)
    rested = {c.team: c for c in clubs if c.seed == 1}
    assert all(c.divisional == 1.0 for c in rested.values())


def test_the_same_start_gives_the_same_answer() -> None:
    games = parsed(regular() + first_round())
    assert nfl_bracket.play_out(games, runs=500) == nfl_bracket.play_out(games, runs=500)


def test_the_best_seed_meets_the_lowest_left_after_an_upset() -> None:
    # The seventh seed wins at the second's; the other two hosts win.
    scores = {"BUF": (10, 20), "BAL": (20, 10), "HOU": (20, 10)}
    games = parsed(regular() + first_round(**scores))
    order = nfl_bracket.seeds(games)
    assert order is not None
    bracket = nfl_bracket._Bracket(games, order, nfl_bracket.ratings(games))
    reached: dict[str, list[str]] = {r: [] for r in nfl_bracket.ROUNDS}

    bracket.conference("AFC", random.Random(1), reached)  # noqa: S311

    assert reached["DIV"] == ["KC", "DEN", "BAL", "HOU"]
    clubs = {c.team: c for c in nfl_bracket.play_out(games, runs=500) or []}
    assert (clubs["BUF"].out, clubs["BUF"].games_left, clubs["BUF"].played) == (True, 0.0, 1)


def finished() -> list[dict[str, str]]:
    """The season with every playoff game played: DET won it."""
    rows = regular() + first_round(BUF=(20, 10), BAL=(20, 10), HOU=(20, 10),
                                   PHI=(20, 10), LAR=(20, 10), TB=(20, 10))  # fmt: skip
    rows += [
        row("DIV", "KC", "HOU", score=(20, 10)),
        row("DIV", "BUF", "BAL", score=(20, 10)),
        row("DIV", "DET", "TB", score=(20, 10)),
        row("DIV", "PHI", "LAR", score=(20, 10)),
        row("CON", "KC", "BUF", score=(20, 10)),
        row("CON", "DET", "PHI", score=(20, 10)),
        row("SB", "KC", "DET", score=(10, 24)),
    ]
    return rows


def test_a_played_super_bowl_names_the_champion() -> None:
    clubs = {c.team: c for c in nfl_bracket.play_out(parsed(finished()), runs=50) or []}

    assert (clubs["DET"].champion, clubs["KC"].champion) == (1.0, 0.0)
    assert sum(c.games_left for c in clubs.values()) == pytest.approx(0.0)


def weeks(*players: tuple[str, str, str, list[float]]) -> list[Any]:
    out: list[Any] = [[] for _ in range(18)]
    for pid, position, team, scores in players:
        for week, value in enumerate(scores):
            out[week].append(
                {
                    "player_id": pid,
                    "team": team,
                    "stats": {"gp": 1, "pts_ppr": value, "pts_std": value / 2},
                    "player": {"first_name": "P", "last_name": pid, "position": position},
                }
            )
    return out


def test_a_player_is_his_last_eight_games_times_the_games_left() -> None:
    clubs = nfl_bracket.play_out(parsed(regular() + first_round()), runs=500) or []
    found = playoff_pool.scored(
        weeks(
            ("a", "RB", "KC", [100.0, *[10.0] * 8]),
            ("b", "WR", "KC", [20.0]),
            ("c", "QB", "NYJ", [30.0]),
            ("d", "TE", "BUF", [8.0]),
        ),
        "ppr",
    )

    picks = {p.player_id: p for p in playoff_pool.picks(found, clubs, {"b": "IR", "d": "Out"})}

    kc = next(c for c in clubs if c.team == "KC")
    assert (picks["a"].per_game, picks["a"].games) == (10.0, 8)
    assert picks["a"].expected == pytest.approx(10.0 * kc.games_left)
    assert (picks["b"].expected, picks["b"].injury) == (0.0, "IR")
    assert picks["d"].expected > 0  # hurt, but not out for the season
    assert "c" not in picks  # his club is at home


def client(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, str]]) -> TestClient:
    async def kept(_: object) -> list[dict[str, str]]:
        return rows

    monkeypatch.setattr("ontheclock.waivers.matchup.GameLines.rows", kept)
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=1000)))


def sleeper(fake: FakeSleeperAPI) -> None:
    fake.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    fake.router.get(url__regex=r".*/stats/nfl/2026/.*").respond(
        json=weeks(("a", "RB", "KC", [10.0]))[0]
    )
    fake.router.get(url__regex=r".*/projections/nfl/2026/.*").respond(json=[])


def test_the_route_waits_for_the_bracket(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    sleeper(fake_sleeper)
    with client(monkeypatch, regular()) as api:
        answer = api.get("/api/v1/playoff-pool")

    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "season": 2026, "status": "waiting", "champion": None, "clubs": [], "players": [],
    }  # fmt: skip


def test_the_route_lists_clubs_and_players_and_works_it_out_once(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    sleeper(fake_sleeper)
    with client(monkeypatch, regular() + first_round()) as api:
        first = api.get("/api/v1/playoff-pool").json()
        runs: list[int] = []
        monkeypatch.setattr(nfl_bracket, "play_out", lambda *a, **k: runs.append(1))
        again = api.get("/api/v1/playoff-pool").json()
        bad = api.get("/api/v1/playoff-pool", params={"scoring": "x"})

    assert first["status"] == "open"
    assert len(first["clubs"]) == 14
    assert [p["playerId"] for p in first["players"]] == ["a"]
    assert again == first
    assert runs == []
    assert bad.status_code == 422


def test_the_route_says_when_the_schedule_cant_be_read(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    sleeper(fake_sleeper)

    async def none(_: object) -> None:
        return None

    with client(monkeypatch, []) as api:
        monkeypatch.setattr("ontheclock.waivers.matchup.GameLines.rows", none)
        assert api.get("/api/v1/playoff-pool").status_code == 503


def test_the_route_keeps_last_januarys_pool_after_the_new_year_turns(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    sleeper(fake_sleeper)
    fake_sleeper.responses["/state/nfl"] = {"season": "2027", "season_type": "off", "week": 0}
    with client(monkeypatch, finished()) as api:
        answer = api.get("/api/v1/playoff-pool").json()

    assert (answer["season"], answer["status"], answer["champion"]) == (2026, "over", "DET")
    assert [(p["playerId"], p["team"]) for p in answer["players"]] == [("a", "KC")]
