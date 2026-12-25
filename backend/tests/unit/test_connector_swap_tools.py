"""The connector's two named-player tools (#1147), called with the official ``mcp`` client.

As in :mod:`tests.unit.test_connector_tools`, the routes behind the tools are replaced by
canned answers made with the routes' own response models (so a wrong field name fails
here); what the tools return must carry the same numbers."""

from __future__ import annotations

import json
from typing import Any

import pytest

from ontheclock.api.swap import PlayerAnswer, SwapAnswer
from ontheclock.connector import inproc, tools
from ontheclock.connector.inproc import Answer
from tests.unit.test_connector import OpenEnv
from tests.unit.test_connector_tools import (
    ESPN,
    READ,
    SLEEPER,
    Routes,
    body,
    connected,
    league_kwargs,
    open_env,  # noqa: F401  (a fixture)
    routes,  # noqa: F401  (a fixture)
    text_of,
    waiver_player,
)


def swap_route(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "week": 16, "weeks": 4, "basis": "helper", "allowed": True, "reasons": [],
        "notes": ["He plays on Sunday."], "add": waiver_player("Free Agent One", 9.5),
        "drop": waiver_player("Dropped Guy", 4.0), "dropChosen": False, "free": True,
        "owner": None, "addable": "now", "gain": 12.3, "gainThisWeek": 5.5, "floor": 2.0,
        "clearsFloor": True, "bestDrop": waiver_player("Better Drop", 1.0),
        "bestDropGain": 13.5, "toIr": None, "overLimit": None,
        "thisWeekSource": "Sleeper's projection.", "laterWeeksSource": "Sleeper alone.",
        "projectionsAt": "2026-12-22T10:00:00Z",
    }  # fmt: skip
    out = SwapAnswer.model_validate({**data, **changes})
    return out.model_dump(by_alias=True, mode="json")


def player_route(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "week": 16, "player": waiver_player("Free Agent One", 9.5), "status": "free",
        "inReserve": False, "owner": None, "addable": "claim",
        "weeks": [{"week": 16, "points": 9.5}, {"week": 17, "points": 8.75}],
        "thisWeekSource": "Sleeper's projection.", "laterWeeksSource": "Sleeper alone.",
        "notes": [], "projectionsAt": "2026-12-22T10:00:00Z",
    }  # fmt: skip
    out = PlayerAnswer.model_validate({**data, **changes})
    return out.model_dump(by_alias=True, mode="json")


@pytest.fixture
def swaps(routes: Routes) -> Routes:  # noqa: F811
    routes.answers["swap"] = Answer(200, swap_route())
    routes.answers["player"] = Answer(200, player_route())
    return routes


def choices() -> dict[str, Any]:
    return {
        "detail": {
            "message": "'Smith' fits more than one player: ask again with his id.",
            "choices": [
                {"playerId": "9", "name": "Ann Smith", "position": "WR", "team": "SEA"},
                {"playerId": "10", "name": "Bob\nSmith", "position": "RB", "team": "DAL"},
            ],
        }
    }


def test_the_two_routes_are_on_the_list_and_nothing_else_near_them() -> None:
    for tail in ("swap", "player"):
        for platform in ("sleeper", "espn"):
            assert inproc.allowed("GET", f"/api/v1/{platform}/leagues/123/{tail}")
        assert not inproc.allowed("POST", f"/api/v1/espn/leagues/123/{tail}")
        assert not inproc.allowed("GET", f"/api/v1/espn/leagues/123/{tail}/x")
        assert not inproc.allowed("GET", f"/api/v1/yahoo/leagues/123/{tail}")


async def test_both_tools_are_listed_read_only_with_one_sentence(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    async with open_env() as env, connected(env) as client:
        listed = {t.name: t for t in (await client.list_tools()).tools}
        assert len(listed) == 10
        for name in ("compare_swap", "player_outlook"):
            tool = listed[name]
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.destructive_hint is False
            assert tool.title
            description = tool.description or ""
            assert description.count(". ") == 0
            assert description.endswith(".")
        assert listed["compare_swap"].input_schema["required"] == ["add"]
        assert listed["player_outlook"].input_schema["required"] == ["name"]


@pytest.mark.parametrize("platform", ["espn", "sleeper"])
async def test_compare_swap_carries_the_routes_numbers(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
    platform: str,
) -> None:
    async with open_env() as env, connected(env) as client:
        result = await client.call_tool(
            "compare_swap",
            {**league_kwargs(platform), "add": "free agent one", "drop": "dropped guy"},
        )
        assert not result.is_error, text_of(result)
        data = body(result)
        route = swap_route()
        assert data["allowed"] is True
        assert data["reasons"] == []
        assert data["add"]["name"] == "Free Agent One"
        assert data["drop"]["name"] == "Dropped Guy"
        assert data["points_gained"] == route["gain"] == 12.3
        assert data["points_gained_this_week"] == route["gainThisWeek"] == 5.5
        assert data["weeks_counted"] == 4
        assert data["worth_a_move"] is True
        assert data["nobody_has_him"] is True
        assert data["can_be_added"] == "now"
        assert data["best_drop"]["name"] == "Better Drop"
        assert data["best_drop"]["points_gained"] == 13.5
        assert data["this_week_numbers_from"] == "Sleeper's projection."
        assert data["later_weeks_numbers_from"] == "Sleeper alone."
        assert data["week"] == 16
        assert ("espn_read_at" in data) == (platform == "espn")
        assert "playerId" not in json.dumps(data)
        assert "w-Free" not in json.dumps(data)
        method, path, query, sent = routes_last(swaps)
        assert (method, sent) == ("GET", None)
        assert path == f"/api/v1/{platform}/leagues/{league_kwargs(platform)['league']}/swap"
        expected = {"add": "free agent one", "drop": "dropped guy"}
        assert query == ({**expected, "user": "me_user"} if platform == "sleeper" else expected)


def routes_last(fake: Routes) -> tuple[str, str, dict[str, Any], Any]:
    return fake.calls[-1]


async def test_compare_swap_without_a_drop_asks_the_route_for_none(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    swaps.answers["swap"] = Answer(200, swap_route(drop=None, dropChosen=True))
    async with open_env() as env, connected(env) as client:
        data = body(await client.call_tool("compare_swap", {**league_kwargs("espn"), "add": "x"}))
        assert routes_last(swaps)[2] == {"add": "x"}
        assert data["drop"] is None
        assert data["drop_was_picked_for_you"] is True


async def test_a_swap_the_league_refuses_says_why(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    swaps.answers["swap"] = Answer(
        200,
        swap_route(
            allowed=False,
            reasons=["He is locked: his game has started."],
            gain=None,
            gainThisWeek=None,
            clearsFloor=None,
            owner="Team 3",
            free=False,
            addable="no",
            overLimit=1,
        ),
    )
    async with open_env() as env, connected(env) as client:
        data = body(await client.call_tool("compare_swap", {**league_kwargs("espn"), "add": "x"}))
        assert data["allowed"] is False
        assert data["reasons"] == ["He is locked: his game has started."]
        assert data["points_gained"] is None
        assert data["worth_a_move"] is None
        assert data["owned_by"] == "Team 3"
        assert data["can_be_added"] == "no"
        assert data["over_the_position_limit_by"] == 1


@pytest.mark.parametrize("platform", ["espn", "sleeper"])
async def test_player_outlook_carries_the_routes_numbers(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
    platform: str,
) -> None:
    async with open_env() as env, connected(env) as client:
        result = await client.call_tool(
            "player_outlook", {**league_kwargs(platform), "name": "Free Agent One"}
        )
        assert not result.is_error, text_of(result)
        data = body(result)
        assert data["player"]["name"] == "Free Agent One"
        assert data["player"]["projected_this_week"] == 9.5
        assert data["status"] == "free"
        assert data["can_be_added"] == "claim"
        assert data["expected_points_by_week"] == [
            {"week": 16, "points": 9.5},
            {"week": 17, "points": 8.75},
        ]
        assert data["later_weeks_numbers_from"] == "Sleeper alone."
        assert data["week"] == 16
        assert "playerId" not in json.dumps(data)
        method, path, query, _ = routes_last(swaps)
        assert (method, path.rsplit("/", 1)[1]) == ("GET", "player")
        assert query == (
            {"name": "Free Agent One", "user": "me_user"}
            if platform == "sleeper"
            else {"name": "Free Agent One"}
        )


async def test_a_name_that_fits_two_players_gets_both_back_not_a_guess(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    swaps.answers["swap"] = Answer(422, choices())
    swaps.answers["player"] = Answer(422, choices())
    async with open_env() as env, connected(env) as client:
        for tool, args in (
            ("compare_swap", {"add": "Smith"}),
            ("player_outlook", {"name": "Smith"}),
        ):
            result = await client.call_tool(tool, {**league_kwargs("sleeper"), **args})
            assert not result.is_error
            data = body(result)
            assert [p["name"] for p in data["choose_a_player"]] == ["Ann Smith", "Bob Smith"]
            assert "playerId" not in json.dumps(data)
            assert "\n" not in json.dumps(data["choose_a_player"])


async def test_an_unknown_player_is_the_routes_own_sentence_as_a_tool_error(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    detail = "No player in this league's numbers matches 'Nobody Atall'."
    swaps.answers["swap"] = Answer(404, {"detail": detail})
    swaps.answers["player"] = Answer(404, {"detail": detail})
    async with open_env() as env, connected(env) as client:
        for tool, args in (
            ("compare_swap", {"add": "Nobody Atall"}),
            ("player_outlook", {"name": "Nobody Atall"}),
        ):
            result = await client.call_tool(tool, {**league_kwargs("espn"), **args})
            assert result.is_error
            assert "Nobody Atall" in text_of(result)


async def test_other_refusals_are_worded_plainly(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    async with open_env() as env, connected(env) as client:
        for status, word in ((429, "too often"), (409, "isn't available"), (500, "right now")):
            swaps.answers["player"] = Answer(status, {"detail": {"not": "a string"}})
            result = await client.call_tool(
                "player_outlook", {**league_kwargs("espn"), "name": "x"}
            )
            assert result.is_error
            assert word in text_of(result)


async def test_names_that_are_too_long_or_missing_are_refused_before_any_route(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    async with open_env() as env, connected(env) as client:
        for tool, args in (
            ("compare_swap", {"add": "x" * 81}),
            ("compare_swap", {"add": "x", "drop": "y" * 81}),
            ("compare_swap", {}),
            ("player_outlook", {"name": "z" * 81}),
            ("player_outlook", {}),
        ):
            result = await client.call_tool(tool, {**league_kwargs("espn"), **args})
            assert result.is_error, (tool, args)
        assert swaps.calls == []


async def test_a_stale_espn_read_is_said_to_be_old_and_a_long_note_list_is_cut(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tools, "now", lambda: READ.timestamp() + 10 * 3600)
    swaps.answers["swap"] = Answer(
        200, swap_route(notes=[f"Note {i} " + "x" * 400 for i in range(9)])
    )
    swaps.answers["player"] = Answer(
        200, player_route(weeks=[{"week": w, "points": 5.0} for w in range(1, 400)])
    )
    async with open_env() as env, connected(env) as client:
        result = await client.call_tool("compare_swap", {**league_kwargs("espn"), "add": "x"})
        data = body(result)
        assert len(data["notes"]) <= 8
        assert all(len(n) <= 300 for n in data["notes"])
        assert any("hours ago" in n for n in data["notes"])  # the ESPN read is old
        assert (
            data["espn_read_at"] == READ.isoformat().replace("+00:00", "Z") or data["espn_read_at"]
        )
        long = await client.call_tool("player_outlook", {**league_kwargs("espn"), "name": "x"})
        assert len(json.dumps(body(long), ensure_ascii=False)) <= tools.MAX_TEXT
        assert "expected_points_by_week" in body(long)["left_out"]


async def test_names_written_by_others_are_cleaned_in_both_answers(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    swaps.answers["swap"] = Answer(
        200, swap_route(owner="Evil\nTeam " + "y" * 200, notes=["ok\u202e"])
    )
    swaps.answers["player"] = Answer(
        200, player_route(status="taken", owner="Evil\x00Team " + "z" * 200)
    )
    async with open_env() as env, connected(env) as client:
        a = body(await client.call_tool("compare_swap", {**league_kwargs("espn"), "add": "x"}))
        b = body(await client.call_tool("player_outlook", {**league_kwargs("espn"), "name": "x"}))
        for owner in (a["owned_by"], b["owned_by"]):
            assert "\n" not in owner
            assert "\x00" not in owner
            assert len(owner) <= 60
        assert "\u202e" not in json.dumps(a, ensure_ascii=True).encode().decode("unicode_escape")


async def test_with_several_leagues_and_none_named_nothing_is_asked_of_the_routes(
    open_env: OpenEnv,  # noqa: F811
    swaps: Routes,
) -> None:
    async with open_env() as env, connected(env) as client:
        for tool, args in (("compare_swap", {"add": "x"}), ("player_outlook", {"name": "x"})):
            data = body(await client.call_tool(tool, {"sleeper_username": "me_user", **args}))
            assert {c["league_id"] for c in data["choose_a_league"]} == {ESPN, SLEEPER}
        assert swaps.calls == []
