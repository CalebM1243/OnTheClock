"""Our translation of an ESPN league's scoring gives ESPN's own points.

The league fixture holds, for every player, the stats ESPN counted and what it paid for
each under that league's rules (``appliedStats``).
"""

import gzip
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ontheclock.adapters.espn.mapping import DEFENSE_STATS, SCORING, map_scoring
from ontheclock.adapters.espn.schemas import EspnScoringItem

FIXTURE = Path(__file__).parents[1] / "fixtures/espn/league/espn-league-fixture.json.gz"
DEFENSE_POSITION = 16


def _players(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if isinstance(value.get("stats"), list) and "defaultPositionId" in value:
            yield value
        for inner in value.values():
            yield from _players(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _players(inner)


def test_the_translated_table_pays_what_espn_paid() -> None:
    with gzip.open(FIXTURE) as handle:
        league = json.load(handle)
    items = next(
        body["settings"]["scoringSettings"]["scoringItems"]
        for request in league["requests"]
        if isinstance(body := request.get("body"), dict)
        and "scoringSettings" in body.get("settings", {})
    )
    scoring, _ = map_scoring([EspnScoringItem.model_validate(item) for item in items])
    scored = {item["statId"] for item in items}
    lines: dict[tuple[Any, Any], tuple[int, dict[str, Any]]] = {}
    for player in _players(league):
        for line in player["stats"]:
            if line.get("statSourceId") == 0 and "appliedStats" in line:
                lines[player.get("id"), line["id"]] = (player["defaultPositionId"], line)

    off = []
    for position, line in lines.values():
        ours = 0.0
        for stat, keys in SCORING.items():
            amount = line["stats"].get(str(stat), 0.0)
            if stat not in scored or (stat in DEFENSE_STATS and position != DEFENSE_POSITION):
                continue
            defense_key = position == DEFENSE_POSITION and keys[-1][0].startswith("def_")
            key, factor = keys[-1] if defense_key else keys[0]
            ours += amount * factor * scoring.raw.get(key, 0.0)
        if abs(ours - line["appliedTotal"]) > 0.05:
            off.append((position, ours, line["appliedTotal"]))

    assert len(lines) > 500
    # The two left are defenses that gave up 46 points or more, which ESPN pays more
    # for than 35 to 45 and Sleeper has no band for.
    assert len(off) <= 2
    assert all(position == DEFENSE_POSITION for position, _, _ in off)
