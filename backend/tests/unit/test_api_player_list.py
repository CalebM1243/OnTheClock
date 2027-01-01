"""All players of a league in one list (issue #2008), on the player view's made-up Sleeper
league and ESPN snapshot: every filter and sort, the pages, and the same points as the
player view says."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.player_list import KEPT_LEAGUES, KEPT_SECONDS, League, Leagues
from ontheclock.domain.enums import Position
from ontheclock.waivers.player_list import Listed, chosen, first_week, rows
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit.test_api_player_view import (
    ESPN,
    SCHEDULE,
    STATS,
    USER,
    Lines,
    _api,
    _espn_body,
    _espn_player,
    _Players,
    _stat,
    _view,
    _weeks,
)

EXTRA = 120


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    _weeks(fake_sleeper)
    return fake_sleeper


def _many(fake: FakeSleeperAPI) -> None:
    """:func:`_weeks`, and :data:`EXTRA` receivers who catch 3 in every week, so they are
    level with each other."""

    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        rows_ = [_stat("theirs", "RB", 12, "BUF"), _stat("q1", "QB", 1, "KC")]
        rows_.append(_stat("fa", "RB", 10 if week < 8 else 1, "KC"))
        rows_ += [_stat(f"x{n:03}", "WR", 3, "LV") for n in range(EXTRA)]
        return httpx.Response(200, json=rows_)

    fake.router.get(url__regex=STATS).mock(side_effect=answer)


def _named(api: TestClient) -> None:
    """Sleeper's player list, which names the players the projections leave out."""
    listed = {
        f"x{n:03}": SleeperPlayer(f"x{n:03}", f"Extra {EXTRA - n:03}", Position.WR, "LV", None)
        for n in range(EXTRA)
    }
    api.app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)  # type: ignore[attr-defined]


def _list(api: TestClient, status: int = 200, **query: Any) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/players", params={**USER, **query})
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


def _every(api: TestClient, **query: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    page = 1
    while True:
        body = _list(api, page=page, **query)
        found += body["players"]
        if not body["more"]:
            assert len(found) == body["total"]
            return found
        page += 1


def test_the_list_says_who_has_each_player_and_what_he_did(league: FakeSleeperAPI) -> None:
    with _api(Lines(SCHEDULE)) as api:
        body = _list(api)
    by_id = {p["playerId"]: p for p in body["players"]}
    assert (body["week"], body["weeks"], body["firstWeek"], body["hidden"]) == (11, 10, 1, 0)
    assert (by_id["fa"]["status"], by_id["fa"]["owner"]) == ("free", None)
    assert by_id["q1"]["status"] == "yours"
    assert (by_id["theirs"]["status"], by_id["theirs"]["owner"]) == ("taken", "The Rivals")
    assert by_id["theirs"]["addable"] is None
    assert (by_id["fa"]["games"], by_id["fa"]["points"], by_id["fa"]["perGame"]) == (8, 80.0, 10.0)
    assert by_id["fa"]["expected"] is not None


@pytest.mark.parametrize("who", ["all", "free", "taken", "mine"])
def test_who_filters_by_who_has_him(league: FakeSleeperAPI, who: str) -> None:
    with _api() as api:
        found = _every(api, who=who)
    wanted = {"free": {"free"}, "taken": {"taken"}, "mine": {"yours"}}.get(who)
    statuses = {p["status"] for p in found}
    assert statuses
    assert wanted is None or statuses == wanted


def test_a_position_shows_that_position_only(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert {p["position"] for p in _every(api, position="RB")} == {"RB"}


@pytest.mark.parametrize(("sort", "field"), [("points", "points"), ("per_game", "perGame"),
                                             ("ahead", "expected")])  # fmt: skip
def test_each_sort_puts_the_most_first_and_the_unknown_last(
    league: FakeSleeperAPI, sort: str, field: str
) -> None:
    _many(league)
    with _api() as api:
        _named(api)
        found = _every(api, sort=sort)
    figures = [p[field] for p in found]
    known = [f for f in figures if f is not None]
    assert figures == sorted(known, reverse=True) + [None] * (len(figures) - len(known))


def test_pages_neither_repeat_nor_skip_and_level_players_go_by_name(
    league: FakeSleeperAPI,
) -> None:
    _many(league)
    with _api() as api:
        _named(api)
        first = _list(api, position="WR")
        found = _every(api, position="WR")
        by_name = _every(api, sort="name")
    assert len(first["players"]) == 50
    assert first["more"]
    ids = [p["playerId"] for p in found]
    assert len(ids) == len(set(ids))
    level = [p["name"] for p in found if p["playerId"].startswith("x")]
    assert level == sorted(level)
    assert len(level) == EXTRA
    names = [p["name"].casefold() for p in by_name]
    assert names == sorted(names)


@pytest.mark.parametrize(("over", "first", "points"), [("season", 1, 73.0), ("4", 7, 13.0),
                                                       ("1", 10, 1.0)])  # fmt: skip
def test_the_weeks_asked_for_are_the_weeks_counted(
    league: FakeSleeperAPI, over: str, first: int, points: float
) -> None:
    _many(league)
    with _api() as api:
        body = _list(api, over=over, position="RB")
    assert body["firstWeek"] == first
    assert next(p for p in body["players"] if p["playerId"] == "fa")["points"] == points


def test_the_points_are_the_player_views_for_fifty_players(league: FakeSleeperAPI) -> None:
    _many(league)
    with _api() as api:
        _named(api)
        listed = _list(api)["players"]
        assert len(listed) == 50
        for row in listed:
            season = _view(api, row["playerId"])["season"]
            assert (row["games"], row["points"], row["perGame"]) == (
                season["games"],
                season["points"],
                season["perGame"],
            )


def test_before_week_one_is_over_there_is_no_list(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 1}
    with _api() as api:
        body = _list(api)
    assert (body["weeks"], body["total"], body["players"]) == (0, 0, [])


def test_without_scores_the_list_still_says_who_has_whom(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)  # every week of stats comes back empty
    with _api() as api:
        body = _list(api)
    assert (body["scored"], body["weeks"]) == (False, 0)
    assert body["players"]
    assert {p["points"] for p in body["players"]} == {None}


@pytest.mark.parametrize(
    "query",
    [{"position": "DL"}, {"who": "none"}, {"over": "3"}, {"sort": "age"}, {"page": 0},
     {"page": 1001}],
)  # fmt: skip
def test_a_bad_question_is_refused(league: FakeSleeperAPI, query: dict[str, Any]) -> None:
    with _api() as api:
        _list(api, 422, **query)


def test_one_reading_answers_every_question(league: FakeSleeperAPI) -> None:
    seen: list[str] = []
    _weeks(league, seen)
    with _api() as api:
        _list(api)
        seen.clear()
        _list(api, sort="name", who="free", over="4")
    assert seen == []


def test_an_espn_league_lists_the_players_it_knows_and_counts_the_rest(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        body = _espn_body(players=[_espn_player(1, 9), _espn_player(2, 5), _espn_player(8, 20)])
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        found = api.get(f"{ESPN}/players").json()
        view = api.get(f"{ESPN}/players/8").json()
    assert found["hidden"] == 2
    (row,) = found["players"]
    assert (row["playerId"], row["status"], row["owner"]) == ("8", "taken", "The Rivals")
    assert (row["points"], row["perGame"]) == (view["season"]["points"], view["season"]["perGame"])


def test_an_espn_league_without_its_rules_lists_players_without_points(
    league: FakeSleeperAPI,
) -> None:
    body = _espn_body()
    del body["scoringItems"]
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        found = api.get(f"{ESPN}/players").json()
    assert (found["scored"], found["total"]) == (False, 1)


def test_an_espn_league_nobody_sent_is_a_404(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/players").status_code == 404


def test_the_last_weeks_never_start_before_week_one() -> None:
    assert (first_week(2, "4"), first_week(9, "4"), first_week(9, "1")) == (1, 6, 9)


def test_two_of_one_name_keep_their_order() -> None:
    two = [
        Listed(pid, "Sam Same", "WR", None, None, "free", None, None, None, None, None)
        for pid in ("b", "a")
    ]
    found = chosen(rows(two, {}), position=None, who="all", sort="points")
    assert [r.player.player_id for r in found] == ["a", "b"]


async def test_a_kept_league_is_let_go_when_nobody_asks_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ontheclock.api.player_list.KEPT_SECONDS", 0.05)
    kept = Leagues()
    kept.put(("first",), League(1, None, ()))
    await asyncio.sleep(0.03)
    kept.put(("first",), League(2, None, ()))  # worked out again: its time starts anew
    await asyncio.sleep(0.03)
    assert len(kept._kept) == 1
    await asyncio.sleep(0.1)
    assert not kept._kept


async def test_a_kept_league_is_let_go_in_time_and_the_oldest_first() -> None:
    now = [0.0]
    kept = Leagues(lambda: now[0])
    league = League(1, None, ())
    for n in range(KEPT_LEAGUES + 1):
        kept.put((n,), league)
    assert kept.get((0,)) is None
    assert kept.get((1,)) is league
    now[0] = KEPT_SECONDS
    assert kept.get((1,)) is None


_COLUMNS = [
    ("points", "points", False),
    ("per_game", "perGame", False),
    ("games", "games", False),
    ("last", "last", False),
    ("ahead", "expected", False),
    ("owned", "owned", False),
    ("started", "started", False),
    ("change", "change", False),
    ("bye", "bye", True),
    ("opponent", "opponent", True),
]


def _figure_of(row: dict[str, Any], field: str) -> Any:
    if field == "opponent":
        return (row.get("meets") or {}).get("opponent")
    if field == "games":
        return row["games"] or None
    return row.get(field)


def _shares(fake: FakeSleeperAPI) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[-1])
        owned = {"fa": 40 + week, "q1": 90, "theirs": 70}
        return httpx.Response(
            200, json={p: {"owned": share, "started": share / 2} for p, share in owned.items()}
        )

    fake.router.get(url__startswith="https://api.sleeper.app/players/nfl/research/").mock(
        side_effect=answer
    )


@pytest.mark.parametrize(("sort", "field", "least_first"), _COLUMNS)
@pytest.mark.parametrize("reverse", [False, True])
def test_every_column_sorts_both_ways_with_the_unknown_last(
    league: FakeSleeperAPI, sort: str, field: str, least_first: bool, reverse: bool
) -> None:
    _many(league)
    _shares(league)
    with _api(Lines(SCHEDULE)) as api:
        _named(api)
        found = _every(api, sort=sort, reverse=reverse, over="4")
    figures = [_figure_of(p, field) for p in found]
    known = [f for f in figures if f is not None]
    most_first = least_first == reverse
    assert figures == sorted(known, reverse=most_first) + [None] * (len(figures) - len(known))


def test_the_rows_say_the_latest_week_and_how_many_have_him(league: FakeSleeperAPI) -> None:
    _shares(league)
    with _api(Lines(SCHEDULE)) as api:
        by_id = {p["playerId"]: p for p in _every(api, show="all")}
    assert by_id["fa"]["last"] == 10.0
    assert (by_id["fa"]["owned"], by_id["fa"]["started"], by_id["fa"]["change"]) == (51, 26, 1)
    assert "owned" not in by_id["w1"]


def test_names_turn_round_too(league: FakeSleeperAPI) -> None:
    with _api() as api:
        forward = [p["playerId"] for p in _every(api, sort="name")]
        back = [p["playerId"] for p in _every(api, sort="name", reverse=True)]
    assert back == forward[::-1]
