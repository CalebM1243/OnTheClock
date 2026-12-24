"""The waiver advice is byte-for-byte what it was before the swap and player answers
were added (issue #1147): its version is frozen for the January test.

The expected answers in ``fixtures/swap/waiver_answers.json`` were written by the code
as it was on ``main`` before that change (``OTC_WRITE_WAIVER_ANSWERS=1`` writes them);
every route answer and every ``league_advice`` result on these made-up leagues must still
match them, key by key. Times that depend on the clock are left out."""

from __future__ import annotations

import dataclasses
import json
import os
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import ROUTE, _api, league  # noqa: F401
from tests.unit.test_waiver_elimination import _league as guillotine_league
from tests.unit.test_waiver_elimination import _player as back
from tests.unit.test_waiver_elimination import _snapshot, _team
from tests.unit.test_waiver_elimination_sleeper import LEAGUE as CHOP_LEAGUE
from tests.unit.test_waiver_elimination_sleeper import live  # noqa: F401

GOLDEN = Path(__file__).parent.parent / "fixtures" / "swap" / "waiver_answers.json"
READ_AT = datetime(2026, 12, 22, tzinfo=UTC)
CLOCK = {"projectionsAt", "trendingAt", "linesAt", "lookAgain", "injuriesAt", "updatedAt"}
CLOCK |= {"newsWindow", "refreshSeconds"}


def _plain(value: Any) -> Any:
    """``value`` as JSON-able data, a dataclass or enum included."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, frozenset | set):
        return sorted(_plain(v) for v in value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _without_clock(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_clock(v) for k, v in value.items() if k not in CLOCK}
    if isinstance(value, list):
        return [_without_clock(v) for v in value]
    return value


def _espn() -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["guillotine, alive"] = league_advice(guillotine_league(8, [4]), READ_AT)
    out["guillotine, out"] = league_advice(guillotine_league(9, [4]), READ_AT)
    ordinary = guillotine_league(8, [4]).model_copy(
        update={"league_type": 0, "scoring_type": "H2H_POINTS"}
    )
    out["head to head"] = league_advice(ordinary, READ_AT)
    unknown_money = guillotine_league(8, [4])
    teams = [
        t.model_copy(update={"faab_spent": None}) if t.id == 8 else t for t in unknown_money.teams
    ]
    out["guillotine, money unknown"] = league_advice(
        unknown_money.model_copy(update={"teams": teams, "faab_spent": 0}), READ_AT
    )
    players = [back(i, float(10 + i)) for i in range(1, 9)]
    full = _snapshot(
        [_team(8, players=[1, 2, 3, 4, 5]), _team(3, players=[6]), _team(5, players=[])],
        players=players,
        leagueType=0,
        scoringType="H2H_POINTS",
        lineupSlotCounts={"0": 1, "2": 2, "4": 2, "20": 2},
    )
    out["head to head, full roster"] = league_advice(full, READ_AT)
    corrected = {str(i): 7.0 for i in range(1, 9)}
    out["head to head, corrected"] = league_advice(full, READ_AT, corrected=corrected)
    assert isinstance(full, EspnWaiverSnapshot)
    return {name: _plain(advice) for name, advice in out.items()}


def _sleeper(api: Any, league_id: str, user: str) -> Any:
    response = api.get(f"/api/v1/sleeper/leagues/{league_id}/waivers", params={"user": user})
    assert response.status_code == 200, response.text
    return _without_clock(response.json())


def test_existing_waiver_advice_is_byte_for_byte_unchanged(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    found: dict[str, Any] = {"espn": _espn()}
    with _api() as api:
        found["sleeper"] = {"faab league": _sleeper(api, "1180000000000000555", "me_user")}
        rosters = league.responses["/league/1180000000000000555/rosters"]
        rosters[0]["players"] = ["q1", "r1", "r2", "w1"]  # a spot open
        found["sleeper"]["open spot"] = _sleeper(api, "1180000000000000555", "me_user")
    _check(found)


def test_existing_waiver_advice_is_unchanged_in_a_chopped_league(
    live: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _api() as api:
        found = {
            "chop, alive": _sleeper(api, CHOP_LEAGUE, "me_user"),
            "chop, out": _sleeper(api, CHOP_LEAGUE, "gone"),
        }
    _check({"sleeper chop": found})


_pending: dict[str, Any] = {}


def _check(found: dict[str, Any]) -> None:
    merged = _pending | found
    _pending.clear()
    _pending.update(merged)
    if os.environ.get("OTC_WRITE_WAIVER_ANSWERS"):
        GOLDEN.write_text(json.dumps(merged, indent=1, sort_keys=True) + "\n")
        return
    golden = json.loads(GOLDEN.read_text())
    for key, answers in found.items():
        assert json.loads(json.dumps(answers, sort_keys=True)) == golden[key], key


def test_the_expected_answers_cover_every_scenario() -> None:
    golden = json.loads(GOLDEN.read_text())
    assert set(golden) == {"espn", "sleeper", "sleeper chop"}
    assert len(golden["espn"]) == 6
    assert any(a["moves"] for a in golden["espn"].values())
    assert any(a["moves"] for a in golden["sleeper"].values())
