"""Record what the Lineup route really sends, for the client's contract tests (#1076).

Run from ``backend/`` (it uses the backend's own made-up ESPN league, no network):

    uv run python ../clients/scripts/record_lineup.py ../clients/tests/fixtures/lineup-recorded.json

Five answers: an ordinary week (with kickoffs), a knockout (guillotine) league with the team
still in, a week with games under way and scores counted (locked and scored on players, and
``live``), a week with rain at one player's game, and one whose rain forecast is still being
read. Each is the server's JSON as a client receives it (``exclude_if`` fields left out).
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path.cwd()))

from fastapi.encoders import jsonable_encoder
from tests.unit.test_lineup_api import AT, _espn, _week

from ontheclock.api.lineup import lineup_out
from ontheclock.lineups.league import Live


def _json(week: Any, kickoffs: dict[str, datetime] | None = None) -> dict[str, Any]:
    out = lineup_out(week, kickoffs)
    answer: dict[str, Any] = json.loads(
        json.dumps(jsonable_encoder(out.model_dump(by_alias=True, mode="json")))
    )
    return answer


def record() -> dict[str, dict[str, Any]]:
    ordinary = _week(_espn())
    ids = list(ordinary.players)
    live = replace(
        ordinary,
        live=Live(
            started=frozenset(ids[:2]),
            share={ids[0]: 0.5},
            points={ids[0]: 7.5},
            scores=True,
        ),
    )
    wet = replace(
        ordinary,
        players={k: replace(v, rain=i == 0) for i, (k, v) in enumerate(ordinary.players.items())},
    )
    soon = {p.team: AT + timedelta(hours=3) for p in ordinary.players.values() if p.team}
    return {
        "ordinary": _json(ordinary, soon),
        "knockout": _json(_week(_espn(leagueType=6))),
        "live": _json(live, soon),
        "rain": _json(wet),
        "rain-pending": _json(replace(ordinary, rain_pending=True)),
    }


def main() -> None:
    answers = record()
    Path(sys.argv[1]).write_text(json.dumps(answers, indent=1, sort_keys=True) + "\n", "utf-8")
    print(f"{len(answers)} lineup answers -> {sys.argv[1]}")


if __name__ == "__main__":
    main()
