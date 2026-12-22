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
  scoring pays for and Sleeper's ADP lists (PPR, half PPR, superflex).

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
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sanity.leagues import League
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import LINEUP, espn_league
from tests.espn_replay import (
    FEEDS,
    FOLDER,
    EspnReplay,
    espn_ids,
    load,
    replay_app,
    snake_team,
)
from tests.replay_helpers import Turn, by_adp, receive, summary, verdict

RECORDING: dict[str, Any] = json.loads(
    (FOLDER / "mock-12-team-ppr-2026-12.json").read_text(encoding="utf-8")
)
TEAMS: int = RECORDING["teams"]
ROUNDS: int = RECORDING["rounds"]
MINE: int = RECORDING["myTeam"]
SEASON = "2026"
ADP_KEY = "adp_ppr"
LEAGUE = League(TEAMS, "1qb", "ppr", bench=7, as_espn=True)
"""The same lineup as the league sent (``LINEUP``: its IR slot is not drafted)."""


def real_picks() -> list[tuple[int, int]]:
    """(team, ESPN player id) for every pick, in pick order: the INIT's picks, then
    the room's ``SELECTED`` lines."""
    picks = [(team, player) for team, _pick, player, _last in RECORDING["initPicks"]]
    for line in RECORDING["lines"]:
        words = line.split()
        if words[0] == "SELECTED":
            picks.append((int(words[1]), int(words[2])))
    return picks


def opponent(replay: EspnReplay, order: list[str], pick_no: int, real: tuple[int, int]) -> str:
    """The team's real pick, or the best player left by ADP (``order``: Sleeper keys)
    if the advice took that one first."""
    team, player = real
    assert team == snake_team(pick_no, TEAMS)
    if player not in replay.taken:
        return replay.line(team, player)
    best = next(replay.to_espn[k] for k in order if replay.to_espn[k] not in replay.taken)
    return replay.line(team, best)


@pytest.fixture(autouse=True)
def when_it_was_drafted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    with replay_app(fake_sleeper, tmp_path / "models", ADP_KEY) as api:
        yield api


@pytest.mark.replay
@pytest.mark.timeout(300)
def test_a_real_espn_mock_draft_gets_sane_advice_in_time_at_every_turn(
    replay_api: TestClient, turn_log: list[Turn]
) -> None:
    real = real_picks()
    assert len(real) == TEAMS * ROUNDS
    to_espn = espn_ids()
    to_sleeper = {espn: key for key, espn in to_espn.items()}
    unmatched = [player for _team, player in real if player not in to_sleeper]
    assert unmatched == []  # Travis Hunter too: a DB at Sleeper who also plays WR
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
    rows = by_adp(load("projections_2026.json"), ADP_KEY)
    order = [key for key in (f"sleeper:{r['player_id']}" for r in rows) if key in to_espn]
    with replay_api.websocket_connect(f"{FEEDS}/{body['feedId']}/channel") as socket:
        socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 3})
        replay = EspnReplay(
            socket, replay_api, body["feedId"], body["writeKey"], to_espn, turns=turn_log
        )
        receive(socket, lambda m: m["type"] == "live", time.monotonic() + 30, "board")
        lines = ["STATE 1"]
        board: dict[str, Any] | None = None
        for pick_no in range(1, TEAMS * ROUNDS + 1):
            if snake_team(pick_no, TEAMS) == MINE:
                board = replay.push(lines) if lines else board
                assert board is not None
                lines = [replay.line(MINE, replay.our_turn(board, pick_no))]
            else:
                lines.append(opponent(replay, order, pick_no, real[pick_no - 1]))
        board = replay.push(lines)
        assert len(board["snapshot"]["picks"]) == TEAMS * ROUNDS

    assert len(replay.turns) == ROUNDS
    found = verdict(LEAGUE, MINE, replay.turns, TEAMS)
    print("turns", summary(replay.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, summary(replay.turns))
