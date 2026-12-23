"""A real Sleeper mock draft replayed through the whole live path.

The fixtures ``mock_real_10x15`` and ``mock_real_10x15_slot9`` are mock drafts
recorded on Sleeper (10 teams, 15 rounds, standard scoring, the person drafting from
slot 3 and from slot 9), with every account id replaced. Sleeper lists a mock's
starting slots and no bench, and its CPU picks have no ``picked_by``: the shape that
once made the advice take six quarterbacks.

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

POLLING = PollingConfig(picks_seconds=0.05, draft_seconds=0.2, idle_seconds=0.05)
ADP_KEY = "adp_std"
SCENARIOS = ("mock_real_10x15", "mock_real_10x15_slot9")


@dataclass(frozen=True)
class Mock:
    """One recorded mock: its draft, picks and projections."""

    scenario: str

    @property
    def draft(self) -> dict[str, Any]:
        draft: dict[str, Any] = load_sleeper(self.scenario, "draft")
        return draft

    @property
    def draft_id(self) -> str:
        return str(self.draft["draft_id"])

    @property
    def picks_path(self) -> str:
        return f"/draft/{self.draft_id}/picks"

    @property
    def slot(self) -> int:
        return int(next(iter(self.draft["draft_order"].values())))

    @property
    def teams(self) -> int:
        return int(self.draft["settings"]["teams"])

    @property
    def rounds(self) -> int:
        return int(self.draft["settings"]["rounds"])

    def projection_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = json.loads(
            (SLEEPER_FIXTURES / self.scenario / "projections_2026.json").read_text()
        )
        return rows

    def slot_of(self, pick_no: int) -> int:
        round_no, index = (pick_no - 1) // self.teams + 1, (pick_no - 1) % self.teams
        return index + 1 if round_no % 2 == 1 else self.teams - index


@dataclass
class Replay:
    mock: Mock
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
        self.fake.responses[self.mock.picks_path] = list(self.made)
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
            "draft_id": self.mock.draft_id,
            "pick_no": pick_no,
            "round": (pick_no - 1) // self.mock.teams + 1,
            "draft_slot": self.mock.slot_of(pick_no),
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
        asked = self.api.get(
            f"/api/v1/sleeper/drafts/{self.mock.draft_id}/advice",
            params={"slot": self.mock.slot, "top": 3},
        )
        assert asked.status_code == 200, asked.text
        polled = asked.json()["advice"]
        assert polled["engineVersion"] == version
        order = polled["advice"]["orderedBy"]
        if order == fresh["advice"]["advice"]["orderedBy"]:
            assert polled["advice"]["options"][0]["playerId"] == best["playerId"]
        else:  # the whole-draft planner's order came in between the two
            assert order == "planner"
        self.turns.append(Turn(pick_no, first_at, fresh_at, best["playerId"], best["position"]))
        return player_id


@pytest.fixture(autouse=True)
def in_the_off_season(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the mock was drafted: the 2026 season over, 2027 not projected yet."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture(params=SCENARIOS)
def mock(request: pytest.FixtureRequest) -> Mock:
    return Mock(request.param)


@pytest.fixture
def replay_api(mock: Mock, fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    # The draft with no picks yet, and projections: none for the draft's own season
    # (a 2027 mock drafted in December 2026), Sleeper's 2026 ones to stand in.
    fake_sleeper.responses[f"/draft/{mock.draft_id}"] = mock.draft
    fake_sleeper.responses[mock.picks_path] = []
    fake_sleeper.responses[f"/draft/{mock.draft_id}/traded_picks"] = []
    rows = mock.projection_rows()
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
    mock: Mock, replay_api: TestClient, fake_sleeper: FakeSleeperAPI, turn_log: list[Turn]
) -> None:
    teams, rounds = mock.teams, mock.rounds
    real = load_sleeper(mock.scenario, "picks")
    assert len(real) == teams * rounds
    names = {row["player_id"]: row for row in mock.projection_rows()}
    for pick in real:  # every real pick has its player in the projections slice
        assert pick["player_id"] in names
    (user,) = mock.draft["draft_order"]
    channel = f"/api/v1/sleeper/drafts/{mock.draft_id}/channel"
    with replay_api.websocket_connect(channel) as socket:
        socket.send_json({"slot": mock.slot, "top": 3, "advice": True, "adviceTop": 3})
        replay = Replay(mock, socket, replay_api, real, fake_sleeper, names, turns=turn_log)
        board = receive(socket, lambda m: m["type"] == "live", time.monotonic() + 30, "board")
        for pick_no in range(1, teams * rounds + 1):
            if mock.slot_of(pick_no) == mock.slot:
                taking = replay.our_turn(board)
                board = replay.make(replay.pick(pick_no, taking, picked_by=user))
            else:
                board = replay.make(replay.opponent(pick_no))
        assert board["snapshot"]["picksMade"] == teams * rounds

    assert len(replay.turns) == rounds
    league = League(teams=teams, lineup="1qb", scoring="std", bench=5, flex=2, as_mock=True)
    assert league.rounds == rounds
    found = verdict(league, mock.slot, replay.turns, teams)
    print(mock.scenario, "turns", summary(replay.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, summary(replay.turns))
