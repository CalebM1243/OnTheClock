"""Today's injury news in a kept ESPN league (docs/WAIVERS.md, "Injury news"), on the
real league fixture. Sleeper is a stand-in: its names, positions and teams are real
(``sleeper-names.json``, from a 2026 projections read), its news is each test's."""

from __future__ import annotations

import asyncio
import json
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS, defense_team, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api import waivers as api_waivers
from ontheclock.config import Settings
from ontheclock.lineups.espn import keep_espn_week
from ontheclock.main import create_app
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import (
    EspnSnapshotPlayer,
    EspnWaiverSnapshot,
    SleeperStatus,
    live_player,
)
from ontheclock.waivers.espn_news import (
    RETRY_SECONDS,
    STATE_SECONDS,
    EspnNews,
    News,
    newer_statuses,
    sleeper_id,
)
from ontheclock.waivers.espn_store import EspnWaiverStore
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.service import WaiverService

DIR = Path(__file__).parent.parent / "fixtures" / "espn" / "league"
LEAGUE = "/api/v1/espn/leagues/11111111"
NAMES: dict[str, list[Any]] = json.loads((DIR / "sleeper-names.json").read_text(encoding="utf-8"))
SNAPSHOT: dict[str, Any] = json.loads(
    (DIR / "snapshots" / "waivers.json").read_text(encoding="utf-8")
)
WEEK, SEASON = SNAPSHOT["period"], SNAPSHOT["season"]
KICKER, QB_OUT_AT_READ = 4686361, 3139477
"""The person's only kicker, and their better quarterback."""


def _payload() -> dict[str, Any]:
    out = {}
    for pid, (name, position, team) in NAMES.items():
        first, _, last = name.partition(" ")
        out[pid] = {"first_name": first, "last_name": last, "position": position, "team": team}
    return out


def _index() -> SleeperIndex:
    return SleeperIndex.from_payload(_payload())


def _sleeper(espn_id: int) -> str:
    player = next(p for p in SNAPSHOT["players"] if p["id"] == espn_id)
    found = sleeper_id(EspnSnapshotPlayer.model_validate(player), _index())
    assert found is not None
    return found


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Sleeper:
    """What the news reads from Sleeper."""

    def __init__(self) -> None:
        self.week, self.kind, self.season = WEEK, "regular", str(SEASON)
        self.news: dict[str, tuple[str | None, datetime]] = {}
        self.down = False
        self.hang = 0.0
        self.reads = 0

    async def get_raw_nfl_state(self) -> dict[str, Any]:
        if self.down:
            raise OSError("down")
        await asyncio.sleep(self.hang)
        return {"season": self.season, "season_type": self.kind, "week": self.week}

    async def get_week_projections(self, season: str, week: int) -> list[SleeperStatRow]:
        self.reads += 1
        old = datetime(2026, 9, 1, tzinfo=UTC)
        rows = []
        for pid, (name, position, team) in NAMES.items():
            status, at = self.news.get(pid, (None, old))
            first, _, last = name.partition(" ")
            rows.append(
                SleeperStatRow.model_validate(
                    {
                        "player_id": pid,
                        "week": week,
                        "stats": {"pts_std": 5.0},
                        "player": {
                            "first_name": first,
                            "last_name": last,
                            "position": position,
                            "team": team,
                            "injury_status": status,
                            "news_updated": int(at.timestamp() * 1000),
                        },
                    }
                )
            )
        return rows

    def says(self, espn_id: int, status: str | None, *, after: float = 3600.0) -> None:
        """News about a player ``after`` seconds from now (negative: before the read)."""
        self.news[_sleeper(espn_id)] = (status, datetime.now(UTC) + timedelta(seconds=after))


class League:
    def __init__(self, client: TestClient, sleeper: Sleeper, clock: Clock) -> None:
        self.client, self.sleeper, self.clock = client, sleeper, clock

    def post(self, snapshot: dict[str, Any] = SNAPSHOT) -> dict[str, Any]:
        answer = self.client.post(f"{LEAGUE}/waivers", json=snapshot)
        assert answer.status_code == 200, answer.text
        body: dict[str, Any] = answer.json()
        return body

    def get(self, *, later: float = 3600.0) -> dict[str, Any]:
        self.clock.now += later
        answer = self.client.get(f"{LEAGUE}/waivers")
        assert answer.status_code == 200, answer.text
        body: dict[str, Any] = answer.json()
        return body


@pytest.fixture
def league() -> Any:
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, espn_injury_news=True)
    )
    with TestClient(app) as client:
        sleeper, clock = Sleeper(), Clock()

        async def players() -> Any:
            return _payload()

        app.state.espn_news = EspnNews(
            WaiverService(sleeper, monotonic=clock, in_season_form=False),  # type: ignore[arg-type]
            SleeperPlayerList(players, PlayerListLimits(min_players=0)),
            monotonic=clock,
            read_seconds=30.0,  # only the slow case below is about the limit
        )
        app.state.espn_waivers = EspnWaiverStore(monotonic=clock)
        yield League(client, sleeper, clock)


def _on_roster(body: dict[str, Any], espn_id: int) -> dict[str, Any]:
    found: dict[str, Any] = next(p for p in body["roster"] if p["playerId"] == str(espn_id))
    return found


def _with(espn_id: int, **changes: Any) -> dict[str, Any]:
    players = [p | changes if p["id"] == espn_id else p for p in SNAPSHOT["players"]]
    return SNAPSHOT | {"players": players}


def test_a_starter_ruled_out_after_the_read_leaves_the_lineup(league: League) -> None:
    before = league.post()
    assert str(KICKER) in before["starters"]
    assert not any(p["statusChanged"] for p in before["roster"])

    league.sleeper.says(KICKER, "Out")
    after = league.get()

    assert str(KICKER) not in after["starters"]
    kicker = _on_roster(after, KICKER)
    assert (kicker["injury"], kicker["statusChanged"]) == ("Out", True)
    assert any(a["player"]["playerId"] == str(KICKER) for a in after["alerts"])
    assert any(m["add"]["position"] == "K" for m in after["moves"])
    assert after["injuriesAt"] is not None
    assert after["projectionsAt"] == before["projectionsAt"], "no new ESPN read"
    lineup = league.client.get(f"{LEAGUE}/lineup").json()
    best = [seat["player"] for seat in lineup["best"] if seat["player"] is not None]
    assert str(KICKER) not in [p["playerId"] for p in best]
    trades = league.client.get(f"{LEAGUE}/trade-league").json()
    mine = next(t for t in trades["teams"] if t["mine"])
    assert next(p for p in mine["players"] if p["playerId"] == str(KICKER))["injury"] == "Out"


def test_a_news_refresh_keeps_the_leagues_other_games(
    league: League, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []

    def spy(*args: Any) -> None:
        seen.append(args[3].games)
        keep_espn_week(*args)

    monkeypatch.setattr("ontheclock.api.waivers.keep_espn_week", spy)
    league.post({**SNAPSHOT, "games": [[1, 2], [3, 4]]})
    league.sleeper.says(KICKER, "Out")
    league.get()
    assert seen == [[(1, 2), (3, 4)]] * 2


def test_a_player_out_at_the_read_and_cleared_later_is_back(league: League) -> None:
    out = league.post(_with(QB_OUT_AT_READ, injuryStatus="OUT", projected=0.0))
    assert str(QB_OUT_AT_READ) not in out["starters"]

    league.sleeper.says(QB_OUT_AT_READ, None, after=25 * 3600.0)
    cleared = league.get()

    assert str(QB_OUT_AT_READ) in cleared["starters"]
    quarterback = _on_roster(cleared, QB_OUT_AT_READ)
    assert (quarterback["injury"], quarterback["statusChanged"]) == (None, True)
    assert quarterback["projected"] == pytest.approx(quarterback["perGame"], abs=0.1)


def test_an_espn_read_newer_than_sleepers_news_wins(league: League) -> None:
    league.sleeper.says(KICKER, "Out", after=-3600.0)
    league.post()
    after = league.get()
    assert str(KICKER) in after["starters"]
    assert _on_roster(after, KICKER)["injury"] is None


def test_news_already_there_is_applied_to_a_new_read(league: League) -> None:
    league.sleeper.says(KICKER, "Out")
    assert str(KICKER) not in league.post()["starters"]


def test_the_answer_is_worked_out_again_only_once_per_refresh(league: League) -> None:
    league.post()
    league.sleeper.says(KICKER, "Out")
    assert str(KICKER) in league.get(later=60.0)["starters"]
    assert str(KICKER) not in league.get(later=31 * 60.0)["starters"]


@pytest.mark.parametrize("failure", ["down", "slow"])
def test_sleeper_down_or_slow_leaves_todays_answer(league: League, failure: str) -> None:
    before = league.post()
    league.sleeper.says(KICKER, "Out")
    league.sleeper.down = failure == "down"
    league.sleeper.hang = 30.0 if failure == "slow" else 0.0
    league.client.app.state.espn_news._read_seconds = 0.5  # type: ignore[attr-defined]
    # The week held from the post is forgotten after five minutes.
    started = time.monotonic()
    after = league.get()
    assert time.monotonic() - started < 3.0
    assert (after["starters"], after["moves"]) == (before["starters"], before["moves"])


@pytest.mark.parametrize(
    ("season", "kind", "week"), [(0, "regular", 1), (0, "post", 1), (1, "pre", 1)]
)
def test_last_weeks_moves_are_never_shown(
    league: League, season: int, kind: str, week: int
) -> None:
    league.post()
    league.sleeper.season = str(SEASON + season)
    league.sleeper.kind = kind
    league.sleeper.week = WEEK + week
    league.clock.now += 3600.0
    # Once the NFL playoffs are on (or a new season) the league's own season is over (#813).
    over = kind == "post" or season == 1
    assert league.client.get(f"{LEAGUE}/trade-league").status_code == (409 if over else 200)
    for answer in (
        league.client.get(f"{LEAGUE}/waivers"),
        league.client.get(f"{LEAGUE}/lineup"),
    ):
        assert answer.status_code == 409
        assert ("season ended" if over else "open it on ESPN again") in answer.json()["detail"]
    # Opening the league on ESPN again (a new read, in the new week) brings it back.
    league.sleeper.season, league.sleeper.kind, league.sleeper.week = str(SEASON), "regular", WEEK
    league.post()
    assert league.get()["week"] == WEEK


def test_a_guillotine_league_gets_the_same_statuses(league: League) -> None:
    snapshot = SNAPSHOT | {"leagueType": 6}
    league.post(snapshot)
    league.sleeper.says(KICKER, "Out")
    after = league.get()
    assert league.client.get("/api/v1/espn/leagues").json()[0]["guillotine"]
    assert str(KICKER) not in after["starters"]


def test_who_is_matched(capsys: pytest.CaptureFixture[str]) -> None:
    snapshot = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    rostered = {p for t in snapshot.teams for p in t.players}
    # Team defenses have no injury status, so they are not counted.
    people = [p for p in snapshot.players if p.id in rostered and defense_team(p.id) is None]
    index = _index()
    missed = [p.full_name for p in people if sleeper_id(p, index) is None]
    share = 1 - len(missed) / len(people)
    print(f"matched {share:.1%} of {len(people)} rostered players; not matched: {missed}")
    assert share >= 0.97
    assert "matched" in capsys.readouterr().out


def test_no_sure_match_keeps_espns_status() -> None:
    def espn(name: str, position: int = 3, team: int | None = 1, pid: int = 7) -> Any:
        return EspnSnapshotPlayer(
            id=pid, full_name=name, default_position_id=position, pro_team_id=team
        )

    twins = {
        "1": {"full_name": "Sam Twin", "position": "WR", "team": "ATL"},
        "2": {"full_name": "Sam Twin", "position": "WR", "team": "ATL"},
        "3": {"full_name": "Known Id", "position": "WR", "team": "BUF", "espn_id": 99},
    }
    index = SleeperIndex.from_payload(twins)
    assert sleeper_id(espn("Sam Twin"), index) is None
    assert sleeper_id(espn("Nobody Atall"), index) is None
    assert sleeper_id(espn("Other Name", pid=99), index) == "3"
    assert sleeper_id(espn("Falcons D/ST", position=16, pid=-16001), index) is None


@pytest.mark.parametrize(
    ("espn", "projected", "now", "points", "changed"),
    [
        ("ACTIVE", 10.0, "Out", 0.0, True),
        ("ACTIVE", 10.0, "Doubtful", 10.0, True),
        ("QUESTIONABLE", 9.0, "Doubtful", 9.0, True),
        ("QUESTIONABLE", 9.0, None, 9.0, True),
        ("OUT", 0.0, "Questionable", 0.0, True),
        ("OUT", 0.0, None, 8.0, True),
        ("OUT", 4.0, None, 4.0, True),
        ("OUT", 0.0, "IR", 0.0, True),
        ("OUT", 0.0, "Out", 0.0, False),
        ("ACTIVE", 10.0, None, 10.0, False),
    ],
)
def test_only_the_chance_to_play_changes(
    espn: str, projected: float, now: str | None, points: float, changed: bool
) -> None:
    player = EspnSnapshotPlayer(
        id=1,
        full_name="A B",
        default_position_id=3,
        injury_status=espn,
        projected=projected,
        season_per_game=8.0,
    )
    after = live_player(player, WEEK, SleeperStatus(now, projected=True))
    assert after.this_week == pytest.approx(points)
    assert after.status_changed is changed


def test_a_cleared_player_sleeper_does_not_project_stays_at_zero() -> None:
    player = EspnSnapshotPlayer(
        id=1, full_name="A B", default_position_id=3, injury_status="OUT", season_per_game=8.0
    )
    assert live_player(player, WEEK, SleeperStatus(None, projected=False)).this_week == 0.0


async def _newer(sleeper: Sleeper, status: str, after: timedelta, **player: Any) -> dict[int, Any]:
    """What one player's news ``after`` the read changes."""
    read_at = datetime.now(UTC).replace(microsecond=0)
    pid = _sleeper(KICKER)
    sleeper.news[pid] = (status or None, read_at + after)
    rows = await sleeper.get_week_projections(str(SEASON), WEEK)
    news = News(False, {r.player_id: r for r in rows}, read_at, _index())
    raw = next(p for p in SNAPSHOT["players"] if p["id"] == KICKER) | player
    return newer_statuses([EspnSnapshotPlayer.model_validate(raw)], news, read_at)


@pytest.mark.parametrize(
    ("espn", "sleeper", "after", "applied"),
    [
        ("ACTIVE", "Out", timedelta(0), False),  # news at the very time of the read
        ("ACTIVE", "Out", timedelta(seconds=1), True),
        ("OUT", "", timedelta(hours=1), False),  # healthier: not yet believed
        ("OUT", "", timedelta(hours=24), False),
        ("OUT", "", timedelta(hours=25), True),
        ("OUT", "Questionable", timedelta(hours=1), False),
        ("QUESTIONABLE", "Out", timedelta(hours=1), True),  # worse: at once
    ],
)
async def test_which_news_counts(espn: str, sleeper: str, after: timedelta, applied: bool) -> None:
    found = await _newer(Sleeper(), sleeper, after, injuryStatus=espn)
    assert (KICKER in found) is applied


async def test_a_re_projection_is_not_news() -> None:
    read_at = datetime.now(UTC)
    later = int((read_at + timedelta(days=2)).timestamp() * 1000)
    rows = await Sleeper().get_week_projections(str(SEASON), WEEK)
    row = next(r for r in rows if r.player_id == _sleeper(KICKER))
    assert row.player is not None
    quiet = row.model_copy(
        update={"updated_at": later, "player": row.player.model_copy(update={"news_updated": None})}
    )
    news = News(False, {row.player_id: quiet}, read_at, _index())
    raw = next(p for p in SNAPSHOT["players"] if p["id"] == KICKER) | {"injuryStatus": "OUT"}
    assert newer_statuses([EspnSnapshotPlayer.model_validate(raw)], news, read_at) == {}


async def test_a_long_status_is_cut() -> None:
    found = await _newer(Sleeper(), "x" * 90, timedelta(hours=30))
    assert found[KICKER].injury == "x" * 40


def _espn_news(sleeper: Any, clock: Clock) -> EspnNews:
    service = WaiverService(sleeper, monotonic=clock, in_season_form=False)
    return EspnNews(service, None, monotonic=clock)


@pytest.mark.parametrize(("week", "read"), [(0, False), (1, True), (18, True), (19, False)])
async def test_only_regular_season_weeks_are_read(week: int, read: bool) -> None:
    sleeper = Sleeper()
    sleeper.week = week
    assert (await _espn_news(sleeper, Clock()).read(SEASON, week, 0.0) is not None) is read


async def test_only_the_season_and_weeks_being_played_are_read() -> None:
    sleeper = Sleeper()
    sleeper.week = 3
    service = _espn_news(sleeper, Clock())
    for season, week in [(SEASON + 1, 1), (2100, 18), (SEASON, 6), (SEASON, 18)]:
        assert await service.read(season, week, 0.0) is None
    assert sleeper.reads == 0
    for week in (3, 5):  # ESPN's week can be ahead of Sleeper's for a while
        assert await service.read(SEASON, week, 0.0) is not None
    assert sleeper.reads == 2


async def test_a_failed_read_is_left_alone_for_a_minute() -> None:
    sleeper, clock = Sleeper(), Clock()
    service = _espn_news(sleeper, clock)
    sleeper.down = True
    assert await service.read(SEASON, WEEK, 0.0) is None
    sleeper.down = False
    clock.now += RETRY_SECONDS - 1
    assert await service.read(SEASON, WEEK, 0.0) is None
    clock.now += 1
    assert await service.read(SEASON, WEEK, 0.0) is not None


async def test_the_week_is_kept_five_minutes() -> None:
    sleeper, clock = Sleeper(), Clock()
    service = _espn_news(sleeper, clock)
    assert STATE_SECONDS == 300.0
    first = await service.read(SEASON, WEEK, 0.0)
    assert first is not None
    assert not first.moved_on
    sleeper.week += 1
    clock.now += STATE_SECONDS - 1
    held = await service.read(SEASON, WEEK, 0.0)
    assert held is not None
    assert not held.moved_on
    clock.now += 1
    fresh = await service.read(SEASON, WEEK, 0.0)
    assert fresh is not None
    assert fresh.moved_on


async def test_a_state_without_a_week_has_not_moved_on() -> None:
    class NoWeek(Sleeper):
        async def get_raw_nfl_state(self) -> dict[str, Any]:
            return {"season": str(SEASON), "season_type": "regular"}

    found = await _espn_news(NoWeek(), Clock()).read(SEASON, WEEK, 0.0)
    assert found is not None
    assert not found.moved_on


def test_two_asks_at_once_work_it_out_once(league: League, monkeypatch: pytest.MonkeyPatch) -> None:
    league.post()
    league.sleeper.says(KICKER, "Out")
    league.clock.now += 3600.0
    calls = []

    def slow(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        time.sleep(0.3)
        return league_advice(*args, **kwargs)

    monkeypatch.setattr(api_waivers, "league_advice", slow)
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: league.client.get(f"{LEAGUE}/waivers"), range(2)))
    assert [a.status_code for a in answers] == [200, 200]
    assert len(calls) == 1
    assert all(str(KICKER) not in a.json()["starters"] for a in answers)


def test_uploads_past_the_cap_are_dropped_oldest_first() -> None:
    clock = Clock()
    store = EspnWaiverStore(monotonic=clock, max_upload_bytes=2 * len(zlib.compress(b"x" * 20, 1)))
    advice = object()
    for league_id in ("1", "2", "3"):
        clock.now += 1
        store.put("a", league_id, SEASON, advice, datetime.now(UTC), upload=b"x" * 20)  # type: ignore[arg-type]
    kept = {k.league_id: bool(k.upload) for k in store.leagues("a")}
    assert kept == {"3": True, "2": True, "1": False}
    assert store.get("a", "1") is not None, "the league keeps its advice"


def test_a_kickoff_keeps_the_newer_injury_news(league: League) -> None:
    """The rework at kickoff uses the news already applied, not ESPN's old statuses."""

    class Lines:
        kicked_off = False

        def now(self) -> datetime:
            return datetime.now(UTC)

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            at = datetime.now(UTC) + timedelta(hours=-1 if self.kicked_off else 24)
            teams = filter(None, map(nfl_team, PRO_TEAMS))
            games = {team: Game(None, None, True, at) for team in teams}
            return WeekLines(games, datetime.now(UTC))

    lines = Lines()
    league.client.app.state.game_lines = lines  # type: ignore[attr-defined]
    league.post()
    league.sleeper.says(KICKER, "Out")
    early = league.get()
    lines.kicked_off = True
    late = league.get(later=0.0)  # no news refresh is due: only the kickoff

    for body in (early, late):
        assert _on_roster(body, KICKER)["injury"] == "Out"
        assert body["injuriesAt"] is not None
    assert late["moves"] != early["moves"], "the kickoff was applied"


def test_a_news_refresh_keeps_the_byes(league: League, monkeypatch: pytest.MonkeyPatch) -> None:
    byes = {"KC": 17}

    class Lines:
        def now(self) -> datetime:
            return datetime.now(UTC)

        async def byes(self, season: int) -> dict[str, int]:
            return byes

        async def week(self, season: int, week: int) -> WeekLines | None:
            return None

    given: list[tuple[str, object]] = []

    def spy(name: str) -> None:
        real = getattr(api_waivers, name)

        def call(*args: Any, **kwargs: Any) -> Any:
            given.append((name, args[-1]))
            return real(*args, **kwargs)

        monkeypatch.setattr(api_waivers, name, call)

    spy("league_advice")
    spy("espn_trade_league")
    league.client.app.state.game_lines = Lines()  # type: ignore[attr-defined]
    league.post()
    given.clear()
    league.sleeper.says(KICKER, "Out")
    league.clock.now += 3600.0
    assert _on_roster(league.get(), KICKER)["injury"] == "Out"
    assert given == [("league_advice", byes), ("espn_trade_league", byes)]


@pytest.mark.parametrize(("minutes", "doubted"), [(24 * 60, True), (30, False)])
def test_a_news_refresh_knows_the_kickoffs(league: League, minutes: int, doubted: bool) -> None:
    class Lines:
        def now(self) -> datetime:
            return datetime.now(UTC)

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            at = datetime.now(UTC) + timedelta(minutes=minutes)
            teams = filter(None, map(nfl_team, PRO_TEAMS))
            return WeekLines({t: Game(None, None, True, at) for t in teams}, datetime.now(UTC))

    league.client.app.state.game_lines = Lines()  # type: ignore[attr-defined]
    league.post()
    league.sleeper.says(KICKER, "Questionable")
    kicker = _on_roster(league.get(), KICKER)
    assert kicker["injury"] == "Questionable"
    assert (kicker["counted"] is not None) is doubted
    # The Lineup and trade copies are reworked with the same kickoffs.
    seats = league.client.get(f"{LEAGUE}/lineup").json()["best"]
    shown = [s["player"] for s in seats if s["player"] is not None]
    lineup = [p for p in shown if p["playerId"] == str(KICKER)]
    assert all((p["counted"] is not None) is doubted for p in lineup)
    store = get_trade_store_of(league.client.app)  # type: ignore[arg-type]
    [trade] = [store.get(key, "11111111") for key in store._by_caller]
    assert trade is not None
    assert (trade.players[str(KICKER)].share < 1.0) is doubted
