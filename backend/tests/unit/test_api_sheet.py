"""The cheat sheet from league settings alone (``POST /api/v1/sheet``)."""

from __future__ import annotations

import asyncio
import copy
import json
import os
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import Request
from pydantic import ValidationError

from ontheclock.api.sheet import _with_byes, draft_season
from ontheclock.domain.enums import RosterSlot
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.models import save_model
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.sheet import (
    SHEET_DRAFT_PREFIX,
    SettingsSource,
    Sheet,
    SheetSessions,
    SheetSettings,
    sheet_context,
)
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.prediction_helpers import make_table
from tests.unit.test_api import LIVE_ID, live_api, models_dir, projection_rows, serve_projections
from tests.unit.test_presence import two_ways

__all__ = ["models_dir"]  # the fixture, used by name

SHEET = "/api/v1/sheet"
LIVE_SHEET = f"/api/v1/sleeper/drafts/{LIVE_ID}/sheet"


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 8, 20))


def test_the_draft_season_turns_over_in_october() -> None:
    assert draft_season(date(2027, 8, 20)) == "2027"
    assert draft_season(date(2027, 2, 1)) == "2027"
    assert draft_season(date(2026, 12, 16)) == "2027"
    assert draft_season(date(2026, 10, 1)) == "2027"


def test_a_twenty_team_sheet_is_made_and_a_twenty_first_team_is_refused() -> None:
    context = sheet_context(SheetSettings(teams=20, slot=20), "2027")
    assert context.settings.teams == 20
    with pytest.raises(ValueError, match="teams"):
        SheetSettings(teams=21, slot=1)


def test_settings_make_a_draft_with_no_league_and_the_same_id_for_any_slot() -> None:
    one = SheetSettings(teams=10, slot=3)
    other = one.model_copy(update={"slot": 9})
    context = sheet_context(one, "2027")
    assert context.draft_id.startswith(SHEET_DRAFT_PREFIX)
    assert context.draft_id == sheet_context(other, "2027").draft_id
    assert context.draft_id != sheet_context(one, "2028").draft_id
    # The id a sheet had before rookie lists: it seeds the predictions, so it stays.
    assert SheetSettings(teams=12, slot=1).draft_id("2027") == "sheet-38c0106e2c0494d99a9c77ad"
    rookies = one.model_copy(update={"pool": "rookies"})
    assert context.draft_id != sheet_context(rookies, "2027").draft_id
    assert context.league_id is None  # nothing to look past drafts up by
    assert context.settings.teams == 10
    assert context.platform.value == "espn"
    sleeper = sheet_context(one.model_copy(update={"platform": "sleeper"}), "2027")
    assert sleeper.platform.value == "sleeper"
    auction = sheet_context(one.model_copy(update={"auction": True}), "2027")
    assert auction.settings.auction_budget == 200
    with pytest.raises(ValueError, match="slot"):
        sheet_context(SheetSettings(teams=8, slot=9), "2027")


def test_the_source_never_ends_by_itself_and_the_sessions_are_bounded() -> None:
    async def run() -> None:
        sessions = SheetSessions(max_sessions=2, ready_seconds=2)
        contexts = [sheet_context(SheetSettings(teams=n, slot=1), "2027") for n in (8, 10, 12, 14)]
        async with sessions.use(contexts[0]) as first:
            async with sessions.use(contexts[0]) as again:
                assert again is first
            assert first.engine.snapshot().picks == ()
        async with sessions.use(contexts[1]):
            pass
        async with sessions.use(contexts[2]):
            pass
        assert len(sessions) == 2
        assert first.ended  # the least recently asked, unused, was stopped
        await sessions.close()
        with pytest.raises(RuntimeError, match="shutting down"):
            async with sessions.use(contexts[0]):
                pass
        source = SettingsSource(contexts[0])
        assert not source.synced
        assert await source.fetch_picks(contexts[0]) == []
        assert await source.load_context() is contexts[0]

    asyncio.run(asyncio.wait_for(run(), 20))


def test_a_session_in_use_is_never_stopped_to_make_room() -> None:
    async def run() -> None:
        sessions = SheetSessions(max_sessions=1, ready_seconds=2)
        a, b, c = (sheet_context(SheetSettings(teams=n, slot=1), "2027") for n in (8, 10, 12))
        async with sessions.use(a) as busy:
            async with sessions.use(b) as other:
                async with sessions.use(c) as third:
                    assert len(sessions) == 3  # all in use: kept over the limit
                assert third.ended  # done with and over the limit: stopped
                assert not busy.ended
                assert not other.ended
                assert len(sessions) == 2
            assert other.ended
            assert not busy.ended  # still in use, though the oldest
            assert len(sessions) == 1
        assert not busy.ended  # within the limit: kept for the next request
        await sessions.close()

    asyncio.run(asyncio.wait_for(run(), 20))


def test_a_session_that_is_never_ready_is_a_503_to_ask_again(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def never() -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(SettingsSource, "synced", property(lambda _self: False))
    monkeypatch.setattr(SettingsSource, "wait_synced", lambda _self: never())
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper") as api:
        api.app.state.sheet_sessions = SheetSessions(ready_seconds=0.05)  # type: ignore[attr-defined]
        answer = api.post(SHEET, json={"teams": 8, "slot": 1})
        assert answer.status_code == 503
        assert answer.headers["Retry-After"] == "2"
        assert "still being read" in answer.json()["detail"]


def test_a_sheet_from_settings_has_advice_and_odds(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    serve_projections(fake_sleeper)
    body = {"platform": "sleeper", "teams": 12, "scoring": "ppr", "bench": 6, "slot": 5}
    with live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=100) as api:
        answer = api.post(SHEET, json=body)
        assert answer.status_code == 200, answer.text
        sheet = answer.json()
        context = sheet["snapshot"]["context"]
        assert context["settings"]["teams"] == 12
        assert context["season"] == "2027"
        assert sheet["snapshot"]["picks"] == []
        options = sheet["advice"]["advice"]["advice"]["options"]
        assert len(options) > 30  # more than the panel's default
        report = sheet["availability"]
        assert report is not None
        assert report["nextPickNo"] == 5
        assert report["followingPickNo"] == 20
        assert report["afterPickNo"] == 29
        assert sheet["noOddsBecause"] is None
        board = sheet["board"]
        assert all(p["price"] is None for p in board)  # a snake draft has no prices
        assert len(board) > len(options)  # every projected player, not only the options
        assert {p["position"] for p in board} >= {"QB", "RB", "WR", "TE", "K"}
        values = [p["value"] for p in board]
        assert values == sorted(values, reverse=True)
        assert board[0]["points"] > 0
        # The same league again reuses its draft; another slot is the same draft.
        again = api.post(SHEET, json={**body, "slot": 8}).json()
        assert again["snapshot"]["context"]["draftId"] == context["draftId"]
        assert again["availability"]["nextPickNo"] == 8
        sessions = api.app.state.sheet_sessions  # type: ignore[attr-defined]
        assert len(sessions) == 1
        # Nothing about the made-up draft is a live draft the server follows.
        assert len(api.app.state.draft_hub) == 0  # type: ignore[attr-defined]


def _autopick_models(folder: Path) -> Path:
    """Models whose mixture has an autopick seat (only those can use a room's list),
    with the made-up ADP table of 260 players (``p000..p259``)."""
    folder.mkdir()
    save_model(two_ways(), folder / "archetypes.json")
    book = AdpBook({"2027": make_table(260, key="2027")})
    (folder / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    (folder / "report.json").write_text(json.dumps({"info": {"max_rounds": 22}}))
    return folder


def test_an_espn_sheet_in_august_is_predicted_from_this_years_list(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    rows = projection_rows() + [
        {"player_id": f"p{n:03d}", "stats": {}, "season": "2027"} for n in range(120, 260)
    ]  # the list must place half of the players the models know
    for row in rows:
        if row["player_id"].startswith("p"):  # a list in the reverse of the models' order
            for field in ("adp_std", "adp_ppr", "adp_half_ppr", "adp_2qb"):
                row["stats"][field] = 261.0 - int(row["player_id"][1:])
    rookie = {  # on this year's list, in last season's table never
        "player_id": "r001",
        "player": {"position": "RB", "first_name": "Rookie", "last_name": "Back"},
        "stats": {f: 2.5 for f in ("adp_std", "adp_ppr", "adp_half_ppr", "adp_2qb")},
        "season": "2027",
    }
    serve_projections(fake_sleeper, [*rows, rookie])
    models = _autopick_models(tmp_path / "models")
    espn = {"teams": 12, "scoring": "ppr", "slot": 5}

    def report(room_list: bool) -> dict[str, Any]:
        with live_api(
            advice_projections="sleeper",
            models_dir=models,
            prediction_runs=100,
            prediction_room_list=room_list,
        ) as api:
            answer: dict[str, Any] = api.post(SHEET, json=espn).json()["availability"]
        return answer

    old, new = report(False), report(True)  # old: last season's table, as before
    assert old["roomListUsed"] is False
    assert new["roomListUsed"] is True
    before = {p["playerId"]: p["adp"] for p in old["players"]}
    after = {p["playerId"]: p["adp"] for p in new["players"]}
    # The list puts p259 first: its place follows the list, not last year's table.
    assert after["p259"] < before["p259"]
    # A player only on the list (next year's rookie) has odds with it, none without.
    assert "r001" in after
    assert "r001" not in before


def test_the_odds_name_players_by_the_bare_id_the_boards_key_ends_in(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    """The client matches the two spellings (``sleeper:9221`` on the board, ``9221`` in
    the odds): this pins what the server sends. With ``OTC_SHEET_FIXTURE=<file>`` set it
    also writes the answer (its pick numbers, board and odds) to that file: how
    ``clients/tests/fixtures/sheet-12x16.json`` was made, from the repository root:
    ``cd backend && OTC_SHEET_FIXTURE=../clients/tests/fixtures/sheet-12x16.json uv run
    pytest tests/unit/test_api_sheet.py -k bare_id``."""
    serve_projections(fake_sleeper)
    body = {"platform": "sleeper", "teams": 12, "scoring": "ppr", "bench": 6, "slot": 5}
    with live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=100) as api:
        sheet = api.post(SHEET, json=body).json()
    board = sheet["board"]
    assert all(p["playerId"].startswith("sleeper:") for p in board)
    odds = sheet["availability"]["players"]
    assert odds
    assert not any(":" in p["playerId"] for p in odds)
    on_board = {p["playerId"].removeprefix("sleeper:") for p in board}
    assert sum(p["playerId"] in on_board for p in odds) >= 100
    target = os.environ.get("OTC_SHEET_FIXTURE")
    if target:
        trimmed = {
            "teams": 12,
            "slot": 5,
            "board": board,
            "availability": {
                key: sheet["availability"][key]
                for key in ("nextPickNo", "followingPickNo", "afterPickNo")
            }
            | {"players": odds},
        }
        Path(target).write_text(json.dumps(trimmed, indent=1, sort_keys=True) + "\n")


def test_an_espn_auction_sheet_has_prices_and_says_why_there_are_no_odds(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    rows = projection_rows()
    for place, row in enumerate(rows, start=1):
        row["stats"]["adp_ppr"] = float(place)  # the list an auction prices by
    serve_projections(fake_sleeper, rows)
    body = {"teams": 10, "auction": True, "slot": 1}
    with live_api(advice_projections="sleeper", models_dir=models_dir) as api:
        answer = api.post(SHEET, json=body)
        assert answer.status_code == 200, answer.text
        sheet = answer.json()
        auction = sheet["advice"]["advice"]["auction"]
        assert auction["budgetLeft"] == 200
        assert auction["options"][0]["price"] >= 1
        assert sheet["availability"] is None
        assert sheet["noOddsBecause"] == "auction drafts are not predicted yet"
        assert sheet["snapshot"]["context"]["platform"] == "espn"
        # Every player on the board has a price, not only the advice's best options.
        board = sheet["board"]
        assert len(board) > len(auction["options"])
        assert all(p["price"] is not None and p["price"] >= 1 for p in board)
        listed = {o["playerId"]: o for o in auction["options"]}
        for player in board:
            if player["playerId"] in listed:  # the served advice's numbers win
                assert player["price"] == listed[player["playerId"]]["price"]
                assert player["bidUpTo"] == listed[player["playerId"]]["bidUpTo"]


def test_bad_settings_are_refused(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper") as api:
        assert api.post(SHEET, json={"teams": 8, "slot": 9}).status_code == 422
        assert api.post(SHEET, json={"teams": 40, "slot": 1}).status_code == 422
        assert api.post(SHEET, json={"teams": 8, "slot": 1, "lineup": "3qb"}).status_code == 422
        assert api.post(SHEET, json={"teams": 8, "slot": 1, "extra": 1}).status_code == 422


def test_without_advice_set_up_the_sheet_says_so(fake_sleeper: FakeSleeperAPI) -> None:
    with live_api() as api:
        answer = api.post(SHEET, json={"teams": 8, "slot": 1})
        assert answer.status_code == 503
        assert answer.json()["detail"] == "pick advice is not set up on this server"


def test_the_sheet_needs_the_token(fake_sleeper: FakeSleeperAPI) -> None:
    with live_api(api_token="a" * 40) as api:
        assert api.post(SHEET, json={"teams": 8, "slot": 1}).status_code == 401


def test_a_followed_sleeper_draft_has_a_sheet_without_the_players_taken(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper") as api:
        answer = api.get(LIVE_SHEET, params={"slot": 3})
        assert answer.status_code == 200, answer.text
        sheet = answer.json()
        taken = {p["player"]["playerKey"] for p in sheet["snapshot"]["picks"]}
        assert taken
        assert all(key.startswith("sleeper:") for key in taken)  # the board's own keys
        assert all(p["playerId"].startswith("sleeper:") for p in sheet["board"])
        assert not taken & {p["playerId"] for p in sheet["board"]}
        assert sheet["noOddsBecause"] == "predictions are not set up on this server"
        assert api.get(LIVE_SHEET, params={"slot": 40}).status_code == 404


@pytest.mark.parametrize(
    ("scenario", "draft_id"),
    [("league_snake_3rr", LIVE_ID), ("league_auction", None)],
)
def test_a_keeper_leagues_sheet_leaves_out_players_kept_before_the_draft(
    fake_sleeper: FakeSleeperAPI, scenario: str, draft_id: str | None
) -> None:
    fake_sleeper.load_scenario(scenario)
    draft_id = draft_id or load_sleeper(scenario, "draft")["draft_id"]
    rows = projection_rows()
    for place, row in enumerate(rows, start=1):
        for field in ("adp_ppr", "adp_half_ppr", "adp_std"):  # the lists an auction prices by
            row["stats"][field] = float(place)
    serve_projections(fake_sleeper, rows)
    answers = fake_sleeper.responses
    draft = answers[f"/draft/{draft_id}"]
    answers[f"/draft/{draft_id}"] = draft | {"status": "pre_draft"}
    answers[f"/draft/{draft_id}/picks"] = []
    best = sorted(rows, key=lambda row: -row["stats"].get("pts_ppr", 0))[:3]
    ids = [row["player_id"] for row in best]
    path = f"/league/{draft['league_id']}/rosters"
    rosters = copy.deepcopy(answers[path])
    rosters[3]["keepers"] = ids
    answers[path] = rosters
    with live_api(advice_projections="sleeper") as api:
        answer = api.get(f"/api/v1/sleeper/drafts/{draft_id}/sheet", params={"slot": 3})
        assert answer.status_code == 200, answer.text
        sheet = answer.json()
        kept = {f"sleeper:{player_id}" for player_id in ids}
        assert {k["playerPlatformId"] for k in sheet["snapshot"]["context"]["keepers"]} == set(ids)
        assert not kept & {p["playerId"] for p in sheet["board"]}
        assert sheet["board"]


def test_a_leagues_own_lineup_sets_the_roster_rounds_and_qb_format() -> None:
    slots = {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 2, "SUPER_FLEX": 1, "K": 0, "DEF": 1}
    settings = SheetSettings.model_validate(
        {"teams": 12, "slot": 2, "slots": {**slots, "BN": 6}, "kicker": True}
    )
    context = sheet_context(settings, "2027")
    roster = context.roster.slots
    assert roster[RosterSlot.WR] == 3
    assert roster[RosterSlot.FLEX] == 2
    assert RosterSlot.K not in roster  # a slot set to 0 is not there, whatever kicker says
    assert context.settings.rounds == 1 + 2 + 3 + 1 + 2 + 1 + 1 + 6
    assert context.roster.is_superflex
    two = SheetSettings.model_validate({"teams": 12, "slot": 2, "slots": {"QB": 2, "RB": 1}})
    assert two.league("2027").lineup == "2qb"
    one = SheetSettings.model_validate({"teams": 12, "slot": 2, "slots": {"QB": 1, "RB": 1}})
    assert one.league("2027").lineup == "1qb"
    # Different lineups are different drafts.
    assert sheet_context(two, "2027").draft_id != sheet_context(one, "2027").draft_id


@pytest.mark.parametrize(
    "slots",
    [
        {"BN": 6},  # no starters
        {"QB": 11},  # too many of one
        {"QB": 5, "RB": 5, "WR": 5, "TE": 5, "K": 1},  # too many starters
        {"DL": 1, "QB": 1},  # not a slot the sheet drafts for
        {"QB": -1, "RB": 2},
    ],
)
def test_lineups_the_sheet_cant_draft_are_refused(slots: dict[str, int]) -> None:
    with pytest.raises(ValidationError, match=r"slot|greater than or equal"):
        SheetSettings.model_validate({"teams": 10, "slot": 1, "slots": slots})


def test_a_sheet_with_the_leagues_own_lineup(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper)
    body = {"teams": 10, "slot": 1, "slots": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "BN": 5}}
    with live_api(advice_projections="sleeper") as api:
        answer = api.post(SHEET, json=body)
        assert answer.status_code == 200, answer.text
        context = answer.json()["snapshot"]["context"]
        assert context["roster"]["slots"] == {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "BN": 5}
        assert context["settings"]["rounds"] == 12
        bad = api.post(SHEET, json={**body, "slots": {"DL": 2}})
        assert bad.status_code == 422


def test_a_rookie_sheet_lists_only_rookies_at_the_same_values(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    rows = projection_rows()
    for row in rows:
        row["player"]["years_exp"] = 0 if row["player_id"].endswith("3") else 4
    serve_projections(fake_sleeper, rows)
    body = {"platform": "sleeper", "teams": 12, "scoring": "ppr", "bench": 6, "slot": 5}
    with live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=100) as api:
        everyone = api.post(SHEET, json=body).json()["board"]
        rookies = api.post(SHEET, json={**body, "pool": "rookies"}).json()["board"]
    values = {p["playerId"]: p["value"] for p in everyone}
    assert rookies
    assert all(p["playerId"].endswith("3") for p in rookies)
    assert all(p["value"] == values[p["playerId"]] for p in rookies)


class _Byes:
    """A schedule that knows byes: ``None`` as one that can't be read."""

    def __init__(self, byes: dict[str, int] | None) -> None:
        self._byes = byes

    async def byes(self, season: int) -> dict[str, int] | None:
        return self._byes


def test_the_sheet_says_each_players_bye_when_the_schedule_is_known(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    serve_projections(fake_sleeper)
    body = {"platform": "sleeper", "teams": 12, "scoring": "ppr", "bench": 6, "slot": 5}
    with live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=100) as api:
        state = api.app.state  # type: ignore[attr-defined]
        state.game_lines = _Byes(None)
        answer = api.post(SHEET, json=body).json()
        assert answer["board"]
        assert all("bye" not in p for p in answer["board"])
        # The made-up projections name no clubs, so two players are given one here.
        sheet = Sheet.model_validate(answer)
        first, second, *rest = sheet.board
        first = first.model_copy(update={"nfl_team": "KC"})
        second = second.model_copy(update={"nfl_team": "BUF"})
        sheet = sheet.model_copy(update={"board": (first, second, *rest)})
        request = cast("Request", SimpleNamespace(app=api.app))
        state.game_lines = _Byes({"KC": 9})
        board = asyncio.run(_with_byes(request, sheet)).board
        assert [p.bye for p in board[:3]] == [9, None, None]
