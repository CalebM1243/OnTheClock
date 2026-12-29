"""The recorded ESPN mock draft, played into a Yahoo feed, through the whole live path.

Yahoo's football room has not been recorded (#1133), so this is the ESPN recording
(``tests/fixtures/espn``) re-sent as Yahoo frames: the same players (Yahoo ids are made
up, and Yahoo's own list is the ESPN list's names, positions and teams), the same picks,
the same standard scoring (as Yahoo's category names) and lineup. Two checks:

* the same picks give the same pick odds and the same advice as ESPN gives, player for
  player (the draft's seed is the same for both, as the id of a draft is the only thing
  that differs), and
* a Yahoo room is held to the replay's time budget at every turn of the person
  drafting, and what it drafts passes the sanity checker, as the ESPN one does.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS
from ontheclock.adapters.espn.mapping import map_scoring as map_espn_scoring
from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.sanity.leagues import League
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import predictions as predictions_module
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import LINEUP, espn_league
from tests.espn_replay import FEEDS as ESPN_FEEDS
from tests.espn_replay import FOLDER, load, replay_app, snake_team
from tests.replay_helpers import Turn, by_adp, receive, summary, verdict
from tests.yahoo_helpers import order_line, pick_line, rule, yahoo_league

RECORDING: dict[str, Any] = json.loads(
    (FOLDER / "mock-12-team-ppr-2026-12.json").read_text(encoding="utf-8")
)
TEAMS: int = RECORDING["teams"]
ROUNDS: int = RECORDING["rounds"]
MINE: int = RECORDING["myTeam"]
SEASON = "2026"
ADP_KEY = "adp_ppr"
LEAGUE = League(TEAMS, "1qb", "ppr", bench=7, as_espn=True)
FEEDS = "/api/v1/yahoo/feeds"
POSITIONS = {1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "DEF"}
ROSTER = [
    {"position": "QB", "count": 1},
    {"position": "RB", "count": 2},
    {"position": "WR", "count": 2},
    {"position": "TE", "count": 1},
    {"position": "W/R/T", "count": 1},
    {"position": "K", "count": 1},
    {"position": "DEF", "count": 1},
    {"position": "BN", "count": 7},
]
RULES: dict[str, tuple[str, str]] = {
    "pass_yd": ("O", "Passing Yards"),
    "pass_td": ("O", "Passing Touchdowns"),
    "pass_int": ("O", "Interceptions Thrown"),
    "rush_yd": ("O", "Rushing Yards"),
    "rush_td": ("O", "Rushing Touchdowns"),
    "rec": ("O", "Receptions"),
    "rec_yd": ("O", "Receiving Yards"),
    "rec_td": ("O", "Receiving Touchdowns"),
    "fum_lost": ("O", "Fumbles Lost"),
    "fum_rec_td": ("O", "Offensive Fumble Return Touchdowns"),
    "st_td": ("O", "Return Touchdowns"),
    "xpm": ("K", "Point After Attempt Made"),
    "fgmiss": ("K", "Field Goals Missed"),
    "int": ("DT", "Interceptions Made"),
    "fum_rec": ("DT", "Fumbles Recovered"),
    "blk_kick": ("DT", "Blocked Kicks"),
    "safe": ("DT", "Safeties"),
    "sack": ("DT", "Sacks Recorded"),
    "def_td": ("DT", "Touchdowns"),
    "def_st_td": ("DT", "Return Touchdowns"),
}
BANDS = {
    "fgm_0_19": ("K", "Field Goals 0-19 Yards"),
    "fgm_20_29": ("K", "Field Goals 20-29 Yards"),
    "fgm_30_39": ("K", "Field Goals 30-39 Yards"),
    "fgm_40_49": ("K", "Field Goals 40-49 Yards"),
    "fgm_50_59": ("K", "Field Goals 50-59 Yards"),
    "fgm_60p": ("K", "Field Goals 60+ Yards"),
    "pts_allow_0": ("DT", "Points Allowed 0 points"),
    "pts_allow_1_6": ("DT", "Points Allowed 1-6"),
    "pts_allow_7_13": ("DT", "Points Allowed 7-13"),
    "pts_allow_14_20": ("DT", "Points Allowed 14-20"),
    "pts_allow_28_34": ("DT", "Points Allowed 28-34"),
    "pts_allow_35p": ("DT", "Points Allowed 35+"),
    "yds_allow_0_100": ("DT", "Yards Allowed 0-99"),
    "yds_allow_100_199": ("DT", "Yards Allowed 100-199"),
    "yds_allow_200_299": ("DT", "Yards Allowed 200-299"),
    "yds_allow_350_399": ("DT", "Yards Allowed 350-399"),
    "yds_allow_400_449": ("DT", "Yards Allowed 400-449"),
    "yds_allow_450_499": ("DT", "Yards Allowed 450-499"),
    "yds_allow_500_549": ("DT", "Yards Allowed 500-549"),
    "yds_allow_550p": ("DT", "Yards Allowed 550+"),
}


def yahoo_scoring() -> list[dict[str, Any]]:
    """The ESPN mock's standard scoring, worded as Yahoo's categories."""
    raw = map_espn_scoring(standard_mock_items())[0].raw
    rules = [rule("2-Point Conversion", raw["pass_2pt"], "O")]
    for key, (group, name) in {**RULES, **BANDS}.items():
        rules.append(rule(name, raw[key], group))
    return rules


def yahoo_list() -> tuple[list[dict[str, Any]], dict[int, int]]:
    """Yahoo's player list made from ESPN's, and ESPN id -> Yahoo id."""
    out: list[dict[str, Any]] = []
    ids: dict[int, int] = {}
    for player in load("espn_players.json"):
        position = POSITIONS.get(player["defaultPositionId"])
        team = PRO_TEAMS.get(player["proTeamId"])
        if position is None:
            continue
        yahoo_id = 100_000 + len(out)
        ids[player["id"]] = yahoo_id
        out.append(
            {"id": yahoo_id, "name": player["fullName"], "position": position, "team": team or ""}
        )
    return out, ids


def real_picks() -> list[tuple[int, int]]:
    picks = [(team, player) for team, _pick, player, _last in RECORDING["initPicks"]]
    for line in RECORDING["lines"]:
        words = line.split()
        if words[0] == "SELECTED":
            picks.append((int(words[1]), int(words[2])))
    return picks


def owners() -> list[int]:
    return [snake_team(n, TEAMS) for n in range(1, TEAMS * ROUNDS + 1)]


@pytest.fixture(autouse=True)
def same_seed_for_every_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    """The odds are drawn with a seed made of the draft's id: the same for both here."""
    real = predictions_module._seed
    monkeypatch.setattr(
        predictions_module, "_seed", lambda _draft, who, version: real("x", who, version)
    )
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 12))


@pytest.fixture
def replay_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> Iterator[TestClient]:
    with replay_app(fake_sleeper, tmp_path / "models", ADP_KEY) as api:
        yield api


class Room:
    """One platform's feed and its channel, driven in whole picks."""

    def __init__(self, api: TestClient, platform: str, translate: dict[int, int]) -> None:
        self.api, self.platform, self.translate = api, platform, translate
        self.made = 0
        self.turns: list[Turn] = []
        self.pushed_at = 0.0
        self.taken: set[int] = set()
        self.started: dict[str, Any] = {}
        self.socket: Any = None
        self.url = ""
        self.first = True

    def start(self, players: list[dict[str, Any]]) -> None:
        if self.platform == "espn":
            body: dict[str, Any] = {
                "leagueId": str(RECORDING["leagueId"]),
                "season": SEASON,
                "league": espn_league(
                    teams=list(range(1, TEAMS + 1)),
                    pick_order=list(range(1, TEAMS + 1)),
                    lineup=LINEUP,
                    scoring=[i.model_dump(by_alias=True) for i in standard_mock_items()],
                ),
                "players": players,
            }
            url = ESPN_FEEDS
        else:
            body = {
                "leagueId": "55",
                "season": SEASON,
                "league": yahoo_league(
                    team_ids=list(range(1, TEAMS + 1)),
                    draft_positions={t: t for t in range(1, TEAMS + 1)},
                    roster=ROSTER,
                    scoring=yahoo_scoring(),
                ),
                "players": players,
            }
            url = FEEDS
        answer = self.api.post(url, json=body)
        assert answer.status_code == 201, answer.text
        self.started = answer.json()
        self.url = f"{url}/{self.started['feedId']}"
        self.first = True

    def line(self, pick_no: int, team: int, espn_player: int) -> str:
        self.taken.add(espn_player)
        if self.platform == "espn":
            return f"SELECTED {team} {espn_player} 1"
        return pick_line(pick_no, self.translate[espn_player], team)

    def push(self, lines: list[str], picks: int) -> dict[str, Any]:
        if self.platform == "yahoo" and self.first:
            lines = [order_line(owners()), *lines]
        elif self.platform == "espn" and self.first:
            lines = ["STATE 1", *lines]
        self.first = False
        for _ in range(20):
            self.pushed_at = time.monotonic()
            answer = self.api.post(
                f"{self.url}/frames", json={"writeKey": self.started["writeKey"], "lines": lines}
            )
            if answer.status_code != 429:
                break
            time.sleep(0.25)
        assert answer.status_code == 200, answer.text
        self.made += picks
        return receive(
            self.socket,
            lambda m: m["type"] == "live" and len(m["snapshot"]["picks"]) == self.made,
            time.monotonic() + 30,
            f"the {self.platform} board with {self.made} picks",
        )


def advice_on(version: int) -> Callable[[dict[str, Any]], bool]:
    def wanted(message: dict[str, Any]) -> bool:
        return bool(
            message["type"] == "advice"
            and message["advice"]["engineVersion"] == version
            and message["advice"]["oddsEngineVersion"] == version
        )

    return wanted


def advice_options(message: dict[str, Any]) -> list[tuple[str, float]]:
    return [(o["playerId"], round(o["score"], 6)) for o in message["advice"]["advice"]["options"]]


@pytest.mark.replay
@pytest.mark.timeout(300)
def test_the_same_picks_give_a_yahoo_room_the_odds_and_advice_of_an_espn_one(
    replay_api: TestClient,
) -> None:
    espn_players = load("espn_players.json")
    yahoo_players, ids = yahoo_list()
    rooms = {"espn": Room(replay_api, "espn", ids), "yahoo": Room(replay_api, "yahoo", ids)}
    rooms["espn"].start(espn_players)
    rooms["yahoo"].start(yahoo_players)
    espn_ctx = rooms["espn"].started["context"]["scoring"]["raw"]
    yahoo_ctx = rooms["yahoo"].started["context"]["scoring"]["raw"]
    same = {k: v for k, v in espn_ctx.items() if not k.startswith("espn_stat") and k != "def_2pt"}
    assert {k: v for k, v in yahoo_ctx.items() if k in same} == same
    real = real_picks()
    mine_turns = [n for n in range(1, TEAMS * ROUNDS + 1) if snake_team(n, TEAMS) == MINE]
    checkpoints = [mine_turns[1], mine_turns[6], mine_turns[11]]
    replies: dict[str, list[dict[str, Any]]] = {"espn": [], "yahoo": []}
    with (
        replay_api.websocket_connect(f"{rooms['espn'].url}/channel") as espn_socket,
        replay_api.websocket_connect(f"{rooms['yahoo'].url}/channel") as yahoo_socket,
    ):
        rooms["espn"].socket = espn_socket
        rooms["yahoo"].socket = yahoo_socket
        for socket in (espn_socket, yahoo_socket):
            socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 3})
            receive(socket, lambda m: m["type"] == "live", time.monotonic() + 30, "board")
        done = 0
        for turn in checkpoints:
            for name, room in rooms.items():
                batch = [
                    room.line(n, real[n - 1][0], real[n - 1][1]) for n in range(done + 1, turn)
                ]
                board = room.push(batch, len(batch)) if batch else None
                assert board is not None
                version = board["snapshot"]["version"]
                got = receive(
                    room.socket,
                    advice_on(version),
                    time.monotonic() + 30,
                    f"{name} advice at pick {turn}",
                )
                replies[name].append(got)
            done = turn - 1
    for espn, yahoo in zip(replies["espn"], replies["yahoo"], strict=True):
        assert len(advice_options(espn)) == 3
        assert advice_options(yahoo) == advice_options(espn)


@pytest.mark.replay
@pytest.mark.timeout(300)
def test_a_yahoo_mock_draft_gets_sane_advice_in_time_at_every_turn(
    replay_api: TestClient, turn_log: list[Turn]
) -> None:
    from tests.espn_replay import espn_ids

    to_espn = espn_ids()
    yahoo_players, ids = yahoo_list()
    real = real_picks()
    assert len(real) == TEAMS * ROUNDS
    room = Room(replay_api, "yahoo", ids)
    room.start(yahoo_players)
    to_yahoo_player = {key: ids[espn] for key, espn in to_espn.items() if espn in ids}
    assert all(player in ids for _team, player in real)
    rows = by_adp(load("projections_2026.json"), ADP_KEY)
    order = [key for key in (f"sleeper:{r['player_id']}" for r in rows) if key in to_yahoo_player]
    from_yahoo = {value: key for key, value in to_yahoo_player.items()}
    taken_yahoo: set[int] = set()
    with replay_api.websocket_connect(f"{room.url}/channel") as socket:
        room.socket = socket
        socket.send_json({"slot": MINE, "top": 3, "advice": True, "adviceTop": 3})
        receive(socket, lambda m: m["type"] == "live", time.monotonic() + 30, "board")
        lines: list[str] = []
        pending = 0
        board: dict[str, Any] | None = None
        for pick_no in range(1, TEAMS * ROUNDS + 1):
            team, espn_player = real[pick_no - 1]
            if team == MINE:
                if lines:
                    board = room.push(lines, pending)
                assert board is not None
                version = board["snapshot"]["version"]
                from tests.replay_helpers import advised_for_turn

                fresh, first_at, fresh_at = advised_for_turn(
                    socket, version, room.pushed_at, pick_no
                )
                best = fresh["advice"]["advice"]["options"][0]
                yahoo_id = to_yahoo_player[best["playerId"]]
                assert yahoo_id not in taken_yahoo
                room.turns.append(
                    Turn(pick_no, first_at, fresh_at, best["playerId"], best["position"])
                )
                taken_yahoo.add(yahoo_id)
                lines, pending = [pick_line(pick_no, yahoo_id, MINE)], 1
            else:
                yahoo_id = ids[espn_player]
                if yahoo_id in taken_yahoo:
                    yahoo_id = next(
                        to_yahoo_player[k] for k in order if to_yahoo_player[k] not in taken_yahoo
                    )
                taken_yahoo.add(yahoo_id)
                lines.append(pick_line(pick_no, yahoo_id, team))
                pending += 1
        board = room.push(lines, pending)
        assert len(board["snapshot"]["picks"]) == TEAMS * ROUNDS
    turn_log.extend(room.turns)
    assert from_yahoo
    assert len(room.turns) == ROUNDS
    found = verdict(LEAGUE, MINE, room.turns, TEAMS)
    print("turns", summary(room.turns), "odd", found.odd)
    assert found.absurd == [], (found.absurd, summary(room.turns))
