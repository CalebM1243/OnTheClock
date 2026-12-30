"""The facts about a player since last season (issue #3121), on made-up players."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api import injury_history
from ontheclock.api import since_last_season as api_module
from ontheclock.api.since_last_season import Drafted, Known, Week, Weeks, facts
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.main import create_app
from ontheclock.nflverse.cache import Cache, Entry, sha256_of
from ontheclock.time_out import history
from ontheclock.waivers.past_seasons import PastSeason, compact, unpacked

TODAY = date(2027, 8, 1)
HALF = ScoringSettings(points_per_reception=0.5)
PPR = ScoringSettings(points_per_reception=1.0)


def _player(
    pid: str,
    team: str | None = "CHI",
    position: Position = Position.WR,
    born: date | None = date(2000, 1, 1),
    **ids: Any,
) -> SleeperPlayer:
    return SleeperPlayer(
        player_id=pid,
        name=f"Made Up {pid}",
        position=position,
        team=team,
        espn_id=ids.get("espn_id"),
        birth_date=born,
    )


def _season(*rows: tuple[str, str, str, float]) -> PastSeason:
    """``(id, position, club, catches)``, each in fifteen games."""
    payload = [
        {
            "player_id": pid,
            "team": club,
            "category": "stat",
            "stats": {"gp": 15.0, "rec": catches, "pts_std": 0.0},
            "player": {"position": pos, "team": club, "metadata": {"rookie_year": "2020"}},
        }
        for pid, pos, club, catches in rows
    ]
    return unpacked(json.loads(json.dumps(compact(2026, payload))))


def _weeks(
    player: str, before: float, now: float, club: str = "CHI", games: int = 15
) -> dict[int, Week]:
    early = games - 8
    return {
        week: Week(club, before if week <= early else now, 0.0, 0.0) for week in range(1, games + 1)
    }


def _known(**changes: Any) -> Known:
    base = Known(
        last=2026,
        coming=2027,
        players={"me": _player("me")},
        season=_season(("me", "WR", "CHI", 100), ("other", "WR", "KC", 150)),
        weeks=None,
        had={},
        totals={},
        drafted=(),
        injuries=None,
        picks=(),
        rookie_year=2020,
        today=TODAY,
    )
    return replace(base, **changes)


def _kinds(known: Known, key: str = "me") -> list[str]:
    return [line.kind for line in facts(known, key, HALF)]


def test_an_ordinary_player_has_last_season_alone() -> None:
    (line,) = facts(_known(), "me", HALF)
    assert (line.kind, line.rank, line.position, line.games) == ("last_season", 2, "WR", 15)
    assert line.per_game == round(50 / 15, 1)


def test_the_scoring_asked_for_is_used() -> None:
    assert facts(_known(), "me", PPR)[0].per_game == round(100 / 15, 1)


@pytest.mark.parametrize(
    ("before", "now", "said"),
    [(8.0, 10.0, True), (8.0, 9.9, False), (7.0, 5.0, True), (20.0, 23.0, False)],
)
def test_work_at_the_end_of_the_season(before: float, now: float, said: bool) -> None:
    known = _known(weeks=Weeks({"me": _weeks("me", before, now)}))
    found = [line for line in facts(known, "me", HALF) if line.kind == "ending"]
    assert bool(found) is said
    if found:
        line = found[0]
        assert (line.what, line.before, line.now, line.games) == ("targets", before, now, 8)


def test_too_few_games_say_nothing_about_the_ending() -> None:
    known = _known(weeks=Weeks({"me": _weeks("me", 2, 12, games=11)}))
    assert "ending" not in _kinds(known)


def test_a_new_club_and_a_free_agent() -> None:
    moved = _known(players={"me": _player("me", "GB")})
    line = facts(moved, "me", HALF)[1]
    assert (line.kind, line.team, line.before_team) == ("new_club", "GB", "CHI")
    free = _known(players={"me": _player("me", None)})
    line = facts(free, "me", HALF)[1]
    assert (line.kind, line.before_team) == ("no_club", "CHI")


def test_a_player_traded_twice_counts_from_where_he_finished() -> None:
    had = {"me": {"KC": [40.0, 0.0], "CHI": [20.0, 0.0]}}
    known = _known(had=had, totals={"KC": [200.0, 0.0], "CHI": [200.0, 0.0]})
    assert "new_club" not in _kinds(known)


@pytest.mark.parametrize(("gone", "said"), [(40.0, True), (39.0, False)])
def test_work_that_left_the_club(gone: float, said: bool) -> None:
    players = {"me": _player("me"), "left": _player("left", "KC")}
    known = _known(
        players=players,
        had={"left": {"CHI": [gone, 0.0]}},
        totals={"CHI": [200.0, 100.0]},
    )
    found = [line for line in facts(known, "me", HALF) if line.kind == "work_left"]
    assert bool(found) is said
    if found:
        assert (found[0].what, found[0].share, found[0].team) == ("targets", 0.2, "CHI")


def test_a_new_quarterback_only_when_last_seasons_passer_is_gone() -> None:
    thrower = {1: Week("CHI", 0, 0, 30)}
    gone = _player("qb", "KC", Position.QB)
    known = _known(players={"me": _player("me"), "qb": gone}, weeks=Weeks({"qb": thrower}))
    line = next(line for line in facts(known, "me", HALF) if line.kind == "new_quarterback")
    assert line.name == "Made Up qb"
    stayed = _known(
        players={"me": _player("me"), "qb": _player("qb", "CHI", Position.QB)},
        weeks=Weeks({"qb": thrower}),
    )
    assert "new_quarterback" not in _kinds(stayed)


@pytest.mark.parametrize(
    ("then", "now", "days", "said"),
    [
        (55.0, 41.0, 30, True),
        (52.0, 41.0, 30, False),
        (41.0, 55.0, 30, True),
        (55.0, 41.0, 13, False),
    ],
)
def test_where_he_goes(then: float, now: float, days: int, said: bool) -> None:
    picks = (((TODAY - timedelta(days=days)).isoformat(), then), (TODAY.isoformat(), now))
    found = [line for line in facts(_known(picks=picks), "me", HALF) if line.days]
    assert bool(found) is said
    if found:
        assert (found[0].before, found[0].now, found[0].days) == (then, now, days)


def test_average_picks_that_have_gone_stale_are_left_out() -> None:
    picks = (
        ((TODAY - timedelta(days=60)).isoformat(), 80.0),
        ((TODAY - timedelta(days=20)).isoformat(), 40.0),
    )
    assert "average_pick" not in _kinds(_known(picks=picks))


@pytest.mark.parametrize(("missed", "said"), [(3, True), (2, False)])
def test_games_missed(missed: int, said: bool) -> None:
    weeks = "H" * missed + "P" * (17 - missed)
    held = history.History(
        2022,
        2026,
        {"me": {2026: history.Season(weeks, (("hamstring", 1, missed),))}},
        {},
    )
    found = [line for line in facts(_known(injuries=held), "me", HALF) if line.kind == "missed"]
    assert bool(found) is said
    if found:
        assert (found[0].games, found[0].injury) == (missed, history.label("hamstring"))


@pytest.mark.parametrize(
    ("position", "born", "age"),
    [
        (Position.RB, date(1999, 9, 1), 28),
        (Position.RB, date(1999, 9, 2), None),
        (Position.WR, date(1996, 1, 1), 31),
        (Position.WR, date(1997, 1, 1), None),
        (Position.QB, date(1985, 1, 1), None),
    ],
)
def test_age_before_week_one(position: Position, born: date, age: int | None) -> None:
    known = _known(players={"me": _player("me", position=position, born=born)}, season=None)
    found = [line.age for line in facts(known, "me", HALF) if line.kind == "age"]
    assert found == ([] if age is None else [age])


def test_a_rookie_has_his_draft_and_the_open_work() -> None:
    pick = Drafted("me", "Made Up me", "WR", "CHI", "State", 1, 9)
    known = _known(
        players={"me": _player("me"), "left": _player("left", "KC")},
        season=None,
        drafted=(pick,),
        had={"left": {"CHI": [80.0, 0.0]}},
        totals={"CHI": [200.0, 0.0]},
    )
    drafted, open_work = facts(known, "me", HALF)
    assert (drafted.kind, drafted.college, drafted.round, drafted.pick) == ("rookie", "State", 1, 9)
    assert (open_work.kind, open_work.share) == ("work_left", 0.4)


def test_a_rookie_added_at_his_position_is_said_to_the_round() -> None:
    early = Drafted("new", "New Man", "WR", "CHI", "State", 2, 40)
    late = Drafted("new", "New Man", "WR", "CHI", "State", 3, 70)
    assert "added" in _kinds(_known(drafted=(early,)))
    assert "added" not in _kinds(_known(drafted=(late,)))


def test_at_most_five_lines_the_most_unusual_first() -> None:
    players = {
        "me": _player("me", "GB", born=date(1990, 1, 1)),
        "qb": _player("qb", "KC", Position.QB),
        "left": _player("left", "KC"),
    }
    held = history.History(2022, 2026, {"me": {2026: history.Season("H" * 9, ())}}, {})
    known = _known(
        players=players,
        weeks=Weeks({"me": _weeks("me", 4, 11), "qb": {1: Week("GB", 0, 0, 30)}}),
        had={"left": {"GB": [90.0, 0.0]}},
        totals={"GB": [200.0, 0.0]},
        injuries=held,
        drafted=(Drafted("new", "New Man", "WR", "GB", "State", 1, 5),),
        picks=(((TODAY - timedelta(days=30)).isoformat(), 60.0), (TODAY.isoformat(), 30.0)),
    )
    assert _kinds(known) == ["last_season", "new_club", "new_quarterback", "ending", "average_pick"]


def test_a_player_nobody_lists_has_nothing() -> None:
    assert facts(_known(), "gone", HALF) == []


# ------------------------------------------------------------------------ the route


def _stats(folder: Path) -> None:
    """A made-up nflverse cache: one player, twelve games."""
    ids = "gsis_id,sleeper_id\n00-1,me\n"
    head = "player_id,season,week,season_type,position,team,targets,carries,attempts\n"
    rows = "".join(f"00-1,2026,{w},REG,WR,CHI,{2 if w <= 4 else 9},0,0\n" for w in range(1, 13))
    cache = Cache(folder)
    entries = {}
    for key, table, season, text in (
        ("player_ids", "player_ids", None, ids),
        ("player_stats/2026", "player_stats", 2026, head + rows),
    ):
        (folder / table).mkdir(parents=True, exist_ok=True)
        path = folder / table / f"{table}.csv"
        path.write_text(text)
        size = path.stat().st_size
        entries[key] = Entry(
            table, season, path.name, "made-up", "2027-01-01", sha256_of(path), size, 12
        )
    cache._write_manifest(entries)


def test_the_route_reads_what_is_held_and_is_off_while_a_season_is_played(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stats(tmp_path)
    monkeypatch.setattr(api_module, "_today", lambda: TODAY)
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, own_week_dir=tmp_path)
    )
    app.state.past_seasons._held = {2026: _season(("me", "WR", "CHI", 100))}
    monkeypatch.setattr(api_module, "listed_players", lambda _: {"me": _player("me", espn_id=7)})
    with TestClient(app) as api:
        half = api.get("/api/v1/players/me/since-last-season").json()
        espn = api.get("/api/v1/players/7/since-last-season?platform=espn&scoring=ppr").json()
        unknown = api.get("/api/v1/players/8/since-last-season?platform=espn").json()
        odd = api.get("/api/v1/players/me/since-last-season?scoring=x")
        monkeypatch.setattr(api_module, "_today", lambda: date(2027, 9, 9))
        playing = api.get("/api/v1/players/me/since-last-season").json()
    assert half["season"] == 2026
    assert [line["kind"] for line in half["lines"]] == ["last_season", "ending"]
    assert espn["lines"][0]["perGame"] == round(100 / 15, 1)
    assert unknown["lines"] == []
    assert odd.status_code == 422
    assert (playing["season"], playing["lines"]) == (None, [])


def test_a_source_that_is_missing_or_broken_only_drops_its_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> Any:
        raise OSError("no file")

    monkeypatch.setattr(api_module, "_today", lambda: TODAY)
    monkeypatch.setattr(api_module, "_drafted", broken)
    monkeypatch.setattr(api_module, "_picks", broken)
    monkeypatch.setattr(injury_history, "held_history", broken)
    monkeypatch.setattr(api_module, "listed_players", lambda _: {"me": _player("me")})
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, own_week_dir=tmp_path)
    )
    app.state.past_seasons._held = {2026: _season(("me", "WR", "CHI", 100))}
    with TestClient(app) as api:
        body = api.get("/api/v1/players/me/since-last-season").json()
    assert [line["kind"] for line in body["lines"]] == ["last_season"]
