"""The playoff odds' parts one by one: wins and ties, the scoring model, swing weeks,
schedules, the Sleeper service (cache, shared reads, payload guards, divisions) and the
ESPN games."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper.schemas import SleeperUser
from ontheclock.backtest.season import SeasonFormat
from ontheclock.backtest.season import round_robin as season_round_robin
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason, TeamRecord, TeamWeek, Week
from ontheclock.playoffodds import service as service_module
from ontheclock.playoffodds.convert import NotASeasonError
from ontheclock.playoffodds.espn import EspnGame, espn_games
from ontheclock.playoffodds.service import (
    KEEP_SECONDS,
    MAX_KEPT,
    MAX_NAME,
    OddsNotReadyError,
    OddsService,
    _divisions,
    _owners,
    report_of,
    team_names_of,
)
from ontheclock.playoffodds.weekly import (
    PRIOR_SPREAD,
    PRIOR_WEEKS,
    SPREAD_SCALE,
    SeasonGames,
    _model,
    _wins,
    odds_after,
    swing_weeks,
)

NOW = datetime(2026, 11, 1, tzinfo=UTC)

# ------------------------------------------------------------------------ wins


def _w(points: list[list[float]], opponent: list[list[int]], median: bool = False) -> list[float]:
    scored = np.array(points, dtype=float)[None, :, :]
    opp = np.array(opponent, dtype=np.int64)[None, :, :]
    return [float(x) for x in _wins(scored, opp, median)[0]]


def test_a_tied_game_is_half_a_win_each() -> None:
    assert _w([[100.0], [100.0], [90.0], [80.0]], [[1, 0, 3, 2]]) == [0.5, 0.5, 1.0, 0.0]


def test_a_bye_or_an_unread_pairing_is_no_game() -> None:
    assert _w([[100.0], [90.0], [500.0]], [[1, 0, -1]]) == [1.0, 0.0, 0.0]
    assert _w([[100.0], [90.0], [500.0]], [[1, 0, -2]]) == [1.0, 0.0, 0.0]


def test_the_median_game_is_one_more_win_or_loss_and_a_tie_is_half() -> None:
    points = [[100.0], [90.0], [80.0], [70.0]]
    opponent = [[1, 0, 3, 2]]
    assert _w(points, opponent) == [1.0, 0.0, 1.0, 0.0]
    # Median 85: teams 0 and 1 beat it.
    assert _w(points, opponent, median=True) == [2.0, 1.0, 1.0, 0.0]
    # Three teams: the median is the middle score, which ties itself.
    assert _w([[100.0], [90.0], [80.0]], [[-1, -1, -1]], median=True) == [1.0, 0.5, 0.0]


def test_wins_add_up_over_weeks() -> None:
    points = [[100.0, 10.0], [90.0, 20.0]]
    assert _w(points, [[1, 0], [1, 0]]) == [1.0, 1.0]


# ----------------------------------------------------------------- the model


def test_one_week_uses_the_prior_spread_and_shrinks_toward_the_league() -> None:
    mean, spread = _model(np.array([[120.0], [80.0]]))
    assert spread == pytest.approx(SPREAD_SCALE * PRIOR_SPREAD * 100.0)
    shrink = (120.0 * 1 + 100.0 * PRIOR_WEEKS) / (1 + PRIOR_WEEKS)
    assert mean.tolist() == pytest.approx([shrink, 200.0 - shrink])


def test_more_weeks_blend_the_league_spread_with_the_prior() -> None:
    points = np.array([[110.0, 90.0, 100.0], [100.0, 100.0, 100.0]])
    mean, spread = _model(points)
    residual = (100 + 100 + 0) / (2 * 2)  # squared deviations from own means, df 2 each
    evidence = 4
    prior = (PRIOR_SPREAD * 100.0) ** 2
    blended = (residual * evidence + prior * 20.0) / (evidence + 20.0)
    assert spread == pytest.approx(SPREAD_SCALE * np.sqrt(blended))
    assert mean.tolist() == pytest.approx([100.0, 100.0])


# --------------------------------------------------------------- swing weeks


def test_swing_weeks_keep_each_teams_biggest_and_order_by_size_week_team() -> None:
    curves = [
        [0.5, 0.6, 0.2],  # biggest: -0.4 into week 3
        [0.5, 0.9, 0.9],  # +0.4 into week 2
        [0.5, 0.1, 0.1],  # -0.4 into week 2
        [0.5, 0.5, 0.5],  # never moves: left out
    ]
    assert swing_weeks(curves, count=5) == [(1, 2, 0.4), (2, 2, -0.4), (0, 3, -0.4)]
    assert swing_weeks(curves, count=1) == [(1, 2, 0.4)]


# ------------------------------------------------------------------ schedules


def _games(teams: int, regular: int, opponent: np.ndarray[Any, Any]) -> SeasonGames:
    fmt = SeasonFormat(regular_weeks=regular, playoff_teams=2)
    points = np.tile(np.arange(100.0, 100.0 + teams)[:, None], (1, fmt.weeks))
    return SeasonGames(points, opponent, fmt)


def test_known_pairings_are_kept_and_only_unknown_weeks_are_drawn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    real = season_round_robin

    def counting(teams: int, weeks: int, rng: np.random.Generator) -> Any:
        calls.append(weeks)
        return real(teams, weeks, rng)

    monkeypatch.setattr("ontheclock.playoffodds.weekly.round_robin", counting)
    known = np.array([[1, 0, 3, 2]] * 3, dtype=np.int64)
    odds_after(_games(4, 3, known), 1, sims=10)
    assert calls == []
    unknown = known.copy()
    unknown[2] = -2
    odds_after(_games(4, 3, unknown), 1, sims=10)
    assert len(calls) == 10  # one draw per simulated season, for the one unknown week


# ------------------------------------------------------------- report_of labels


def _season(start: int = 1, regular: int = 4, teams: int = 4, scored: int = 4) -> LeagueSeason:
    """Team 1 scores 200 from its third week on, 50 before."""
    ring = list(range(teams))
    weeks = []
    for w in range(regular + 2):
        pairs = {}
        for a in range(teams // 2):
            x, y = ring[a], ring[teams - 1 - a]
            pairs[x], pairs[y] = a + 1, a + 1
        ring = [ring[0], ring[-1], *ring[1:-1]]
        row = []
        for t in range(teams):
            pts = (200.0 if w >= 2 else 50.0) if t == 0 else 100.0 + t
            row.append(
                TeamWeek(roster_id=t + 1, matchup_id=pairs[t], points=pts if w < scored else 0.0)
            )
        weeks.append(Week(week=start + w, teams=tuple(row)))
    return LeagueSeason(
        league_hash="x",
        season="2026",
        kind=LeagueKindCode.REDRAFT,
        teams=teams,
        roster_positions=("QB",),
        scoring={},
        settings={"start_week": start, "playoff_week_start": start + regular, "playoff_teams": 2},
        rosters=tuple(TeamRecord(roster_id=t + 1) for t in range(teams)),
        weeks=tuple(weeks),
    )


@pytest.mark.parametrize("start", [1, 3])
def test_the_swing_week_is_the_leagues_own_week_number(start: int) -> None:
    report = report_of(_season(start=start), through=None, divisions=None, sims=200, now=NOW)
    assert report.weeks == tuple(range(start, start + 4))
    assert report.swings
    for team, week, change in report.swings:
        curve = next(t.playoffs for t in report.teams if t.team == team)
        moves = [curve[i] - curve[i - 1] for i in range(1, len(curve))]
        biggest = max(range(len(moves)), key=lambda i: abs(moves[i]))
        assert week == report.weeks[biggest + 1]  # the week the move happened in
        assert change == pytest.approx(moves[biggest], abs=1e-4)


# ------------------------------------------------------------ Sleeper service

LEAGUE = "123456789"


class FakeClient:
    def __init__(self, *, season: str = "2026", state: dict[str, Any] | None = None) -> None:
        self.calls: list[str] = []
        self.gates: dict[str, asyncio.Event] = {}
        teams = 4
        self.responses: dict[str, Any] = {
            f"/league/{LEAGUE}": {
                "league_id": LEAGUE, "season": season, "total_rosters": teams,
                "roster_positions": ["QB"], "scoring_settings": {},
                "settings": {"type": 0, "playoff_week_start": 4, "playoff_teams": 2},
            },
            f"/league/{LEAGUE}/rosters": [
                {"roster_id": t + 1, "owner_id": str(t + 1),
                 "co_owners": ["99"] if t == 2 else None, "settings": {}}
                for t in range(teams)
            ],
            f"/league/{LEAGUE}/users": [],
        }  # fmt: skip
        for w in (1, 2, 3):
            self.responses[f"/league/{LEAGUE}/matchups/{w}"] = [
                {"roster_id": t + 1, "matchup_id": 1 + (t // 2), "points": 100.0 + t}
                for t in range(teams)
            ]
        self.state = state or {"season": season, "season_type": "regular", "week": 3}

    async def get_raw(self, path: str) -> Any:
        self.calls.append(path)
        gate = self.gates.get(path)
        if gate is not None:
            await gate.wait()
        return self.responses[path]

    async def get_raw_nfl_state(self) -> Any:
        self.calls.append("state")
        return self.state

    async def get_user(self, name: str) -> SleeperUser:
        self.calls.append(f"user:{name}")
        if name == "ghost":
            raise NotFoundError("no such user")
        return SleeperUser(user_id={"alice": "3", "bob": "99"}.get(name, "1000"))


def _service(client: FakeClient, clock: list[float] | None = None) -> OddsService:
    now = clock if clock is not None else [0.0]
    return OddsService(client, monotonic=lambda: now[0], sims=20)  # type: ignore[arg-type]


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.mark.parametrize(
    ("state", "weeks"),
    [
        ({"season": "2026", "season_type": "regular", "week": 3}, (1, 2)),
        ({"season": "2026", "season_type": "regular", "week": 2}, (1,)),
        ({"season": "2026", "season_type": "post", "week": 18}, (1, 2, 3)),
        ({"season": "2026", "season_type": "off", "week": 1}, (1, 2, 3)),
        ({"season": "2027", "season_type": "regular", "week": 1}, (1, 2, 3)),
        ({"season": "2026", "season_type": "regular", "week": None}, (1, 2, 3)),
    ],
)
def test_the_running_week_is_left_out_only_in_the_leagues_regular_season(
    state: dict[str, Any], weeks: tuple[int, ...]
) -> None:
    report, _ = _run(_service(FakeClient(state=state)).report(LEAGUE, None))
    assert report.weeks == weeks


def test_your_team_is_found_by_owner_or_co_owner_without_rereading_rosters() -> None:
    client = FakeClient()
    service = _service(client)

    async def go() -> list[int | None]:
        return [
            (await service.report(LEAGUE, name))[1]
            for name in ("alice", "bob", "carol", "ghost", "ALICE")
        ]

    assert _run(go()) == [3, 3, None, None, 3]
    assert client.calls.count(f"/league/{LEAGUE}/rosters") == 1
    assert client.calls.count("user:alice") == 1  # the second lookup is remembered


def test_a_league_is_kept_ten_minutes_then_read_again() -> None:
    client, clock = FakeClient(), [0.0]
    service = _service(client, clock)
    _run(service.report(LEAGUE, None))
    clock[0] = KEEP_SECONDS - 1
    _run(service.report(LEAGUE, None))
    assert client.calls.count(f"/league/{LEAGUE}") == 1
    clock[0] = KEEP_SECONDS
    _run(service.report(LEAGUE, None))
    assert client.calls.count(f"/league/{LEAGUE}") == 2


def test_at_most_fifty_leagues_are_kept_oldest_dropped_first() -> None:
    client = FakeClient()
    base = {k.replace(LEAGUE, "{}"): v for k, v in client.responses.items()}
    ids = [str(100000000 + i) for i in range(MAX_KEPT + 1)]
    for league in ids:
        for key, value in base.items():
            client.responses[key.format(league)] = value
    service = _service(client)

    async def go() -> None:
        for league in ids:
            await service.report(league, None)
        await service.report(ids[-1], None)  # kept
        await service.report(ids[1], None)  # kept
        await service.report(ids[0], None)  # dropped: read again

    _run(go())
    reads = [c for c in client.calls if c.count("/") == 2 and c.startswith("/league/")]
    assert reads.count(f"/league/{ids[0]}") == 2
    assert reads.count(f"/league/{ids[1]}") == 1
    assert reads.count(f"/league/{ids[-1]}") == 1


def test_a_slow_league_holds_up_only_itself_and_askers_share_one_read() -> None:
    client = FakeClient()
    other = "987654321"
    for key, value in list(client.responses.items()):
        client.responses[key.replace(LEAGUE, other)] = value
    gate = asyncio.Event()
    client.gates[f"/league/{LEAGUE}/rosters"] = gate
    service = _service(client)

    async def go() -> None:
        slow_a = asyncio.create_task(service.report(LEAGUE, None))
        slow_b = asyncio.create_task(service.report(LEAGUE, None))
        await asyncio.sleep(0)
        fast, _ = await asyncio.wait_for(service.report(other, None), timeout=5)
        assert fast.weeks == (1, 2)
        assert not slow_a.done()
        assert not slow_b.done()
        gate.set()
        a, b = await asyncio.wait_for(asyncio.gather(slow_a, slow_b), timeout=5)
        assert a[0] is b[0]

    _run(go())
    assert client.calls.count(f"/league/{LEAGUE}") == 1


def test_a_failed_read_reaches_every_asker_and_is_not_kept() -> None:
    client = FakeClient()
    client.responses[f"/league/{LEAGUE}/rosters"] = {"not": "a list"}
    service = _service(client)

    async def go() -> None:
        results = await asyncio.gather(
            service.report(LEAGUE, None), service.report(LEAGUE, None), return_exceptions=True
        )
        assert all(isinstance(r, UnexpectedPayloadError) for r in results)

    _run(go())
    client.responses[f"/league/{LEAGUE}/rosters"] = []
    with pytest.raises(OddsNotReadyError):  # read again, not the kept failure
        _run(service.report(LEAGUE, None))


def test_a_cancelled_read_leaves_no_waiter_hanging() -> None:
    client = FakeClient()
    client.gates[f"/league/{LEAGUE}/rosters"] = asyncio.Event()
    service = _service(client)

    async def go() -> None:
        first = asyncio.create_task(service.report(LEAGUE, None))
        await asyncio.sleep(0)
        second = asyncio.create_task(service.report(LEAGUE, None))
        await asyncio.sleep(0)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(second, timeout=5)

    _run(go())


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (("league", "season", "26"), UnexpectedPayloadError),
        (("league", "season", None), UnexpectedPayloadError),
        (("settings", "playoff_week_start", 1), OddsNotReadyError),
        (("settings", "playoff_week_start", None), OddsNotReadyError),
        (("rosters", None, {"a": 1}), UnexpectedPayloadError),
        (("week", None, {"a": 1}), UnexpectedPayloadError),
        (("league", "league_id", None), OddsNotReadyError),
    ],
)
def test_payloads_that_make_no_season_are_refused(
    change: tuple[str, Any, Any], error: type
) -> None:
    client = FakeClient()
    where, key, value = change
    league = client.responses[f"/league/{LEAGUE}"]
    if where == "league":
        league[key] = value
    elif where == "settings":
        league["settings"][key] = value
    elif where == "rosters":
        client.responses[f"/league/{LEAGUE}/rosters"] = value
    else:
        client.responses[f"/league/{LEAGUE}/matchups/2"] = value
    with pytest.raises(error):
        _run(_service(client).report(LEAGUE, None))


def test_the_weeks_read_stop_at_the_playoffs_and_week_eighteen() -> None:
    client = FakeClient()
    _run(_service(client).report(LEAGUE, None))
    assert [c for c in client.calls if "/matchups/" in c] == [
        f"/league/{LEAGUE}/matchups/{w}" for w in (1, 2, 3)
    ]
    assert service_module.MAX_WEEK == 18


def test_divisions_are_read_only_when_the_league_has_two_or_more() -> None:
    rosters = [
        {"roster_id": 1, "settings": {"division": 1}},
        {"roster_id": 2, "settings": {"division": 2}},
        {"roster_id": 3, "settings": {"division": 3}},  # past the league's count
        {"roster_id": 4, "settings": {"division": 0}},
        {"roster_id": "5", "settings": {"division": 1}},
        {"roster_id": 6},
        "junk",
    ]
    league = {"settings": {"divisions": 2}}
    assert _divisions(league, rosters) == {1: 1, 2: 2}
    assert _divisions({"settings": {"divisions": 1}}, rosters) == {}
    assert _divisions({"settings": {}}, rosters) == {}
    assert _divisions({"settings": {"divisions": "2"}}, rosters) == {}
    one = [
        {"roster_id": 1, "settings": {"division": 1}},
        {"roster_id": 2, "settings": {"division": 1}},
    ]
    assert _divisions(league, one) == {}


def test_owners_map_each_owner_and_co_owner() -> None:
    rosters = [
        {"roster_id": 1, "owner_id": "a", "co_owners": ["b", 7]},
        {"roster_id": 2, "owner_id": None, "co_owners": "c"},
        {"roster_id": "3", "owner_id": "d"},
        "junk",
    ]
    assert _owners(rosters) == {"a": 1, "b": 1}


def test_divisions_reach_the_seeding() -> None:
    client = FakeClient(state={"season": "2026", "season_type": "post", "week": 18})
    league = client.responses[f"/league/{LEAGUE}"]
    league["settings"]["divisions"] = 2
    # Teams 1, 2 in division 1, teams 3, 4 in division 2; team 4 scores most, team 3
    # next, so plain seeding would take 3 and 4. Division winners: 4 and 2.
    for t, roster in enumerate(client.responses[f"/league/{LEAGUE}/rosters"]):
        roster["settings"] = {"division": 1 if t < 2 else 2}
    report, _ = _run(_service(client).report(LEAGUE, None))
    last = {t.team: t.playoffs[-1] for t in report.teams}
    assert last == {1: 0.0, 2: 1.0, 3: 0.0, 4: 1.0}


# ----------------------------------------------------------------------- ESPN


def test_espn_needs_two_playoff_teams() -> None:
    games = [EspnGame(1, 1, 2, 1.0, 2.0), EspnGame(1, 3, 4, 1.0, 2.0)]
    with pytest.raises(NotASeasonError, match="two teams"):
        espn_games(games, teams=[], finished=1, regular_weeks=3, playoff_teams=1)


def test_espn_playoff_games_set_points_but_no_regular_pairing() -> None:
    games = [EspnGame(1, 1, 2, 90.0, 80.0), EspnGame(1, 3, 4, 70.0, 60.0)]
    games += [EspnGame(2, 1, 4, 111.0, 99.0)]  # week 2 is the first playoff week
    season, done, _ = espn_games(games, teams=[], finished=2, regular_weeks=1, playoff_teams=2)
    assert done == 2
    assert season.opponent.shape == (1, 4)
    assert season.points[0, 1] == 111.0


def test_espn_a_team_with_no_game_yet_scores_the_league_average() -> None:
    games = [EspnGame(1, 1, 2, 90.0, 80.0), EspnGame(2, 1, 2, 70.0, 60.0)]
    season, _, ids = espn_games(
        games, teams=[1, 2, 3], finished=2, regular_weeks=3, playoff_teams=2
    )
    assert ids == [1, 2, 3]
    assert season.points[2, 0] == pytest.approx(75.0)
    assert season.points[0, 2] == pytest.approx(80.0)  # a week not played: its own average


def test_a_league_whose_playoffs_start_before_its_season_is_refused_before_any_week_read() -> None:
    for start, playoffs in ((1, 1), (5, 3)):
        client = FakeClient()
        settings = client.responses[f"/league/{LEAGUE}"]["settings"]
        settings["start_week"], settings["playoff_week_start"] = start, playoffs
        with pytest.raises(OddsNotReadyError, match="playoffs start"):
            _run(_service(client).report(LEAGUE, None))
        assert client.calls == [f"/league/{LEAGUE}"]


def test_usernames_remembered_are_bounded_oldest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "MAX_USERS", 2)
    client = FakeClient()
    service = _service(client)

    async def go() -> None:
        for name in ("alice", "bob", "carol", "bob", "alice"):
            await service.report(LEAGUE, name)

    _run(go())
    # alice was dropped when carol came in; bob was still kept.
    assert client.calls.count("user:alice") == 2
    assert client.calls.count("user:bob") == 1


def test_no_week_past_eighteen_is_read() -> None:
    client = FakeClient(state={"season": "2026", "season_type": "post", "week": 18})
    client.responses[f"/league/{LEAGUE}"]["settings"]["playoff_week_start"] = 25
    for w in range(4, 25):
        client.responses[f"/league/{LEAGUE}/matchups/{w}"] = client.responses[
            f"/league/{LEAGUE}/matchups/1"
        ]
    _run(_service(client).report(LEAGUE, None))
    weeks = [int(c.rsplit("/", 1)[1]) for c in client.calls if "/matchups/" in c]
    assert weeks == list(range(1, 19))


def test_only_names_managers_gave_their_teams_are_kept() -> None:
    users = [
        {"user_id": "1", "display_name": "alice", "metadata": {"team_name": " Aces "}},
        {"user_id": "2", "display_name": "bob", "metadata": {"team_name": "   "}},
        {"user_id": "3", "display_name": "carol", "metadata": None},
        {"user_id": "4", "metadata": {"team_name": "y" * 99}},
        {"user_id": 5, "metadata": {"team_name": "bad id"}},
        "not a user",
    ]
    rosters: list[Any] = [
        {"roster_id": 1, "owner_id": "1"},
        {"roster_id": 2, "owner_id": "2"},
        {"roster_id": 3, "owner_id": "3"},
        {"roster_id": 4, "owner_id": "4"},
        {"roster_id": 5, "owner_id": "5"},
        {"roster_id": "6", "owner_id": "1"},
        {"roster_id": 7, "owner_id": None},
        "not a roster",
    ]
    assert team_names_of(users, rosters) == {1: "Aces", 4: "y" * MAX_NAME}
    assert team_names_of({"not": "a list"}, rosters) == {}


def test_the_service_names_the_teams() -> None:
    client = FakeClient()
    client.responses[f"/league/{LEAGUE}/users"] = [
        {"user_id": "2", "metadata": {"team_name": "Two"}}
    ]
    report, _ = _run(_service(client).report(LEAGUE, None))
    assert report.team_names == {2: "Two"}
