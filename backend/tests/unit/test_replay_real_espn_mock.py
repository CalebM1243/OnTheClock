"""A real ESPN mock draft replayed through the whole live path.

The draft is the recorded ESPN room in ``tests/fixtures/espn`` (a public 12-team PPR
snake mock, 16 rounds, December 2026; the person drafting as team 8). It goes to the
real app the way the extension sends one: the league (ESPN's default lineup with its
standard scoring, as ``sanity.espn_scoring`` keeps it) and ESPN's player list start a
feed, the room's lines are pushed to it, and a websocket channel follows it with pick
odds and advice, each as the server runs them.

ESPN players reach the advice as Sleeper players. Sleeper's own record of ESPN ids
misses most of this draft's players (124 of 180, Bijan Robinson among them), so they are
matched by name and position from ESPN's list, as live. ``tests/fixtures/espn/replay``
holds slices of the three lists involved, cut to the drafted players and anyone likely
to be (the same matches as against the whole lists; checked when they were cut):

* ``espn_players.json``: ESPN's ``players_wl`` list (id, name, position, team);
* ``sleeper_players.json``: Sleeper's ``/players/nfl`` (and every namesake, so a name
  match is no surer here than live);
* ``projections_2026.json``: Sleeper's 2026 season projections, cut to the stats ESPN's
  scoring pays for and ``adp_ppr``.

Wherever it is the person's turn the test takes the advice's first option (the other
teams take their real pick, or the best player left by ADP when the advice took it
first), and checks that advice came within the time budget, and on the turn's own odds
soon after, and that its first option is still on the board. At the end the team must
pass the sanity checker's absurd-roster checks.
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

from ontheclock.adapters.espn.mapping import PRO_TEAMS
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sanity.leagues import League
from ontheclock.sessions import advice as advice_module
from tests.conftest import FIXTURES, FakeSleeperAPI
from tests.espn_helpers import LINEUP, espn_league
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

FOLDER = FIXTURES / "espn"
RECORDING: dict[str, Any] = json.loads(
    (FOLDER / "mock-12-team-ppr-2026-12.json").read_text(encoding="utf-8")
)
TEAMS: int = RECORDING["teams"]
ROUNDS: int = RECORDING["rounds"]
MINE: int = RECORDING["myTeam"]
FEEDS = "/api/v1/espn/feeds"
SEASON = "2026"
ADP_KEY = "adp_ppr"
LEAGUE = League(TEAMS, "1qb", "ppr", bench=7, as_espn=True)
"""The same lineup as the league sent (``LINEUP``: its IR slot is not drafted)."""


def load(name: str) -> Any:
    return json.loads((FOLDER / "replay" / name).read_text(encoding="utf-8"))


def real_picks() -> list[tuple[int, int]]:
    """(team, ESPN player id) for every pick, in pick order: the INIT's picks, then
    the room's ``SELECTED`` lines."""
    picks = [(team, player) for team, _pick, player, _last in RECORDING["initPicks"]]
    for line in RECORDING["lines"]:
        words = line.split()
        if words[0] == "SELECTED":
            picks.append((int(words[1]), int(words[2])))
    return picks


def team_of(pick_no: int) -> int:
    """ESPN team ids 1..12 are the board's columns (``pickOrder`` 1..12), snake."""
    round_no, index = (pick_no - 1) // TEAMS + 1, (pick_no - 1) % TEAMS
    return index + 1 if round_no % 2 == 1 else TEAMS - index


def espn_ids() -> dict[str, int]:
    """Sleeper player key -> ESPN id, as the server matches them (defenses by team)."""
    players = load("espn_players.json")
    resolver = PlayerResolver(
        SleeperIndex.from_payload(load("sleeper_players.json")),
        catalog_from(EspnPlayer.model_validate(p) for p in players),
    )
    out: dict[str, int] = {}
    for player in players:
        key = resolver.resolve(player["id"]).player_key
        if key.startswith("sleeper:"):
            out.setdefault(key, player["id"])
    for team_id, team in PRO_TEAMS.items():
        out[f"sleeper:{team}"] = -16000 - team_id
    return out


@dataclass
class Replay:
    socket: WebSocketTestSession
    api: TestClient
    feed: str
    key: str
    to_espn: dict[str, int]
    to_sleeper: dict[int, str]
    order: list[str]
    """Sleeper keys by ADP, for a team whose real pick the advice took first."""
    taken: set[int] = field(default_factory=set)
    made: int = 0
    turns: list[Turn] = field(default_factory=list)
    pushed_at: float = 0.0
    """When the last batch of picks was pushed: what the person waits from."""

    def push(self, lines: list[str]) -> dict[str, Any]:
        """Push lines as the extension does, and wait for the board that shows them.
        A feed takes two batches a second; a refusal is waited out (bounded)."""
        for _ in range(20):
            self.pushed_at = time.monotonic()
            answer = self.api.post(
                f"{FEEDS}/{self.feed}/frames", json={"writeKey": self.key, "lines": lines}
            )
            if answer.status_code != 429:
                break
            time.sleep(0.25)
        assert answer.status_code == 200, answer.text
        self.made += sum(line.startswith("SELECTED") for line in lines)
        return receive(
            self.socket,
            lambda m: m["type"] == "live" and len(m["snapshot"]["picks"]) == self.made,
            time.monotonic() + 30,
            f"the board after pick {self.made}",
        )

    def line(self, team: int, player: int) -> str:
        self.taken.add(player)
        return f"SELECTED {team} {player} 1"

    def opponent(self, pick_no: int, real: tuple[int, int]) -> str:
        team, player = real
        assert team == team_of(pick_no)
        if player not in self.taken:
            return self.line(team, player)
        # The advice took this team's real pick earlier: the best player left by ADP.
        best = next(self.to_espn[k] for k in self.order if self.to_espn[k] not in self.taken)
        return self.line(team, best)

    def our_turn(self, board: dict[str, Any]) -> int:
        """Advice for the board on which it is our turn, timed from the push of the
        picks before it. Returns the ESPN id of its first option."""
        version, pick_no = board["snapshot"]["version"], self.made + 1
        fresh, first_at, fresh_at = advised_for_turn(self.socket, version, self.pushed_at, pick_no)
        options = fresh["advice"]["advice"]["options"]
        assert options, f"no options at pick {pick_no}"
        best = options[0]
        player = self.to_espn[best["playerId"]]  # a Sleeper player that ESPN lists
        assert player not in self.taken
        self.turns.append(Turn(pick_no, first_at, fresh_at, best["playerId"], best["position"]))
        return player


@pytest.fixture(autouse=True)
def when_it_was_drafted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    rows = load("projections_2026.json")
    fake_sleeper.responses["/players/nfl"] = load("sleeper_players.json")
    serve_projections(fake_sleeper, {SEASON: rows})
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        models_dir=write_models(tmp_path / "models", rows, adp_key=ADP_KEY, season=SEASON),
        prediction_workers=1,  # as on Railway's free plan
    )
    with TestClient(create_app(settings)) as api:
        yield api


@pytest.mark.replay
@pytest.mark.timeout(300)
def test_a_real_espn_mock_draft_gets_sane_advice_in_time_at_every_turn(
    replay_api: TestClient,
) -> None:
    real = real_picks()
    assert len(real) == TEAMS * ROUNDS
    to_espn = espn_ids()
    to_sleeper = {espn: key for key, espn in to_espn.items()}
    unmatched = [player for _team, player in real if player not in to_sleeper]
    assert len(unmatched) <= 1  # Travis Hunter: ESPN lists a WR, Sleeper a CB
    league = espn_league(
        teams=list(range(1, TEAMS + 1)),
        pick_order=list(range(1, TEAMS + 1)),
        lineup=LINEUP,
        scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
    )
    started = replay_api.post(
        FEEDS,
        json={
            "leagueId": str(RECORDING["leagueId"]),
            "season": SEASON,
            "league": league,
            "players": load("espn_players.json"),
        },
    )
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["context"]["settings"]["rounds"] == ROUNDS
    rows = load("projections_2026.json")
    order = [f"sleeper:{r['player_id']}" for r in by_adp(rows, ADP_KEY)]
    with replay_api.websocket_connect(f"{FEEDS}/{body['feedId']}/channel") as socket:
        socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 3})
        replay = Replay(
            socket,
            replay_api,
            body["feedId"],
            body["writeKey"],
            to_espn,
            to_sleeper,
            [key for key in order if key in to_espn],
        )
        receive(socket, lambda m: m["type"] == "live", time.monotonic() + 30, "board")
        lines = ["STATE 1"]
        board: dict[str, Any] | None = None
        for pick_no in range(1, TEAMS * ROUNDS + 1):
            if team_of(pick_no) == MINE:
                board = replay.push(lines) if lines else board
                assert board is not None
                lines = [replay.line(MINE, replay.our_turn(board))]
            else:
                lines.append(replay.opponent(pick_no, real[pick_no - 1]))
        board = replay.push(lines)
        assert len(board["snapshot"]["picks"]) == TEAMS * ROUNDS

    assert len(replay.turns) == ROUNDS
    found = verdict(LEAGUE, MINE, replay.turns, TEAMS)
    print("turns", summary(replay.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, summary(replay.turns))
