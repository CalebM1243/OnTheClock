"""An ESPN keeper league with an OP (superflex) slot, half PPR and a TE premium,
drafted through the whole live path.

No draft of this shape was recorded (ESPN's mock rooms are 1-QB PPR redraft), so the
draft is made up around real data: ESPN's and Sleeper's player lists and Sleeper's 2026
projections (the slices the recorded ESPN replay uses), with Sleeper's superflex ADP for
who goes when. The league goes to the server as the extension would send it: ESPN's
lineup slot ids (7 is OP), the reception item at 0.5 with a tight end's column at 1.5,
one keeper per team, and the board in ``draftDetail.picks``, each kept player on his
team's pick with ``keeper: true`` and ``playerId: -1`` everywhere else, as ESPN lists a
board before its draft (how it lists kept players there is unverified).

Each team keeps one of the thirty best by superflex ADP, two rounds after where he
goes. The other teams take one of the three best players left by that ADP (seeded, so
every run is the same draft); the person's team takes the advice's first option. The
checks are the recorded replay's: advice within the time budget at every turn and on
the turn's own odds soon after, never a player already on the board (kept ones
included), and a team, keeper counted, with nothing absurd in it.

Auctions are not replayed: the advice does not handle them yet (an auction board is
followed and shown, nothing more), and no auction room was recorded.
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterator, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sanity.leagues import ESPN_SLOT, League
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league
from tests.espn_replay import (
    FEEDS,
    SEASON,
    EspnReplay,
    espn_ids,
    load,
    replay_app,
    snake_pick,
    snake_team,
)
from tests.replay_helpers import NO_ADP, Turn, by_adp, receive, summary, verdict

LEAGUE = League(10, "sf", "half", bench=6, te_premium=1.0, keepers=1, as_espn=True)
TEAMS, ROUNDS = LEAGUE.teams, LEAGUE.rounds
MINE = 4
ADP_KEY = "adp_2qb"
SEED = 2027
IR_SLOT = "21"
"""ESPN's injured reserve: in the lineup a league sends, never drafted."""


def lineup() -> dict[str, int]:
    """``LEAGUE``'s lineup as ESPN's ``lineupSlotCounts``, an IR slot besides."""
    slots = {str(ESPN_SLOT[slot]): n for slot, n in LEAGUE.roster.slots.items()}
    return {**slots, IR_SLOT: 1}


def ranked(rows: list[Mapping[str, Any]], to_espn: Mapping[str, int]) -> list[str]:
    """Sleeper keys of the players ESPN lists, by superflex ADP (none: left out)."""
    return [
        f"sleeper:{row['player_id']}"
        for row in by_adp(rows, ADP_KEY)
        if row["stats"].get(ADP_KEY, NO_ADP) < NO_ADP and f"sleeper:{row['player_id']}" in to_espn
    ]


def keepers(rows: list[Mapping[str, Any]], order: list[str]) -> dict[int, tuple[int, str]]:
    """Pick number -> (team, Sleeper key): one of the thirty best (no K or D/ST) per
    team, two rounds after where he goes. ADP is in 12-team picks, so a player goes in
    round ``ceil(adp / 12)`` whatever the league's size."""
    row_of = {f"sleeper:{row['player_id']}": row for row in rows}
    pool = [k for k in order if row_of[k]["player"]["position"] not in ("K", "DEF")][:30]
    chosen = np.random.default_rng(SEED).choice(len(pool), size=TEAMS, replace=False)
    out: dict[int, tuple[int, str]] = {}
    for team, index in zip(range(1, TEAMS + 1), chosen, strict=True):
        key = pool[int(index)]
        goes = max(1, math.ceil(row_of[key]["stats"][ADP_KEY] / 12))
        out[snake_pick(team, min(ROUNDS, goes + 2), TEAMS)] = (team, key)
    return out


def board_picks(kept: Mapping[int, tuple[int, str]], to_espn: Mapping[str, int]) -> list[Any]:
    """``draftDetail.picks``: every pick of the board, a kept player on his."""
    picks = []
    for pick_no in range(1, TEAMS * ROUNDS + 1):
        round_no = (pick_no - 1) // TEAMS + 1
        team = snake_team(pick_no, TEAMS)
        player = to_espn[kept[pick_no][1]] if pick_no in kept else -1
        picks.append(
            {
                "overallPickNumber": pick_no,
                "roundId": round_no,
                "roundPickNumber": pick_no - (round_no - 1) * TEAMS,
                "teamId": team,
                "playerId": player,
                "keeper": pick_no in kept,
            }
        )
    return picks


@pytest.fixture(autouse=True)
def when_it_was_drafted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    with replay_app(fake_sleeper, tmp_path / "models", ADP_KEY) as api:
        yield api


@pytest.mark.replay
@pytest.mark.timeout(180)  # about 12 s on one CPU
def test_an_espn_superflex_keeper_league_gets_sane_advice_in_time_at_every_turn(
    replay_api: TestClient, turn_log: list[Turn]
) -> None:
    rows = load("projections_2026.json")
    to_espn = espn_ids()
    order = ranked(rows, to_espn)
    kept = keepers(rows, order)
    league = espn_league(
        teams=list(range(1, TEAMS + 1)),
        pick_order=list(range(1, TEAMS + 1)),
        lineup=lineup(),
        scoring=[
            item.model_dump(by_alias=True)
            for item in standard_mock_items(reception=0.5, te_premium=1.0)
        ],
        keeper_count=1,
        picks=board_picks(kept, to_espn),
    )
    started = replay_api.post(
        FEEDS,
        json={
            "leagueId": "1",
            "season": SEASON,
            "league": league,
            "players": load("espn_players.json"),
        },
    )
    assert started.status_code == 201, started.text
    body = started.json()
    context = body["context"]
    assert context["settings"]["rounds"] == ROUNDS
    assert context["leagueKind"] == "keeper"
    assert context["roster"]["slots"]["SUPER_FLEX"] == 1
    assert (context["scoring"]["raw"]["rec"], context["scoring"]["raw"]["bonus_rec_te"]) == (
        0.5,
        1.0,
    )
    rng = np.random.default_rng(SEED)
    with replay_api.websocket_connect(f"{FEEDS}/{body['feedId']}/channel") as socket:
        socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 3})
        replay = EspnReplay(
            socket, replay_api, body["feedId"], body["writeKey"], to_espn, turns=turn_log
        )
        board = receive(
            socket,
            lambda m: m["type"] == "live" and len(m["snapshot"]["picks"]) == len(kept),
            time.monotonic() + 30,
            "the board with the kept players",
        )
        on_board = {p["pickNo"]: p for p in board["snapshot"]["picks"]}
        assert set(on_board) == set(kept)
        assert all(p["isKeeper"] for p in on_board.values())
        replay.made = len(kept)
        replay.taken |= {to_espn[key] for _team, key in kept.values()}
        lines = ["STATE 1"]
        for pick_no in range(1, TEAMS * ROUNDS + 1):
            if pick_no in kept:
                continue  # already on the board: the room says nothing of it
            team = snake_team(pick_no, TEAMS)
            if team == MINE:
                board = replay.push(lines) if lines else board
                lines = [replay.line(MINE, replay.our_turn(board, pick_no))]
                continue
            left = [to_espn[k] for k in order if to_espn[k] not in replay.taken][:3]
            weights = np.array([0.6, 0.25, 0.15][: len(left)])
            lines.append(replay.line(team, int(rng.choice(left, p=weights / weights.sum()))))
        board = replay.push(lines)
        assert len(board["snapshot"]["picks"]) == TEAMS * ROUNDS

    row_of = {f"sleeper:{row['player_id']}": row for row in rows}
    ours = [
        (n, key, row_of[key]["player"]["position"]) for n, (t, key) in kept.items() if t == MINE
    ]
    assert len(ours) == 1
    assert len(replay.turns) == ROUNDS - 1
    found = verdict(LEAGUE, MINE, replay.turns, TEAMS, kept=ours)
    print("kept", ours, "turns", summary(replay.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, ours, summary(replay.turns))
