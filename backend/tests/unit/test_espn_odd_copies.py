"""Odd copies of the recorded league's ESPN JSON: the server takes every empty one (#2428).

The pages' half is ``clients/tests/espn-odd-answers.test.ts``; this one needs no pages. A
place is a path with every number in it read as one, so two hundred picks are one place.
Each place is left out, then empty, once for the middle entry and once for all of them.
"""

from __future__ import annotations

import copy
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.adapters.espn.schemas import EspnLeague

SNAPSHOTS = Path(__file__).parent.parent / "fixtures" / "espn" / "league" / "snapshots"
MAY_REFUSE = {
    "teams": "with no teams there is no league",
    "teams.*": "a team that is empty can't be left out: the pick order would move",
    "teams.*.id": "nothing can be said of a team with no id",
}
"""Places a league is rightly refused for, left out or empty."""

Place = tuple[str, ...]
Hit = tuple[Any, Any, Place]


def _places(value: Any, at: Place = ()) -> Iterator[Hit]:
    """Every value under ``value``: what holds it, its key there, and its place."""
    if isinstance(value, dict):
        inside: list[tuple[Any, Any, str]] = [
            (key, one, "*" if key.lstrip("-").isdigit() else key) for key, one in value.items()
        ]
    elif isinstance(value, list):
        inside = [(i, one, "*") for i, one in enumerate(value)]
    else:
        return
    for key, one, name in inside:
        yield value, key, (*at, name)
        yield from _places(one, (*at, name))


def _odd(league: dict[str, Any], place: Place, how: str, every: bool) -> dict[str, Any]:
    changed = copy.deepcopy(league)
    hits = [(holder, key) for holder, key, at in _places(changed) if at == place]
    if not every:
        hits = [hits[len(hits) // 2]]
    for holder, key in reversed(hits):
        if how == "empty":
            holder[key] = None
        else:
            del holder[key]
    return changed


def _leagues() -> list[tuple[str, dict[str, Any]]]:
    """The league JSON ESPN answered, as the extension passes it on."""
    return [
        (f"{name} {season['season']}", season["league"])
        for name in ("scouting", "share")
        for season in json.loads((SNAPSHOTS / f"{name}.json").read_text("utf-8"))["seasons"]
    ]


@pytest.mark.parametrize(("name", "league"), _leagues(), ids=[name for name, _ in _leagues()])
def test_every_empty_or_left_out_value_is_taken(
    name: str, league: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.ERROR)
    places = sorted({at for _, _, at in _places(league)})
    assert len(places) > 40, "the recording has lost most of the league"
    refused: dict[str, str] = {}
    for place in places:
        for how in ("left out", "empty"):
            for every in (False, True):
                try:
                    EspnLeague.model_validate(_odd(league, place, how, every))
                except ValidationError as error:
                    refused[".".join(place)] = f"{how}: {error.errors()[0]['msg']}"
    assert {at: why for at, why in refused.items() if at not in MAY_REFUSE} == {}
