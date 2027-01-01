"""Whom each ESPN leaguemate will probably take in rounds 1 and 2, from the copy of the
league the extension sent for practice (#2336)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from ontheclock.scouting.service import ESPN_EARLY, ESPN_KEEPERS
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import PICK_ORDER, TEAM_IDS
from tests.unit.test_api_practice import espn_snapshot
from tests.unit.test_scouting_espn import LEAGUE, PATH, api, models_dir, snapshot

__all__ = ["models_dir"]

SENT = f"/api/v1/espn/leagues/{LEAGUE}/practice"
TEAMS = len(TEAM_IDS)


def read(client: TestClient, copy: dict[str, Any] | None) -> dict[str, Any]:
    assert client.post(PATH, json=snapshot("2025")).status_code == 200
    if copy is not None:
        assert client.post(SENT, json=copy).status_code == 200
    answer = client.get(PATH)
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def test_each_team_has_its_likely_picks_at_its_own_spot(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = read(client, espn_snapshot())
    assert report["earlyRounds"] == 2
    assert ESPN_EARLY not in report["notes"]
    mates = report["leaguemates"]
    assert [m["teamSlot"] for m in mates] == list(range(1, TEAMS + 1))
    for slot, team in enumerate(PICK_ORDER, start=1):
        (mate,) = [m for m in mates if m["managerId"] == str(team)]
        assert mate["teamSlot"] == slot
        assert [p["pickNo"] for p in mate["earlyPicks"]] == [slot, 2 * TEAMS + 1 - slot]
        assert all(p["likely"] for p in mate["earlyPicks"])


def test_without_an_order_round_one_is_told_by_pick(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = read(client, espn_snapshot(pick_order=[]))
    assert report["earlyRounds"] == 1
    assert [p["pickNo"] for p in report["openPicks"]] == list(range(1, TEAMS + 1))
    assert not any(m["earlyPicks"] for m in report["leaguemates"])


def test_without_a_copy_of_the_league_it_says_what_to_do(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = read(client, None)
    assert report["earlyRounds"] == 0
    assert ESPN_EARLY in report["notes"]


def test_a_new_order_replaces_the_likely_picks(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        first = read(client, espn_snapshot())
        assert client.post(SENT, json=espn_snapshot(pick_order=PICK_ORDER[::-1])).status_code == 200
        second = client.get(PATH).json()
    top = first["leaguemates"][0]["managerId"]
    assert top == str(PICK_ORDER[0])
    assert second["leaguemates"][0]["managerId"] == str(PICK_ORDER[-1])


def test_an_auction_and_a_finished_draft_say_why_there_are_none(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    auction = espn_snapshot()
    auction["league"]["settings"]["draftSettings"]["type"] = "AUCTION"
    done = espn_snapshot()
    done["league"]["draftDetail"] = {"drafted": True}
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        for copy, says in ((auction, "Auction drafts"), (done, "Next season's draft")):
            report = read(client, copy)
            assert report["earlyRounds"] == 0
            assert any(says in note for note in report["notes"]), report["notes"]


def test_a_keeper_league_has_none_and_says_why(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    keeper = espn_snapshot()
    keeper["league"]["settings"]["draftSettings"]["keeperCount"] = 2
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = read(client, keeper)
    assert report["earlyRounds"] == 0
    assert ESPN_KEEPERS in report["notes"]
