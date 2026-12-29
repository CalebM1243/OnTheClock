"""A person's own notes on their leaguemates (#3047): private, sealed, and following people
from season to season."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import damaged
from ontheclock.account_data import caller_key
from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.board.mates import MAX_MATES, League, Mate, Mates, settle, write
from ontheclock.board.notes import (
    MAX_EMPTIED_MATE_LEAGUES,
    MAX_MATE_LEAGUES_PER_ACCOUNT,
    MateLimitError,
    NoteStore,
)
from ontheclock.sealing import DataKey
from tests.unit.test_league_imports import imports_api, new_account

ESPN = "/api/v1/mate-notes/espn:77"


class Sleeper:
    """Leagues by id: who has each team, and the league it was renewed from."""

    def __init__(self, **leagues: tuple[dict[int, str | None], str | None]) -> None:
        self.leagues = {name[1:]: league for name, league in leagues.items()}
        self.down = False
        self.asked = 0

    def _get(self, league_id: str) -> tuple[dict[int, str | None], str | None]:
        self.asked += 1
        if self.down:
            raise PlatformUnavailableError("down")
        if league_id not in self.leagues:
            raise NotFoundError(league_id)
        return self.leagues[league_id]

    async def get_league(self, league_id: str) -> Any:
        return SimpleNamespace(previous_league_id=self._get(league_id)[1])

    async def get_league_rosters(self, league_id: str) -> Any:
        teams = self._get(league_id)[0]
        return [SimpleNamespace(roster_id=t, owner_id=p) for t, p in teams.items()]

    async def get_league_users(self, league_id: str) -> Any:
        people = [p for p in self._get(league_id)[0].values() if p]
        return [
            SimpleNamespace(user_id=p, metadata=SimpleNamespace(team_name=f"Team {p}"))
            for p in people
        ]

    async def aclose(self) -> None:
        return None


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with imports_api(tmp_path) as client:
        yield client


@pytest.fixture
def auth(api: TestClient) -> dict[str, str]:
    return new_account(api)


def use(api: TestClient, sleeper: Sleeper) -> Sleeper:
    api.app.state.sleeper_client = sleeper  # type: ignore[attr-defined]
    return sleeper


def body(note: str = "", *marks: dict[str, Any], name: str = "Aces") -> dict[str, Any]:
    return {"name": name, "note": note, "marks": list(marks)}


def notes(answer: Any) -> dict[str, str]:
    assert answer.status_code == 200, answer.text
    return {n["managerId"]: n["note"] for n in answer.json()["notes"]}


def test_a_note_is_saved_read_and_removed(api: TestClient, auth: dict[str, str]) -> None:
    assert api.get(ESPN, headers=auth).json() == {"notes": [], "questions": []}
    marks = [{"kind": "qb_early"}, {"kind": "reaches", "club": "DAL"}]
    saved = api.put(f"{ESPN}/teams/3", json=body(" wants Smith ", *marks), headers=auth)
    assert notes(saved) == {"3": "wants Smith"}
    assert [m["kind"] for m in saved.json()["notes"][0]["marks"]] == ["qb_early", "reaches"]
    assert api.get(ESPN, headers=auth).json() == saved.json()
    assert notes(api.put(f"{ESPN}/teams/3", json=body(), headers=auth)) == {}


def test_two_people_in_one_league_see_only_their_own(api: TestClient) -> None:
    one, two = new_account(api, "one"), new_account(api, "two")
    api.put(f"{ESPN}/teams/3", json=body("my secret"), headers=one)
    api.put(f"{ESPN}/teams/3", json=body("another"), headers=two)
    assert notes(api.get(ESPN, headers=one)) == {"3": "my secret"}
    assert notes(api.get(ESPN, headers=two)) == {"3": "another"}
    assert "my secret" in api.get("/api/v1/account/data", headers=one).text
    assert "my secret" not in api.get("/api/v1/account/data", headers=two).text
    gone = api.request("DELETE", "/api/v1/account", json={"confirm": "one"}, headers=one)
    assert gone.status_code < 300, gone.text
    assert api.app.state.notes.mate_leagues("account:1") == []  # type: ignore[attr-defined]
    assert notes(api.get(ESPN, headers=two)) == {"3": "another"}


@pytest.mark.parametrize(
    "sent",
    [
        body("x" * 281),
        body("", {"kind": "lazy"}),
        body("", {"kind": "rookies"}, {"kind": "rookies"}),
        body("", {"kind": "reaches"}),
        body("", {"kind": "rookies", "club": "DAL"}),
        body("", {"kind": "reaches", "playerId": "sleeper:1"}),
        body("", {"kind": "reaches", "club": "DAL", "playerId": "sleeper:1", "player": "A"}),
        body("", *({"kind": k} for k in ("qb_early", "qb_waits", "rookies", "site_list"))),
    ],
)
def test_what_is_refused(api: TestClient, auth: dict[str, str], sent: dict[str, Any]) -> None:
    assert api.put(f"{ESPN}/teams/3", json=sent, headers=auth).status_code == 422
    assert notes(api.get(ESPN, headers=auth)) == {}


def test_no_more_notes_than_a_league_has_teams(api: TestClient, auth: dict[str, str]) -> None:
    for n in range(MAX_MATES):
        assert api.put(f"{ESPN}/teams/{n}", json=body("a"), headers=auth).status_code == 200
    assert api.put(f"{ESPN}/teams/99", json=body("a"), headers=auth).status_code == 409
    assert api.put(f"{ESPN}/teams/0", json=body("b"), headers=auth).status_code == 200


def test_on_sleeper_a_note_follows_the_person(api: TestClient, auth: dict[str, str]) -> None:
    sleeper = use(api, Sleeper(L10=({1: "ann", 2: "bob"}, None)))
    path = "/api/v1/mate-notes/sleeper:10"
    api.put(f"{path}/teams/1", json=body("about Ann"), headers=auth)
    api.put(f"{path}/teams/2", json=body("about Bob"), headers=auth)
    sleeper.leagues["10"] = ({1: "cat", 2: "ann"}, None)
    got = api.get(path, headers=auth)
    assert notes(got) == {"2": "about Ann"}
    assert got.json()["notes"][0]["name"] == "Team ann"
    assert [(q["note"], q["managerId"]) for q in got.json()["questions"]] == [("about Bob", None)]
    # Back again: no question any more.
    sleeper.leagues["10"] = ({1: "bob", 2: "ann"}, None)
    got = api.get(path, headers=auth)
    assert notes(got) == {"1": "about Bob", "2": "about Ann"}
    assert got.json()["questions"] == []


def test_notes_go_on_to_the_leagues_next_season(api: TestClient, auth: dict[str, str]) -> None:
    sleeper = use(
        api,
        Sleeper(
            L10=({1: "ann", 2: "bob", 3: "cat"}, None),
            L11=({1: "bob", 2: "ann", 3: "dee"}, "10"),
            L12=({1: "ann"}, "0"),
        ),
    )
    old, new = "/api/v1/mate-notes/sleeper:10", "/api/v1/mate-notes/sleeper:11"
    for team, who in ((1, "Ann"), (2, "Bob"), (3, "Cat")):
        api.put(f"{old}/teams/{team}", json=body(who, name=f"{who}'s"), headers=auth)
    sleeper.down = True
    assert api.get(new, headers=auth).status_code == 503
    assert api.put(f"{new}/teams/1", json=body("x"), headers=auth).status_code == 503
    sleeper.down = False
    got = api.get(new, headers=auth)
    assert notes(got) == {"1": "Bob", "2": "Ann"}
    asked = got.json()["questions"][0]
    assert (asked["name"], asked["note"]) == ("Cat's", "Cat")
    question = f"{new}/questions/{asked['id']}"
    taken = api.put(question, json={"managerId": "1", "name": "B"}, headers=auth)
    assert taken.status_code == 409
    left = api.put(question, json={"managerId": None}, headers=auth)
    assert left.json()["questions"] == []
    assert api.put(question, json={"managerId": None}, headers=auth).status_code == 404
    # Removed here, they don't come back from last season, which keeps its own.
    for team in (1, 2):
        api.put(f"{new}/teams/{team}", json=body(), headers=auth)
    assert notes(api.get(new, headers=auth)) == {}
    assert len(notes(api.get(old, headers=auth))) == 3
    assert notes(api.get("/api/v1/mate-notes/sleeper:12", headers=auth)) == {}


def test_sleeper_is_not_asked_for_nothing(api: TestClient, auth: dict[str, str]) -> None:
    sleeper = use(api, Sleeper())
    assert notes(api.get("/api/v1/mate-notes/sleeper:10", headers=auth)) == {}
    assert sleeper.asked == 0


def test_with_sleeper_down_notes_show_by_team(api: TestClient, auth: dict[str, str]) -> None:
    sleeper = use(api, Sleeper(L10=({1: "ann"}, None)))
    path = "/api/v1/mate-notes/sleeper:10"
    api.put(f"{path}/teams/1", json=body("Ann"), headers=auth)
    sleeper.down = True
    assert notes(api.get(path, headers=auth)) == {"1": "Ann"}


def mate(note: str, season: int = 2026, name: str = "Aces", person: str | None = None) -> Mate:
    return Mate(name=name, note=note, season=season, person=person)


def test_an_espn_team_with_a_new_name_is_asked_about_once_a_season() -> None:
    kept = Mates(mates={"1": mate("a"), "2": mate("b", name="Bolts"), "3": mate("c")})
    same_season = League(season=2026, names={"1": "Renamed", "2": "Bolts"})
    assert settle(kept, same_season).mates["1"].name == "Renamed"
    assert settle(kept, same_season).asked == []
    after = settle(kept, League(season=2027, names={"1": "Renamed", "2": "Bolts"}))
    assert list(after.mates) == ["2"]
    assert [(a.note, a.team) for a in after.asked] == [("a", "1"), ("c", None)]
    # Until the answer the note stays on the team it was on.
    assert {t: m.note for t, m in after.shown().items()} == {"1": "a", "2": "b"}


def test_the_espn_question_is_answered(api: TestClient, auth: dict[str, str]) -> None:
    api.put(f"{ESPN}/teams/1", json=body("a"), headers=auth)
    store = api.app.state.notes  # type: ignore[attr-defined]
    league = League(season=2100, names={"1": "Renamed", "2": "Bolts"})
    from ontheclock.board import mates

    store.change_mates(
        store._db.execute("SELECT account FROM mates").fetchone()[0],
        "espn:77",
        lambda text: mates.write(settle(mates.read(text), league)),
    )
    asked = api.get(ESPN, headers=auth).json()["questions"][0]
    assert asked["managerId"] == "1"
    done = api.put(
        f"{ESPN}/questions/{asked['id']}", json={"managerId": "2", "name": "Bolts"}, headers=auth
    )
    assert notes(done) == {"2": "a"}
    assert done.json()["questions"] == []


def kept(*names: str) -> str:
    return write(Mates(mates={str(n): mate(name) for n, name in enumerate(names, 1)}))


def test_the_store_seals_and_forgets(tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "notes.sqlite3", key=DataKey("k" * 43))
    for n in range(MAX_MATE_LEAGUES_PER_ACCOUNT):
        store.change_mates("a", f"espn:{n}", lambda _: kept("always reaches"))
    with pytest.raises(MateLimitError):
        store.change_mates("a", "espn:99", lambda _: kept("x"))
    assert store.mates("a", "espn:0") == kept("always reaches")
    assert store.mates("b", "espn:0") is None
    assert b"always" not in (tmp_path / "notes.sqlite3").read_bytes()
    assert store.count("a") == MAX_MATE_LEAGUES_PER_ACCOUNT
    assert store.delete_account("a") == MAX_MATE_LEAGUES_PER_ACCOUNT
    assert store.mate_leagues("a") == []
    store.close()


def test_emptied_leagues_take_no_place_and_are_bounded() -> None:
    store = NoteStore(None)
    store.change_mates("b", "sleeper:1", lambda _: kept())
    for n in range(MAX_EMPTIED_MATE_LEAGUES + 3):
        store.change_mates("a", f"sleeper:{n}", lambda _: kept())
    assert store.count("a") == 0
    left = store.mate_leagues("a")
    assert len(left) == MAX_EMPTIED_MATE_LEAGUES
    assert "sleeper:0" not in left
    assert store.mate_leagues("b") == ["sleeper:1"]
    for n in range(100, 100 + MAX_MATE_LEAGUES_PER_ACCOUNT):
        store.change_mates("a", f"sleeper:{n}", lambda _: kept("x"))
    assert store.count("a") == MAX_MATE_LEAGUES_PER_ACCOUNT
    assert len(store.mate_leagues("a", emptied=False)) == MAX_MATE_LEAGUES_PER_ACCOUNT
    store.close()


def test_a_full_account_moves_last_seasons_notes_in_one_step() -> None:
    store = NoteStore(None)
    for n in range(MAX_MATE_LEAGUES_PER_ACCOUNT):
        store.change_mates("a", f"sleeper:{n}", lambda _: kept("x"))

    def fails(_: str | None) -> str | None:
        raise RuntimeError("no")

    with pytest.raises(RuntimeError):
        store.change_mates("a", "sleeper:50", fails, in_place_of="sleeper:0")
    # A league that has no notes makes no room: neither copy is lost.
    with pytest.raises(MateLimitError):
        store.change_mates("a", "sleeper:50", lambda _: kept("y"), in_place_of="sleeper:77")
    assert store.mates("a", "sleeper:0") == kept("x")
    # Somebody else's write came first: nothing is carried over, so nothing makes way.
    store.change_mates("a", "sleeper:50", lambda now: now, in_place_of="sleeper:0")
    assert store.mates("a", "sleeper:0") == kept("x")
    store.change_mates("a", "sleeper:50", lambda _: kept("y"), in_place_of="sleeper:0")
    assert store.mates("a", "sleeper:50") == kept("y")
    assert store.mates("a", "sleeper:0") is None
    assert store.count("a") == MAX_MATE_LEAGUES_PER_ACCOUNT
    store.close()


def test_a_full_account_keeps_its_notes_into_next_season(
    api: TestClient, auth: dict[str, str]
) -> None:
    use(api, Sleeper(L10=({1: "ann"}, None), L11=({2: "ann"}, "10")))
    api.put("/api/v1/mate-notes/sleeper:10/teams/1", json=body("Ann"), headers=auth)
    for n in range(MAX_MATE_LEAGUES_PER_ACCOUNT - 1):
        put = api.put(f"/api/v1/mate-notes/espn:{n}/teams/1", json=body("x"), headers=auth)
        assert put.status_code == 200
    full = api.put("/api/v1/mate-notes/espn:99/teams/1", json=body("x"), headers=auth)
    assert full.status_code == 409
    new = "/api/v1/mate-notes/sleeper:11"
    assert notes(api.get(new, headers=auth)) == {"2": "Ann"}
    assert notes(api.get(new, headers=auth)) == {"2": "Ann"}


def test_leagues_emptied_one_after_another_leave_room(
    api: TestClient, auth: dict[str, str]
) -> None:
    leagues: dict[str, Any] = {f"L{n}": ({1: "ann"}, None) for n in range(20, 40)}
    use(api, Sleeper(L10=({1: "ann"}, None), **leagues))
    api.put("/api/v1/mate-notes/sleeper:10/teams/1", json=body("Ann"), headers=auth)
    for n in range(20, 40):
        for text in ("x", ""):
            path = f"/api/v1/mate-notes/sleeper:{n}/teams/1"
            assert api.put(path, json=body(text), headers=auth).status_code == 200


def test_an_account_with_only_a_mate_note_is_found_at_start(tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "notes.sqlite3")
    store.change_mates(caller_key(41), "espn:1", lambda _: kept("x"))
    store.close()
    assert damaged.highest_account_number(tmp_path) == 41


def test_the_persons_copy_of_their_data_has_all_that_is_kept(
    api: TestClient, auth: dict[str, str]
) -> None:
    use(api, Sleeper(L10=({1: "ann"}, None)))
    api.put("/api/v1/mate-notes/sleeper:10/teams/1", json=body("Ann"), headers=auth)
    api.put(f"{ESPN}/teams/3", json=body("x"), headers=auth)
    found = api.get("/api/v1/account/data", headers=auth).json()
    text = json.dumps(found)
    assert '"sleeperUserId": "ann"' in text
    assert text.count("sleeperUserId") == 1  # ESPN's note has no person
