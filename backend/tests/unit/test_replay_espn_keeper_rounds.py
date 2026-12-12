"""An ESPN keeper league drafted the way ESPN runs one by default, through the whole
live path: the kept players fill the first rounds, and those rounds do not snake.

ESPN's "Keeper Leagues" help page: keepers are assigned in the first rounds by default,
and "Keeper rounds are Non-Snake. (even in Snake Drafts)": with two keepers a team,
rounds 1 and 2 both run in board order, and the snake resumes in round 3. A team that
keeps fewer than the most picks a live player in its empty keeper-round pick.

The league goes to the server as the extension sends it, with ``draftDetail.picks``
empty (no kept player listed there: how ESPN lists them before a draft is unverified).
Everything else comes from the room, as a real room sends it: an ``INIT`` on joining
before the draft that lists every pick of the board with its owner and the kept
players on theirs, then the live ``SELECTED`` lines. The person's team kept one player,
so its first turn is its empty second-round pick, which the plain snake would place
elsewhere.

Checked at every turn: the server has the person on the clock at the pick the room's
board gives (not the snake's), advice comes in time and never names a player already
on the board (kept ones included), and the team it drafts, keeper counted, has nothing
absurd in it.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.frames import encode_init
from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sanity.leagues import ESPN_SLOT, League
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league
from tests.espn_replay import FEEDS, SEASON, EspnReplay, espn_ids, load, replay_app, snake_team
from tests.replay_helpers import NO_ADP, Turn, by_adp, summary, verdict

LEAGUE = League(10, "1qb", "ppr", bench=6, keepers=2, as_espn=True)
TEAMS, ROUNDS = LEAGUE.teams, LEAGUE.rounds
TOTAL = TEAMS * ROUNDS
MINE = 4
KEEPER_ROUNDS = 2
ADP_KEY = "adp_ppr"
SEED = 2028
ROOM_LEAGUE_ID = 1
"""The league id the feed is started with, which the room's pick records carry."""


def owner(pick_no: int) -> int:
    """The team on the room's board at ``pick_no``: board order in the keeper rounds,
    the usual snake after them."""
    round_no = (pick_no - 1) // TEAMS + 1
    if round_no <= KEEPER_ROUNDS:
        return (pick_no - 1) % TEAMS + 1
    return snake_team(pick_no, TEAMS)


def lineup() -> dict[str, int]:
    slots = {str(ESPN_SLOT[slot]): n for slot, n in LEAGUE.roster.slots.items()}
    return {**slots, "21": 1}


def ranked(rows: list[Mapping[str, Any]], to_espn: Mapping[str, int]) -> list[str]:
    return [
        f"sleeper:{row['player_id']}"
        for row in by_adp(rows, ADP_KEY)
        if row["stats"].get(ADP_KEY, NO_ADP) < NO_ADP and f"sleeper:{row['player_id']}" in to_espn
    ]


def kept_players(order: list[str], rows: list[Mapping[str, Any]]) -> dict[int, tuple[int, str]]:
    """Pick number -> (team, Sleeper key): two of the forty best (no K or D/ST) for
    every team but the person's, which keeps one (its round-1 pick)."""
    row_of = {f"sleeper:{row['player_id']}": row for row in rows}
    pool = [k for k in order if row_of[k]["player"]["position"] not in ("K", "DEF")][:40]
    chosen = np.random.default_rng(SEED).choice(len(pool), size=2 * TEAMS, replace=False)
    kept: dict[int, tuple[int, str]] = {}
    for index, pick_no in zip(chosen, range(1, 2 * TEAMS + 1), strict=True):
        team = owner(pick_no)
        if team == MINE and pick_no > TEAMS:
            continue  # the person kept one player only
        kept[pick_no] = (team, pool[int(index)])
    return kept


@pytest.fixture(autouse=True)
def when_it_was_drafted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    with replay_app(fake_sleeper, tmp_path / "models", ADP_KEY) as api:
        yield api


@pytest.mark.replay
@pytest.mark.timeout(180)
def test_espn_default_keeper_rounds_put_the_person_on_the_clock_at_the_rooms_pick(
    replay_api: TestClient, turn_log: list[Turn]
) -> None:
    rows = load("projections_2026.json")
    to_espn = espn_ids()
    order = ranked(rows, to_espn)
    kept = kept_players(order, rows)
    league = espn_league(
        teams=list(range(1, TEAMS + 1)),
        pick_order=list(range(1, TEAMS + 1)),
        lineup=lineup(),
        scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
        keeper_count=KEEPER_ROUNDS,
        picks=[],
    )
    started = replay_api.post(
        FEEDS,
        json={
            "leagueId": str(ROOM_LEAGUE_ID),
            "season": SEASON,
            "league": league,
            "players": load("espn_players.json"),
        },
    )
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["context"]["leagueKind"] == "keeper"
    my_first = next(n for n in range(1, TOTAL + 1) if owner(n) == MINE and n not in kept)
    assert my_first == TEAMS + MINE  # round 2, board order: the snake says pick 17
    rng = np.random.default_rng(SEED)
    with replay_api.websocket_connect(f"{FEEDS}/{body['feedId']}/channel") as socket:
        socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 3})
        replay = EspnReplay(
            socket, replay_api, body["feedId"], body["writeKey"], to_espn, turns=turn_log
        )
        rows_of_board = [
            (owner(n), to_espn[kept[n][1]] if n in kept else -1) for n in range(1, TOTAL + 1)
        ]
        blob = encode_init(rows_of_board, league_id=ROOM_LEAGUE_ID, my_team=MINE)
        replay.taken |= {to_espn[key] for _team, key in kept.values()}
        replay.made = len(kept)
        board = replay.push([f"INIT {blob} {'#' * 64}"])
        on_board = {p["pickNo"]: p for p in board["snapshot"]["picks"]}
        assert set(on_board) == set(kept)
        assert all(p["isKeeper"] for p in on_board.values())
        clock = board["snapshot"]["onTheClock"]
        assert (clock["pickNo"], clock["managerId"]) == (my_first, str(MINE)), clock
        lines = ["STATE 1"]
        for pick_no in range(1, TOTAL + 1):
            if pick_no in kept:
                continue
            team = owner(pick_no)
            if team == MINE:
                board = replay.push(lines) if lines else board
                clock = board["snapshot"]["onTheClock"]
                assert (clock["pickNo"], clock["managerId"]) == (pick_no, str(MINE)), clock
                lines = [replay.line(MINE, replay.our_turn(board, pick_no))]
                continue
            left = [to_espn[k] for k in order if to_espn[k] not in replay.taken][:3]
            weights = np.array([0.6, 0.25, 0.15][: len(left)])
            lines.append(replay.line(team, int(rng.choice(left, p=weights / weights.sum()))))
        board = replay.push(lines)
        assert len(board["snapshot"]["picks"]) == TOTAL
        final = {p["pickNo"]: p for p in board["snapshot"]["picks"]}
        assert all(final[n]["manager"]["platformId"] == str(owner(n)) for n in final)

    row_of = {f"sleeper:{row['player_id']}": row for row in rows}
    ours = [
        (n, key, row_of[key]["player"]["position"]) for n, (t, key) in kept.items() if t == MINE
    ]
    assert len(ours) == 1
    assert replay.turns[0].pick_no == my_first
    assert len(replay.turns) == ROUNDS - 1
    found = verdict(LEAGUE, MINE, replay.turns, TEAMS, kept=ours)
    print("kept", ours, "turns", summary(replay.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, ours, summary(replay.turns))
