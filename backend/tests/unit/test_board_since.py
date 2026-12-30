"""``GET /api/v1/board/since`` (issue #2708): what changed for the players on the caller's
list since they last looked."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.board_since import changed, since_day
from ontheclock.board.notes import Look, NoteStore
from ontheclock.club_changes import Change as ClubRow
from ontheclock.config import Settings
from ontheclock.depth_changes import Change as DepthRow
from ontheclock.domain.enums import Position
from ontheclock.injury_changes import Change as InjuryRow
from ontheclock.main import create_app

TODAY = datetime.now(UTC).date()


def _day(ago: int) -> str:
    return (TODAY - timedelta(days=ago)).isoformat()


def _held(*rows: object) -> SimpleNamespace:
    return SimpleNamespace(rows=lambda: list(rows))


def _player(pid: str, name: str, club: str = "DEN") -> SleeperPlayer:
    return SleeperPlayer(pid, name, Position.RB, club)


PLAYERS = {p: _player(p, n) for p, n in (("1", "Ann"), ("2", "Bo"), ("3", "Cy"), ("4", "Dee"))}


def _club(pid: str, before: str | None, after: str | None, ago: int = 1) -> ClubRow:
    return ClubRow(pid, "x", "RB", before, after, _day(ago))


def _injury(pid: str, before: str | None, after: str | None, ago: int = 1) -> InjuryRow:
    return InjuryRow(pid, "x", "RB", before, after, _day(ago))


def _place(
    pid: str, before: int | None, after: int | None, ago: int = 1, was: str | None = None
) -> DepthRow:
    return DepthRow(pid, "x", "RB", "DEN", was, before, after, _day(ago))


def _changed(
    clubs: list[ClubRow] | None = None,
    injuries: list[InjuryRow] | None = None,
    places: list[DepthRow] | None = None,
    listed: set[str] | None = None,
    since: int = 10,
) -> list[Any]:
    return changed(
        listed or set(PLAYERS),
        PLAYERS,
        (_held(*(clubs or [])), _held(*(injuries or [])), _held(*(places or []))),
        TODAY - timedelta(days=since),
        True,
    )


def test_each_kind_is_found_and_one_row_holds_two() -> None:
    found = _changed(
        clubs=[_club("1", "NYJ", "DEN")],
        injuries=[_injury("2", "Questionable", "Out"), _injury("3", None, "Out")],
        places=[_place("3", 2, 1)],
    )
    by_name = {p.name: p for p in found}
    assert set(by_name) == {"Ann", "Bo", "Cy"}
    assert (by_name["Ann"].moved_club.before, by_name["Ann"].moved_club.after) == ("NYJ", "DEN")
    assert by_name["Bo"].injury.after == "Out"
    assert by_name["Cy"].injury.after == "Out"
    assert (by_name["Cy"].place.before, by_name["Cy"].place.after) == (2, 1)


def test_what_went_and_came_back_is_left_out_and_the_end_is_what_is_said() -> None:
    assert _changed(injuries=[_injury("1", None, "Out", 5), _injury("1", "Out", None, 2)]) == []
    assert _changed(places=[_place("1", 1, 2, 5), _place("1", 2, 1, 2)]) == []
    (one,) = _changed(
        injuries=[_injury("1", None, "Questionable", 5), _injury("1", "Questionable", "Out", 2)]
    )
    assert (one.injury.before, one.injury.after, one.day) == (None, "Out", _day(2))


def test_a_new_clubs_place_is_never_set_against_the_old_one() -> None:
    (one,) = _changed(clubs=[_club("1", "NYJ", "DEN")], places=[_place("1", 1, 2, was="NYJ")])
    assert (one.place.before, one.place.after, one.place.club) == (None, 2, "DEN")


def test_only_listed_players_and_only_the_period() -> None:
    rows = [
        _injury("1", None, "Out", 2),
        _injury("2", None, "Out", 2),
        _injury("3", None, "Out", 20),
    ]
    assert [p.name for p in _changed(injuries=rows, listed={"1", "3"})] == ["Ann"]


@pytest.mark.parametrize(
    ("look", "expected"),
    [
        (Look(None, None, None), (14, True)),
        (Look(None, _day(0), _day(5)), (5, True)),
        (Look(_day(3), _day(0), _day(1)), (3, False)),
        (Look(_day(90), _day(0), None), (45, True)),
        (Look(None, _day(0), _day(60)), (45, True)),
    ],
)
def test_since_got_it_else_the_last_visit_and_never_past_45_days(
    look: Look, expected: tuple[int, bool]
) -> None:
    day, counts = since_day(look, TODAY)
    assert ((TODAY - day).days, counts) == expected


def test_a_visit_keeps_the_one_before_and_a_second_today_changes_nothing() -> None:
    store = NoteStore()
    assert store.visit("a", "2027-07-01") == Look(None, "2027-07-01", None)
    assert store.visit("a", "2027-07-04") == Look(None, "2027-07-04", "2027-07-01")
    assert store.visit("a", "2027-07-04") == Look(None, "2027-07-04", "2027-07-01")
    store.got_it("a", "2027-07-04")
    assert store.look("a").got_it == "2027-07-04"
    assert store.look("b") == Look(None, None, None)
    store.delete_account("a")
    assert store.look("a") == Look(None, None, None)
    store.close()


# -------------------------------------------------------------------------- the routes


class _Waivers:
    def __init__(self, week: tuple[str, int] | None = None) -> None:
        self.week = week

    async def nfl_week(self) -> tuple[str, int] | None:
        return self.week


@contextmanager
def _api(week: tuple[str, int] | None = None) -> Iterator[TestClient]:
    app = create_app(Settings(environment="test", api_requests_per_minute=1000))
    with TestClient(app) as api:
        app.state.waivers = _Waivers(week)
        app.state.sleeper_players = SimpleNamespace(positions=lambda: PLAYERS)
        app.state.injury_changes = _held(_injury("1", None, "Out", 2), _injury("2", None, "Out", 2))
        app.state.club_changes = app.state.depth_changes = None
        yield api


def _tag(api: TestClient, pid: str, tag: str = "target") -> None:
    said = api.put(f"/api/v1/board/notes/sleeper:{pid}", json={"tag": tag, "note": ""})
    assert said.status_code == 200, said.text


def test_with_no_list_nobodys_changes_and_it_says_so() -> None:
    with _api() as api:
        body = api.get("/api/v1/board/since").json()
    assert (body["hasList"], body["players"], body["off"]) == (False, [], False)


def test_only_the_listed_players_then_nothing_after_got_it() -> None:
    with _api() as api:
        _tag(api, "1")
        _tag(api, "2", "avoid")
        body = api.get("/api/v1/board/since").json()
        assert [p["name"] for p in body["players"]] == ["Ann"]
        assert api.post("/api/v1/board/since/got-it").status_code == 204
        assert api.get("/api/v1/board/since").json()["players"] == []
        again = api.get("/api/v1/board/since", params={"from": _day(14)}).json()
        assert [p["name"] for p in again["players"]] == ["Ann"]


def test_a_visit_alone_does_not_clear_the_card() -> None:
    with _api() as api:
        _tag(api, "1")
        for _ in range(2):
            assert len(api.get("/api/v1/board/since").json()["players"]) == 1


def test_from_is_never_more_than_45_days_back() -> None:
    with _api() as api:
        _tag(api, "1")
        # The day may turn between TODAY and the answer, so the test reads the clock again.
        before = datetime.now(UTC).date()
        body = api.get("/api/v1/board/since", params={"from": "2000-01-01"}).json()
        after = datetime.now(UTC).date()
        days = timedelta(days=45)
        assert before - days <= date.fromisoformat(body["since"]) <= after - days


def test_off_while_the_season_runs() -> None:
    with _api(("2027", 3)) as api:
        _tag(api, "1")
        body = api.get("/api/v1/board/since").json()
        assert (body["off"], body["players"]) == (True, [])
