"""What the ESPN replays share (``test_replay_*espn*``): the slices of ESPN's and
Sleeper's player lists and of Sleeper's 2026 projections in
``tests/fixtures/espn/replay``, the server's matching between them, the app serving
them, and a feed driven the way the extension drives one.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from ontheclock.adapters.espn.mapping import PRO_TEAMS
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FIXTURES, FakeSleeperAPI
from tests.espn_helpers import whole_list
from tests.replay_helpers import Turn, advised_for_turn, receive, serve_projections, write_models

FOLDER = FIXTURES / "espn"
FEEDS = "/api/v1/espn/feeds"
SEASON = "2026"


def load(name: str) -> Any:
    return json.loads((FOLDER / "replay" / name).read_text(encoding="utf-8"))


def snake_team(pick_no: int, teams: int) -> int:
    """The team on the clock at ``pick_no`` when ESPN team ids 1..``teams`` are the
    board's columns in order (``pickOrder`` 1..``teams``), snake."""
    round_no, index = (pick_no - 1) // teams + 1, (pick_no - 1) % teams
    return index + 1 if round_no % 2 == 1 else teams - index


def snake_pick(team: int, round_no: int, teams: int) -> int:
    """The pick number of ``team``'s pick in ``round_no`` (the inverse of
    :func:`snake_team`)."""
    index = team - 1 if round_no % 2 == 1 else teams - team
    return (round_no - 1) * teams + index + 1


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


@contextmanager
def replay_app(fake_sleeper: FakeSleeperAPI, models: Path, adp_key: str) -> Iterator[TestClient]:
    """The app with Sleeper's player list and 2026 projections (the slices) behind it,
    and a small pick model over the projections' ``adp_key`` list."""
    rows = load("projections_2026.json")
    fake_sleeper.responses["/players/nfl"] = whole_list(load("sleeper_players.json"))
    serve_projections(fake_sleeper, {SEASON: rows})
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        models_dir=write_models(models, rows, adp_key=adp_key, season=SEASON),
        prediction_workers=1,  # as on Railway's free plan
    )
    with TestClient(create_app(settings)) as api:
        yield api


@dataclass
class EspnReplay:
    """A feed driven as the extension drives one, followed on a channel."""

    socket: WebSocketTestSession
    api: TestClient
    feed: str
    key: str
    to_espn: dict[str, int]
    taken: set[int] = field(default_factory=set)
    """ESPN ids on the board."""
    made: int = 0
    """Picks on the board (kept players included)."""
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
            f"the board with {self.made} picks",
        )

    def line(self, team: int, player: int) -> str:
        self.taken.add(player)
        return f"SELECTED {team} {player} 1"

    def our_turn(self, board: dict[str, Any], pick_no: int) -> int:
        """Advice for the board on which it is our turn at ``pick_no``, timed from the
        push of the picks before it. Returns the ESPN id of its first option."""
        version = board["snapshot"]["version"]
        fresh, first_at, fresh_at = advised_for_turn(self.socket, version, self.pushed_at, pick_no)
        options = fresh["advice"]["advice"]["options"]
        assert options, f"no options at pick {pick_no}"
        best = options[0]
        player = self.to_espn[best["playerId"]]  # a Sleeper player that ESPN lists
        assert player not in self.taken, f"pick {pick_no}: advised {best['playerId']}, taken"
        self.turns.append(Turn(pick_no, first_at, fresh_at, best["playerId"], best["position"]))
        return player
