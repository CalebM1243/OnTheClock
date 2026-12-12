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
(the trained models stay off the repository) over ADP from the same projections.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from ontheclock.adapters.sleeper import PollingConfig
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.main import create_app
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, save_model
from ontheclock.sanity.checks import judge
from ontheclock.sanity.leagues import League
from ontheclock.sanity.simulate import SeatResult
from ontheclock.sessions import advice as advice_module
from tests.conftest import SLEEPER_FIXTURES, FakeSleeperAPI, load_sleeper

SCENARIO = "mock_real_10x15"
DRAFT = load_sleeper(SCENARIO, "draft")
DRAFT_ID: str = DRAFT["draft_id"]
PICKS_PATH = f"/draft/{DRAFT_ID}/picks"
CHANNEL = f"/api/v1/sleeper/drafts/{DRAFT_ID}/channel"
ADVICE = f"/api/v1/sleeper/drafts/{DRAFT_ID}/advice"
PROJECTIONS_URL = "https://api.sleeper.com/projections/nfl/"
SLOT: int = next(iter(DRAFT["draft_order"].values()))
TEAMS: int = DRAFT["settings"]["teams"]
ROUNDS: int = DRAFT["settings"]["rounds"]
POLLING = PollingConfig(picks_seconds=0.05, draft_seconds=0.2, idle_seconds=0.05)

FIRST_ADVICE_SECONDS = float(os.environ.get("OTC_REPLAY_FIRST_ADVICE_SECONDS", "6"))
"""From the pick before the turn reaching (the fake) Sleeper to advice for the turn on
the channel. Loose here, for a machine busy with other tests; the CI job that runs this
alone on one CPU (as the server runs on Railway) sets a tight one."""
FRESH_ADVICE_SECONDS = float(os.environ.get("OTC_REPLAY_FRESH_ADVICE_SECONDS", "12"))
"""The same, to advice on that board's own pick odds. (On one CPU this once took ~6 s:
the channel waited for its five-second tick to use odds that came in while the first
advice was worked out.)"""


def projection_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads(
        (SLEEPER_FIXTURES / SCENARIO / "projections_2026.json").read_text()
    )
    return rows


def adp_order() -> list[str]:
    """Player ids by Sleeper's standard-scoring ADP (no ADP: last)."""
    rows = sorted(projection_rows(), key=lambda r: r["stats"].get("adp_std", 999.0))
    return [r["player_id"] for r in rows]


def write_models(folder: Path) -> Path:
    """A models folder as ``predict train`` writes it, small: one style that takes the
    best player left by ADP, an autopick style that does so more surely, and a table
    of the projections' standard-scoring ADP for the draft's season."""
    entries = []
    for row in sorted(projection_rows(), key=lambda r: r["stats"].get("adp_std", 999.0)):
        adp = row["stats"].get("adp_std")
        position = row["player"]["position"]
        if adp is None or adp >= 999 or position not in Position.__members__:
            continue
        name = f"{row['player']['first_name']} {row['player']['last_name']}"
        entries.append(
            AdpEntry(
                player_id=row["player_id"],
                name=name,
                position=Position(position),
                adp=float(adp),
                sd=max(2.0, adp * 0.15),
                drafted_share=1.0,
            )
        )
    table = AdpTable(key=DRAFT["season"], drafts=40, entries=tuple(entries))
    folder.mkdir(parents=True)
    (folder / "adp.json").write_text(json.dumps(AdpBook({table.key: table}).to_dict()))
    theta = np.zeros(N_FEATURES)
    theta[-5] = -2.0  # prefers the best player left
    model = LogitMixture(
        components=[Weights.from_vector(theta)],
        log_prior=np.log([0.6, 0.4]),
        autopick=Weights.from_vector(theta * 4),
        name="archetypes",
    )
    save_model(model, folder / "archetypes.json")
    return folder


def serve(fake: FakeSleeperAPI) -> None:
    """The draft with no picks yet, and projections: none for the draft's own season
    (a 2027 mock drafted in December 2026), Sleeper's 2026 ones to stand in."""
    fake.responses[f"/draft/{DRAFT_ID}"] = DRAFT
    fake.responses[PICKS_PATH] = []
    fake.responses[f"/draft/{DRAFT_ID}/traded_picks"] = []
    rows = projection_rows()

    def answer(request: httpx.Request) -> httpx.Response:
        season = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=rows if season == "2026" else [])

    fake.router.get(url__startswith=PROJECTIONS_URL).mock(side_effect=answer)


def slot_of(pick_no: int) -> int:
    round_no, index = (pick_no - 1) // TEAMS + 1, (pick_no - 1) % TEAMS
    return index + 1 if round_no % 2 == 1 else TEAMS - index


@dataclass
class Turn:
    pick_no: int
    first_advice: float
    fresh_advice: float
    player_id: str
    position: str


@dataclass
class Replay:
    socket: WebSocketTestSession
    api: TestClient
    real: list[dict[str, Any]]
    fake: FakeSleeperAPI
    made: list[dict[str, Any]] = field(default_factory=list)
    taken: set[str] = field(default_factory=set)
    turns: list[Turn] = field(default_factory=list)
    names: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_adp: list[str] = field(default_factory=adp_order)
    served_at: float = 0.0
    """When the last pick was served: what the person waits from."""

    def receive(self, wanted: Any, deadline: float, what: str = "") -> dict[str, Any]:
        """The next wanted message. Bounded by the number of messages; a channel that
        goes quiet is stopped by the per-test timeout."""
        for _ in range(500):
            message: dict[str, Any] = self.socket.receive_json()
            if message["type"] in ("adviceUnavailable", "error"):
                raise AssertionError(f"the channel said {message}")
            if wanted(message):
                late = time.monotonic() - deadline
                assert late <= 0, f"{what or message['type']}: {late:.2f} s past its budget"
                return message
        raise AssertionError("the wanted message never came")

    def make(self, pick: dict[str, Any]) -> dict[str, Any]:
        """Serve one more pick and wait for the board that shows it."""
        self.made.append(pick)
        self.taken.add(pick["player_id"])
        self.fake.responses[PICKS_PATH] = list(self.made)
        self.served_at = time.monotonic()
        self.socket.send_text('{"kind":"pickSeen"}')  # as the draft page would say
        return self.receive(
            lambda m: m["type"] == "live" and m["snapshot"]["picksMade"] == len(self.made),
            time.monotonic() + 30,
        )

    def opponent(self, pick_no: int) -> dict[str, Any]:
        real = self.real[pick_no - 1]
        if real["player_id"] not in self.taken:
            return real
        # The advice took this team's real pick earlier: the best player left by ADP.
        player_id = next(p for p in self.by_adp if p not in self.taken)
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
        it was served (Sleeper had it)."""
        arrived = self.served_at
        version = board["snapshot"]["version"]
        first = self.receive(
            lambda m: m["type"] == "advice" and m["advice"]["engineVersion"] == version,
            arrived + FIRST_ADVICE_SECONDS,
            f"advice at pick {len(self.made) + 1}",
        )
        first_at = time.monotonic() - arrived
        fresh = first
        if first["advice"]["oddsEngineVersion"] != version:
            fresh = self.receive(
                lambda m: (
                    m["type"] == "advice"
                    and m["advice"]["engineVersion"] == version
                    and m["advice"]["oddsEngineVersion"] == version
                ),
                arrived + FRESH_ADVICE_SECONDS,
                f"advice on fresh odds at pick {len(self.made) + 1}",
            )
        fresh_at = time.monotonic() - arrived
        options = fresh["advice"]["advice"]["options"]
        assert options, f"no options at pick {len(self.made) + 1}"
        best = options[0]
        assert best["playerId"].startswith("sleeper:")
        assert best["playerId"].removeprefix("sleeper:") not in self.taken
        asked = self.api.get(ADVICE, params={"slot": SLOT, "top": 3})
        assert asked.status_code == 200, asked.text
        polled = asked.json()["advice"]
        assert polled["engineVersion"] == version
        assert polled["advice"]["options"][0]["playerId"] == best["playerId"]
        player_id: str = best["playerId"].removeprefix("sleeper:")
        self.turns.append(Turn(len(self.made) + 1, first_at, fresh_at, player_id, best["position"]))
        return player_id


@pytest.fixture(autouse=True)
def in_the_off_season(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the mock was drafted: the 2026 season over, 2027 not projected yet."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    serve(fake_sleeper)
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        models_dir=write_models(tmp_path / "models"),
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
        replay = Replay(socket, replay_api, real, fake_sleeper, names=names)
        board = replay.receive(lambda m: m["type"] == "live", time.monotonic() + 30)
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
    seat = SeatResult(seat=SLOT)
    for turn in replay.turns:
        row = names[turn.player_id]
        ref = PlayerRef(
            platform_id=turn.player_id,
            player_key=f"sleeper:{turn.player_id}",
            name=row["player"]["last_name"],
            position=Position(turn.position),
            nfl_team=row["player"]["team"],
        )
        seat.picks.append(((turn.pick_no - 1) // TEAMS + 1, ref))
    verdict = judge(league, seat)
    summary = [
        (t.pick_no, t.position, round(t.first_advice, 2), round(t.fresh_advice, 2))
        for t in replay.turns
    ]
    print("turns", summary, "odd", verdict.odd)
    assert verdict.absurd == [], (verdict.absurd, summary)
