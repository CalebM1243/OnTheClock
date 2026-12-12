"""A real Sleeper mock draft replayed through the whole live path.

The fixture ``mock_real_10x15`` is a mock draft recorded on Sleeper (10 teams, 15
rounds, standard scoring, the person drafting from slot 3), with every account id
replaced. Sleeper lists a mock's starting slots and no bench, and its CPU picks have no
``picked_by``: the shape that once made the advice take six quarterbacks.

The draft is served pick by pick through the fake Sleeper API to the real app: the
shared feed, the websocket channel, the pick predictions and the advice, each as the
server runs them. Wherever it is the person's turn, the test takes the advice's first
option (the other teams take their real pick, or the best player left by ADP when the
advice took that one first). Checked at every one of those turns:

* advice for the board arrives on the channel within a time budget of the board
  arriving, and advice on that board's own odds soon after;
* ``/advice`` gives the same first option;
* the first option is still on the board.

And at the end, the team the advice drafted passes the sanity checker's absurd-roster
checks (``ontheclock.sanity.checks``).

Projections are a slice of Sleeper's real 2026 season projections (the ones the server
stands in with for a 2027 mock drafted in the 2026 off-season), cut to the players
anyone would draft and to the two numbers used. The pick model is a small made-up one
over ADP from the same projections (``tests/replay_helpers.py``). The ESPN replay is
``test_replay_real_espn_mock.py``.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from ontheclock.adapters.sleeper import PollingConfig
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sanity.leagues import League
from ontheclock.sessions import advice as advice_module
from tests.conftest import SLEEPER_FIXTURES, FakeSleeperAPI, load_sleeper
from tests.replay_helpers import (
    Turn,
    advised_for_turn,
    by_adp,
    receive,
    serve_projections,
    summary,
    verdict,
    write_models,
)

SCENARIO = "mock_real_10x15"
DRAFT = load_sleeper(SCENARIO, "draft")
DRAFT_ID: str = DRAFT["draft_id"]
PICKS_PATH = f"/draft/{DRAFT_ID}/picks"
CHANNEL = f"/api/v1/sleeper/drafts/{DRAFT_ID}/channel"
ADVICE = f"/api/v1/sleeper/drafts/{DRAFT_ID}/advice"
SLOT: int = next(iter(DRAFT["draft_order"].values()))
TEAMS: int = DRAFT["settings"]["teams"]
ROUNDS: int = DRAFT["settings"]["rounds"]
POLLING = PollingConfig(picks_seconds=0.05, draft_seconds=0.2, idle_seconds=0.05)
ADP_KEY = "adp_std"


def projection_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads(
        (SLEEPER_FIXTURES / SCENARIO / "projections_2026.json").read_text()
    )
    return rows


def slot_of(pick_no: int) -> int:
    round_no, index = (pick_no - 1) // TEAMS + 1, (pick_no - 1) % TEAMS
    return index + 1 if round_no % 2 == 1 else TEAMS - index


@dataclass
class Replay:
    socket: WebSocketTestSession
    api: TestClient
    real: list[dict[str, Any]]
    fake: FakeSleeperAPI
    names: dict[str, dict[str, Any]]
    made: list[dict[str, Any]] = field(default_factory=list)
    taken: set[str] = field(default_factory=set)
    turns: list[Turn] = field(default_factory=list)
    served_at: float = 0.0
    """When the last pick was served: what the person waits from."""

    def make(self, pick: dict[str, Any]) -> dict[str, Any]:
        """Serve one more pick and wait for the board that shows it."""
        self.made.append(pick)
        self.taken.add(pick["player_id"])
        self.fake.responses[PICKS_PATH] = list(self.made)
        self.served_at = time.monotonic()
        self.socket.send_text('{"kind":"pickSeen"}')  # as the draft page would say
        return receive(
            self.socket,
            lambda m: m["type"] == "live" and m["snapshot"]["picksMade"] == len(self.made),
            time.monotonic() + 30,
            f"the board after pick {len(self.made)}",
        )

    def opponent(self, pick_no: int) -> dict[str, Any]:
        real = self.real[pick_no - 1]
        if real["player_id"] not in self.taken:
            return real
        # The advice took this team's real pick earlier: the best player left by ADP.
        rows = by_adp(list(self.names.values()), ADP_KEY)
        player_id = next(r["player_id"] for r in rows if r["player_id"] not in self.taken)
        return self.pick(pick_no, player_id, picked_by="")

    def pick(self, pick_no: int, player_id: str, *, picked_by: str) -> dict[str, Any]:
        row = self.names[player_id]
        return {
            "draft_id": DRAFT_ID,
            "pick_no": pick_no,
            "round": (pick_no - 1) // TEAMS + 1,
            "draft_slot": slot_of(pick_no),
            "roster_id": None,
            "picked_by": picked_by,
            "player_id": player_id,
            "is_keeper": None,
            "metadata": {
                "first_name": row["player"]["first_name"],
                "last_name": row["player"]["last_name"],
                "position": row["player"]["position"],
                "team": row["player"]["team"] or "",
                "player_id": player_id,
            },
        }

    def our_turn(self, board: dict[str, Any]) -> str:
        """Advice for the board on which it is our turn, timed from when the pick before
        it was served (Sleeper had it). Returns the Sleeper id of its first option."""
        version, pick_no = board["snapshot"]["version"], len(self.made) + 1
        fresh, first_at, fresh_at = advised_for_turn(self.socket, version, self.served_at, pick_no)
        options = fresh["advice"]["advice"]["options"]
        assert options, f"no options at pick {pick_no}"
        best = options[0]
        assert best["playerId"].startswith("sleeper:")
        player_id: str = best["playerId"].removeprefix("sleeper:")
        assert player_id not in self.taken
        asked = self.api.get(ADVICE, params={"slot": SLOT, "top": 3})
        assert asked.status_code == 200, asked.text
        polled = asked.json()["advice"]
        assert polled["engineVersion"] == version
        assert polled["advice"]["options"][0]["playerId"] == best["playerId"]
        self.turns.append(Turn(pick_no, first_at, fresh_at, best["playerId"], best["position"]))
        return player_id


@pytest.fixture(autouse=True)
def in_the_off_season(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the mock was drafted: the 2026 season over, 2027 not projected yet."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    # The draft with no picks yet, and projections: none for the draft's own season
    # (a 2027 mock drafted in December 2026), Sleeper's 2026 ones to stand in.
    fake_sleeper.responses[f"/draft/{DRAFT_ID}"] = DRAFT
    fake_sleeper.responses[PICKS_PATH] = []
    fake_sleeper.responses[f"/draft/{DRAFT_ID}/traded_picks"] = []
    rows = projection_rows()
    serve_projections(fake_sleeper, {"2026": rows})
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        models_dir=write_models(tmp_path / "models", rows, adp_key=ADP_KEY, season="2027"),
        prediction_workers=1,  # as on Railway's free plan
    )
    with TestClient(create_app(settings, polling=POLLING)) as api:
        yield api


@pytest.mark.replay
@pytest.mark.timeout(240)
def test_a_real_mock_draft_gets_sane_advice_in_time_at_every_turn(
    replay_api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    real = load_sleeper(SCENARIO, "picks")
    assert len(real) == TEAMS * ROUNDS
    names = {row["player_id"]: row for row in projection_rows()}
    for pick in real:  # every real pick has its player in the projections slice
        assert pick["player_id"] in names
    (user,) = DRAFT["draft_order"]
    with replay_api.websocket_connect(CHANNEL) as socket:
        socket.send_json({"slot": SLOT, "top": 3, "advice": True, "adviceTop": 3})
        replay = Replay(socket, replay_api, real, fake_sleeper, names)
        board = receive(socket, lambda m: m["type"] == "live", time.monotonic() + 30, "board")
        for pick_no in range(1, TEAMS * ROUNDS + 1):
            if slot_of(pick_no) == SLOT:
                taking = replay.our_turn(board)
                board = replay.make(replay.pick(pick_no, taking, picked_by=user))
            else:
                board = replay.make(replay.opponent(pick_no))
        assert board["snapshot"]["picksMade"] == TEAMS * ROUNDS

    assert len(replay.turns) == ROUNDS
    league = League(teams=TEAMS, lineup="1qb", scoring="std", bench=5, flex=2, as_mock=True)
    assert league.rounds == ROUNDS
    found = verdict(league, SLOT, replay.turns, TEAMS)
    print("turns", summary(replay.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, summary(replay.turns))
