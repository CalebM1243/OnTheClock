"""The scouting report of a Yahoo league (issue #1398): the same past drafts on Yahoo and
on Sleeper give the same report, and nobody is named or followed who shouldn't be."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.privacy import ExclusionList, OptedOut
from ontheclock.scouting.service import OFF, UNREADABLE, YAHOO_NOTES
from tests.sleeper_live import fake_leagues as twin
from tests.unit.test_yahoo_season_pages import MANAGERS_ONLY, World
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUES, YAHOO_IDS, FakeYahoo

SEASONS = {"2025": ("461.l.77", "20250000"), "2024": ("449.l.66", "20240000")}
"""The league's two earlier seasons: its key on Yahoo and its id on Sleeper."""
ROUNDS = len(twin.STARTING + twin.BENCH)


def _manager(team: int, season: str) -> int:
    """Who had team ``team`` (from 1) then: the teams change hands every year."""
    return (team - 1 + 2026 - int(season)) % twin.TEAMS + 1


def _drafted(season: str) -> list[dict[str, Any]]:
    """The picks in Sleeper's shape. Manager 3 takes a kicker third, the others last."""
    out = []
    order: dict[int, list[str]] = {}
    for team in range(1, twin.TEAMS + 1):
        roster = sorted(twin.roster_of(team - 1), key=lambda p: p.startswith("k"))
        if _manager(team, season) == 3:
            roster.insert(2, roster.pop())
        order[team] = roster
    for n in range(twin.TEAMS * ROUNDS):
        round_, index = divmod(n, twin.TEAMS)
        team = 1 + (index if round_ % 2 == 0 else twin.TEAMS - 1 - index)
        player = order[team][round_]
        position, nfl, _ = twin.PLAYERS[player]
        out.append(
            {
                "draft_id": f"77{SEASONS[season][1]}",
                "pick_no": n + 1,
                "round": round_ + 1,
                "draft_slot": team,
                "roster_id": team,
                "picked_by": twin.user_id(_manager(team, season)),
                "player_id": player,
                "metadata": {"last_name": player, "position": position, "team": nfl},
            }
        )
    return out


def _sleeper_past(usual: Callable[[str], Any], path: str) -> Any:
    found = usual(path)
    if path == f"/league/{twin.LEAGUES[0]}":
        return {**found, "previous_league_id": SEASONS["2025"][1]}
    for season, (_, league_id) in SEASONS.items():
        before = SEASONS["2024"][1] if season == "2025" else None
        order = {twin.user_id(_manager(t, season)): t for t in range(1, twin.TEAMS + 1)}
        draft = {**twin.draft(league_id), "season": season, "draft_order": order}
        answers = {
            f"/league/{league_id}": {
                **twin.league(league_id), "season": season, "status": "complete",
                "previous_league_id": before,
            },
            f"/league/{league_id}/drafts": [draft],
            f"/draft/77{league_id}": draft,
            f"/draft/77{league_id}/picks": _drafted(season),
        }  # fmt: skip
        if path in answers:
            return answers[path]
    return found


@dataclass
class PastYahoo(FakeYahoo):
    """A Yahoo league that has been going for three seasons."""

    hidden: set[int] = field(default_factory=set)
    """Managers whose Yahoo account isn't told, in any season."""
    renewed: bool = True
    refused: dict[str, httpx.Response] = field(default_factory=dict)
    """What Yahoo says to any question about a league, by its key."""

    def __post_init__(self) -> None:
        super().__init__()

    def handle(self, request: httpx.Request) -> httpx.Response:
        for key, said in self.refused.items():
            if f"/league/{key}/" in request.url.path:
                self.calls.append(key)
                return said
        return super().handle(request)

    def answer(self, path: str) -> dict[str, Any] | None:
        found = re.fullmatch(r"/league/(\d+\.l\.\d+)/(.+)", path)
        season = next((s for s, (k, _) in SEASONS.items() if found and k == found[1]), None)
        if found is None or season is None:
            made = super().answer(path)
            if made is not None and found is not None and found[1] == LEAGUES[0]:
                made["league"][0]["renew"] = "461_77" if self.renewed else ""
            told: dict[str, Any] | None = self._without_hidden(made)
            return told
        key, rest = found[1], found[2]
        game = key.split(".")[0]
        head = {
            **fake_yahoo.league_head(key), "season": season, "is_finished": 1,
            "renew": "449_66" if season == "2025" else "",
        }  # fmt: skip
        part: dict[str, Any] | None = None
        if rest == "settings":
            part = {"settings": fake_yahoo.settings(key)}
        elif rest == "standings":
            teams = [
                [self._team(key, team, _manager(team, season)), {"team_standings": {}}]
                for team in range(1, twin.TEAMS + 1)
            ]
            part = {"standings": [{"teams": fake_yahoo._numbered("team", teams)}]}
        elif rest == "draftresults":
            results = [
                {
                    "pick": p["pick_no"],
                    "round": p["round"],
                    "team_key": f"{key}.t.{p['roster_id']}",
                    "player_key": f"{game}.p.{YAHOO_IDS[p['player_id']]}",
                }
                for p in _drafted(season)
            ]
            part = {"draft_results": fake_yahoo._numbered("draft_result", results)}
        elif rest.startswith("players;player_keys="):
            numbers = {f"{game}.p.{n}": player for player, n in YAHOO_IDS.items()}
            asked = rest.split("=", 1)[1].split(",")
            heads = [[fake_yahoo.player_head(numbers[k])] for k in asked]
            part = {"players": fake_yahoo._numbered("player", heads)}
        past: dict[str, Any] = self._without_hidden({"league": [head, part]})
        return None if part is None else past

    @staticmethod
    def _team(key: str, team: int, manager: int) -> list[Any]:
        """The team under whoever had it: the head of the manager's present team."""
        head = [part for part in fake_yahoo.team_head(key, manager - 1) if part]
        numbered = {"team_key": f"{key}.t.{team}", "team_id": str(team)}
        return [{name: numbered.get(name, value) for name, value in part.items()} for part in head]

    def _without_hidden(self, node: Any) -> Any:
        if isinstance(node, list):
            return [self._without_hidden(part) for part in node]
        if not isinstance(node, dict):
            return node
        if node.get("guid") in {f"ZZPRIVATEGUID{n}" for n in self.hidden}:
            return {**node, "guid": "--", "nickname": "--hidden--"}
        return {name: self._without_hidden(part) for name, part in node.items()}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def world(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    usual = twin.answer
    monkeypatch.setattr(twin, "answer", lambda path: _sleeper_past(usual, path))
    account, key = make_account(folder, "jake")
    _, other = make_account(folder, "sam")
    yahoo = PastYahoo()
    using = settings(
        folder, profile_exclusions_file=folder / "exclusions", profile_salt_file=folder / "salt"
    )
    with made_up_world(yahoo, using) as (app, api):
        connect(api, key)
        yahoo.calls.clear()
        yield World(yahoo, app, api, key, account, other)


def _yahoo(world: World) -> PastYahoo:
    assert isinstance(world.yahoo, PastYahoo)
    return world.yahoo


def _report(world: World) -> Any:
    answer = world.get(0, "scouting")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _mates(report: Any) -> dict[str, Any]:
    return {m["teamName"]: m for m in report["leaguemates"]}


def _start_afresh(world: World) -> None:
    """Nothing kept, as after half an hour."""
    world.app.state.yahoo_accounts._people.clear()


# ----------------------------------------------------------------------- the same report


def test_the_same_drafts_on_yahoo_and_on_sleeper_give_the_same_report(world: World) -> None:
    ours, theirs = _report(world), world.sleeper(0, "scouting").json()
    assert ours["seasonsRead"] == theirs["seasonsRead"] == ["2026", "2025", "2024"]
    assert ours["teams"] == theirs["teams"] == twin.TEAMS
    # The made-up Sleeper league has last names only for its older seasons.
    for report in (ours, theirs):
        for mate in report["leaguemates"]:
            for taken in mate["pastFirsts"]:
                taken["name"] = taken["name"].removeprefix("Zzsecret ")
    assert ours["leaguemates"] == theirs["leaguemates"]
    assert (ours["platform"], ours["earlyRounds"]) == ("yahoo", 0)
    assert set(YAHOO_NOTES) <= set(ours["notes"])


def test_a_habit_follows_the_manager_not_the_team(world: World) -> None:
    mates = _mates(_report(world))
    assert all(m["seasons"] == 3 for m in mates.values())
    kicker = {name: h for name, m in mates.items() for h in m["habits"] if h["key"] == "first_k"}
    # This season he took his kicker when everybody did, so his average is the lowest.
    assert min(kicker, key=lambda name: kicker[name]["value"]) == "Zzsecret Team 3"
    assert "earlier than the league" in kicker["Zzsecret Team 3"]["text"]


def test_a_league_with_one_season_says_so(world: World) -> None:
    _yahoo(world).renewed = False
    report = _report(world)
    assert report["seasonsRead"] == ["2026"]
    assert {m["confidenceText"] for m in report["leaguemates"]} == {"1 season: low confidence"}


def test_before_its_first_draft_a_league_has_teams_and_no_habits(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _yahoo(world).renewed = False
    head = fake_yahoo.league_head
    monkeypatch.setattr(
        fake_yahoo, "league_head", lambda key: {**head(key), "draft_status": "predraft"}
    )
    report = _report(world)
    assert report["seasonsRead"] == []
    assert {m["seasons"] for m in report["leaguemates"]} == {0}
    assert {m["teamSlot"] for m in report["leaguemates"]} == {None}
    assert len(_mates(report)) == twin.TEAMS


# ---------------------------------------------------------------------- what may be seen


def test_no_manager_is_named_in_the_answer_or_the_log(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    text = world.get(0, "scouting").text
    marks = [
        twin.user_id(n) for n in range(1, twin.TEAMS + 1)
    ] + [key for key, _ in SEASONS.values()]  # fmt: skip
    for said in (text, caplog.text):
        assert not MANAGERS_ONLY.search(said)
        assert not [m for m in marks if m in said]
    person = world.app.state.yahoo_accounts.person(world.account)
    owners = {t["owner_id"] for t in _rosters(world, person)}
    assert not [o for o in owners if o != "me" and o in text + caplog.text]
    assert world.yahoo.methods == {"GET"}


def _rosters(world: World, person: Any) -> list[dict[str, Any]]:
    del world
    import asyncio

    found: list[dict[str, Any]] = asyncio.run(
        person.client._get_json(f"/league/{fake_yahoo.LEAGUE_IDS[0]}/rosters")
    )
    return found


def test_two_hidden_managers_are_never_taken_for_one(world: World) -> None:
    """Yahoo gives no account for them, so nothing says who had their team before."""
    _yahoo(world).hidden = {4, 5}
    mates = _mates(_report(world))
    assert (mates["Zzsecret Team 4"]["seasons"], mates["Zzsecret Team 5"]["seasons"]) == (1, 1)
    assert mates["Zzsecret Team 6"]["seasons"] == 3


def _ask_out(folder: Path, guid: str) -> None:
    exclusions = ExclusionList.load(folder / "exclusions", salt_file=folder / "salt")
    exclusions.add(guid)
    exclusions.save(folder / "exclusions")


def test_someone_who_asked_not_to_be_profiled_is_left_out(world: World, folder: Path) -> None:
    _ask_out(folder, "ZZPRIVATEGUID3")
    mates = _mates(_report(world))
    assert "Zzsecret Team 3" not in mates
    assert len(mates) == twin.TEAMS - 1
    # Nor do his picks count for the others: without him everybody's kicker comes last.
    kickers = [h for m in mates.values() for h in m["habits"] if h["key"] == "first_k"]
    assert {h["league"] for h in kickers} == {kickers[0]["value"]}


def test_a_list_that_cant_be_read_shows_nobody(world: World, folder: Path) -> None:
    (folder / "exclusions").write_text("junk\n")
    report = _report(world)
    assert report["leaguemates"] == []
    assert report["notes"] == [UNREADABLE]


def test_without_a_list_no_past_draft_is_read(tmp_path: Path) -> None:
    _, key = make_account(tmp_path, "jake")
    yahoo = PastYahoo()
    with made_up_world(yahoo, settings(tmp_path)) as (_, api):
        connect(api, key)
        path = f"{YAHOO}/leagues/{fake_yahoo.LEAGUE_IDS[0]}/scouting"
        report = api.get(path, headers=bearer(key)).json()
    assert report["notes"] == [OFF]
    assert len(report["leaguemates"]) == twin.TEAMS
    assert not [c for c in yahoo.calls if "draftresults" in c or "461" in c]


# --------------------------------------------------------------------- keeping and faults


def test_the_report_is_kept_for_its_reader_and_goes_with_the_connection(world: World) -> None:
    _report(world)
    asked = len(world.yahoo.calls)
    assert asked == len(set(world.yahoo.calls))
    assert asked < 25  # three seasons
    _report(world)
    assert len(world.yahoo.calls) == asked
    path = f"{YAHOO}/leagues/{fake_yahoo.LEAGUE_IDS[0]}/scouting"
    assert world.api.get(path, headers=bearer(world.other)).status_code == 424
    person = world.app.state.yahoo_accounts.person(world.account)
    assert person.services["scouting"]._kept
    assert world.api.delete(f"{YAHOO}/account", headers=bearer(world.key)).status_code == 200
    assert world.get(0, "scouting").status_code == 424
    again = world.app.state.yahoo_accounts.person(world.account)
    assert "scouting" not in again.services


def test_a_season_the_person_was_not_in_is_noted(world: World) -> None:
    _yahoo(world).refused = {"449.l.66": fake_yahoo.not_in_this_league()}
    report = _report(world)
    assert report["seasonsRead"] == ["2026", "2025"]
    assert "an earlier season of this league could not be found" in report["notes"]


def test_when_yahoo_is_down_no_half_report_is_kept(world: World) -> None:
    _yahoo(world).refused = {"461.l.77": httpx.Response(503, json={})}
    assert world.get(0, "scouting").status_code == 503
    _yahoo(world).refused = {}
    world.app.state.yahoo_accounts._api._paused_until = float("-inf")
    assert _report(world)["seasonsRead"] == ["2026", "2025", "2024"]


def test_with_the_feature_off_there_is_no_report(tmp_path: Path) -> None:
    _, key = make_account(tmp_path, "jake")
    with made_up_world(FakeYahoo(), settings(tmp_path, features="")) as (_, api):
        path = f"{YAHOO}/leagues/{fake_yahoo.LEAGUE_IDS[0]}/scouting"
        assert api.get(path, headers=bearer(key)).status_code == 404


def test_the_list_of_people_is_looked_at_again_every_minute(tmp_path: Path) -> None:
    now = [0.0]
    asked = OptedOut(tmp_path / "exclusions", tmp_path / "salt", lambda: now[0])
    assert not asked("someone")
    _ask_out(tmp_path, "someone")
    assert not asked("someone")
    now[0] = 61.0
    assert asked("someone")
    assert not asked("someone else")
    (tmp_path / "exclusions").write_text("junk\n")
    now[0] = 122.0
    assert asked("someone else")  # can't tell: as if everybody had asked
    assert OptedOut(None, None)("anybody")
