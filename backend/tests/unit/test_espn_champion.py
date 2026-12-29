"""League history says who won an ESPN league's title, and still does after the next
season's upload has replaced the history it was read from (issue #2338)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.account_data import caller_key
from ontheclock.api.playoff_odds import espn_champion
from ontheclock.playoffodds.champions import CHAMPIONS_FILE, ChampionStore, Titled
from ontheclock.playoffodds.espn import EspnGame
from ontheclock.sealing import DataKey
from tests.unit.test_history_kept_after_season import _history
from tests.unit.test_league_copies import DATA_KEY, ROUTES, _snapshot, accounts, server
from tests.unit.test_playoff_odds_espn_bracket import L, W, _b
from tests.unit.test_playoff_odds_espn_bracket import _snapshot as _made

__all__ = ["accounts"]  # the fixture, used by name

SEMIS = [EspnGame(4, 4, 1, 130.0, 80.0), EspnGame(4, 3, 2, 120.0, 100.0)]
FINAL = [EspnGame(5, 4, 3, 130.0, 110.0)]


def _league(listed: list[Any] | None, *, final: bool = True, **extra: Any) -> SimpleNamespace:
    """Four teams, all in the playoffs: 4 plays 1 and 3 plays 2, then the final."""
    played = [*SEMIS, *(FINAL if final else [])]
    made = _made(4, 4, played, listed, season=2026, **extra)
    made.teams = [SimpleNamespace(id=t, name=f"Squad {t}") for t in range(1, 5)]
    return made


def _decided(last: str) -> list[Any]:
    return [_b(4, 4, 1, W), _b(4, 3, 2, W), _b(5, 4, 3, last)]


def test_the_champion_is_espns_winner_of_the_final_even_when_outscored() -> None:
    assert espn_champion(_league(_decided(W))) == Titled(2026, 4, "Squad 4")
    assert espn_champion(_league(_decided(L))) == Titled(2026, 3, "Squad 3")


@pytest.mark.parametrize(
    "league",
    [
        _league(_decided("UNDECIDED")),  # played, but ESPN has not said
        _league([_b(4, 4, 1, W), _b(4, 3, 2, W)], final=False),  # no final listed yet
        _league(_decided("UNDECIDED"), playoff_round_weeks=[1, 2]),  # week 1 of 2
        _league([]),  # no playoffs
        _league(None),  # an older extension
        _league([_b(4, 4, 99, W)]),  # makes no sense
    ],
    ids=["undecided", "no final", "two weeks", "no playoffs", "old extension", "nonsense"],
)
def test_without_a_decided_final_there_is_no_champion(league: SimpleNamespace) -> None:
    assert espn_champion(league) is None


def test_a_two_week_final_is_decided_after_its_second_week() -> None:
    league = _league(_decided(W), playoff_round_weeks=[1, 2])
    assert espn_champion(league) == Titled(2026, 4, "Squad 4")


def test_the_newest_word_on_a_season_wins_and_the_file_shows_neither_name_nor_league(
    tmp_path: Path,
) -> None:
    store = ChampionStore(tmp_path / CHAMPIONS_FILE, key=DataKey(DATA_KEY))
    store.put("1", "987654", Titled(2026, 4, "Secret Squad"))
    store.put("1", "987654", Titled(2025, 2, "Old Squad"))
    store.put("1", "987654", Titled(2026, 3, "Corrected Squad"))
    store.put("2", "987654", Titled(2026, 1, "Someone else's"))
    assert store.of_league("1", "987654") == [
        Titled(2026, 3, "Corrected Squad"),
        Titled(2025, 2, "Old Squad"),
    ]
    assert store.count("1") == 2
    raw = sqlite3.connect(tmp_path / CHAMPIONS_FILE)
    rows = str(raw.execute("SELECT * FROM champions").fetchall())
    raw.close()
    assert "Squad" not in rows
    assert "987654" not in rows
    assert store.delete_account("1") == 2
    assert store.of_league("1", "987654") == []
    assert store.count("2") == 1
    store.close()


def _finished(season: int = 2026, name: str = "Team 1") -> dict[str, Any]:
    """The real league with a two-team final ESPN has decided for team 1."""
    final = {"week": 15, "home": 1, "away": 2, "winner": "HOME"}
    raw = _history(15, season=season, playoffTeams=2, bracket=[final])
    raw["teams"] = [{**t, "name": name} if t["id"] == 1 else t for t in raw["teams"]]
    return raw


def _games(season: int) -> dict[str, Any]:
    raw: dict[str, Any] = _snapshot("rivalries")
    last = raw["seasons"][-1]
    if season > max(s["season"] for s in raw["seasons"]):
        raw["seasons"] = [*raw["seasons"], {**last, "season": season}]
    return raw


def _send(api: Any, who: dict[str, str], history: dict[str, Any]) -> None:
    for route, body in (("transactions", history), ("rivalries", _games(history["season"]))):
        said = api.post(ROUTES + route, json=body, headers=who)
        assert said.status_code == 200, (route, said.text)


def _champions(api: Any, who: dict[str, str]) -> list[Any]:
    said = api.get(ROUTES + "history", headers=who)
    assert said.status_code == 200, said.text
    found: list[Any] = said.json()["champions"]
    return found


WON = [{"season": 2026, "team": 1, "former": False, "name": "Team 1"}]


def test_history_names_the_champion_after_a_new_season_and_a_restart(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as api:
        _send(api, jake, _finished())
        assert _champions(api, jake) == WON
        next_season = _history(14, season=2027)
        next_season["teams"] = _finished(name="Renamed")["teams"]
        _send(api, jake, next_season)
        assert _champions(api, jake) == WON  # the name it had that season
        _send(api, sam, _history(14, season=2027))
        assert _champions(api, sam) == []  # another account's is its own
    with server(tmp_path) as api:
        assert _champions(api, jake) == WON


def test_downloading_and_deleting_the_account_cover_the_champions(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, _finished())
        said = api.get("/api/v1/account/data", headers=jake)
        assert said.status_code == 200, said.text
        assert '"Team 1"' in said.text
        assert "Who won your ESPN leagues' titles" in said.text
        state: Any = api.app.state  # type: ignore[attr-defined]
        assert state.champions.count(caller_key(1)) == 1
        assert state.account_data.forget(1).counts["espn-champions"] == 1
        assert state.champions.count(caller_key(1)) == 0
