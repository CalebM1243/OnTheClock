"""Write the rehearsal for the nightly ESPN mock draft test: a real recorded ESPN mock,
as a stand-in ESPN would play it to the browser (clients/tests/espn-live/rehearsal.mjs).

    python -m tests.espn_live.bundle OUT.json

The recorded 12-team PPR mock (tests/fixtures/espn/mock-12-team-ppr-2026-12.json) from
its first pick: the league JSON ESPN's read API would answer, ESPN's players, the room's
INIT for an empty board, and every pick in order (team, ESPN player id, and the name
ESPN's page shows, from ESPN's own player list). The names are the truth the test checks
our board against, so they come from ESPN's data, never from our own mapping.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ontheclock.adapters.espn.frames import encode_init
from ontheclock.sanity.espn_scoring import standard_mock_items
from tests.espn_helpers import LINEUP, espn_league
from tests.espn_replay import FOLDER, load

POSITIONS = {1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "D/ST"}


def bundle() -> dict[str, Any]:
    recording = json.loads((FOLDER / "mock-12-team-ppr-2026-12.json").read_text("utf-8"))
    teams, rounds = int(recording["teams"]), int(recording["rounds"])
    players = load("espn_players.json")
    by_id = {int(p["id"]): p for p in players}
    picks: list[dict[str, Any]] = []
    order = [(int(t), int(pid)) for t, _pick, pid, _last in recording["initPicks"]]
    order += [
        (int(words[1]), int(words[2]))
        for words in (line.split() for line in recording["lines"])
        if words[0] == "SELECTED"
    ]
    for team, player_id in order:
        player = by_id[player_id]
        picks.append(
            {
                "team": team,
                "playerId": player_id,
                "name": player["fullName"],
                "position": POSITIONS.get(int(player["defaultPositionId"]), "?"),
            }
        )
    team_ids = list(range(1, teams + 1))
    league = espn_league(
        teams=team_ids,
        pick_order=team_ids,
        lineup=LINEUP,
        scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
        sub_type="MOCKDRAFT_LOBBY",
    )
    league["id"] = int(recording["leagueId"])
    league["seasonId"] = 2026
    init = encode_init(
        [],
        league_id=int(recording["leagueId"]),
        board_size=teams * rounds,
        my_team=int(recording["myTeam"]),
    )
    return {
        "leagueId": int(recording["leagueId"]),
        "season": "2026",
        "teams": teams,
        "rounds": rounds,
        "myTeam": int(recording["myTeam"]),
        "league": league,
        "players": players,
        "init": f"INIT {init} {'#' * 2048}",
        "picks": picks,
    }


def main() -> None:
    Path(sys.argv[1]).write_text(json.dumps(bundle()), encoding="utf-8")


if __name__ == "__main__":
    main()
