"""Yahoo's Fantasy API answers (``?format=json``) as plain dicts and lists.

The JSON is Yahoo's XML turned over by a machine, so one thing comes in several shapes:

* **an object in pieces**: ``[{"team_key": ..}, {"name": ..}, [], {"managers": ..}]``, at
  times with one list of pieces inside another;
* **a list as an object**: ``{"0": {"team": ..}, "1": {"team": ..}, "count": 2}``;
* **a wrapped list**: ``[{"stat": {..}}, {"stat": {..}}]``;
* **a part under a number**: ``{"week": "3", "0": {"teams": ..}}``;
* an empty list or object is ``[]``, whichever it stands for.

:func:`tidy` makes objects dicts and lists lists. Numbers come as text or as numbers; the
readers here take both. Nothing is guessed: a value that can't be read is ``None``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ontheclock.adapters.errors import UnexpectedPayloadError

MAX_DEPTH = 40
WRAPPED = frozenset(
    {
        "bonus", "draft_result", "game", "league", "manager", "matchup", "player",
        "position", "roster_position", "stat", "stat_position_type", "team", "team_logo",
        "transaction", "user",
    }
)  # fmt: skip
"""The names of one thing in a list of them. A list of one such thing is a list, not an
object in pieces; a longer one is told by every entry having the same name."""


def tidy(node: Any, depth: int = 0) -> Any:
    """``node`` with objects as dicts and lists as lists, all the way down."""
    if depth > MAX_DEPTH:
        raise UnexpectedPayloadError("Yahoo's answer is nested too deeply")
    if isinstance(node, list):
        return _tidy_list(node, depth)
    if isinstance(node, dict):
        return _tidy_dict(node, depth)
    return node


def _tidy_list(node: list[Any], depth: int) -> Any:
    if _is_wrapped(node):
        return [tidy(next(iter(entry.values())), depth + 1) for entry in node]
    if not any(isinstance(entry, dict | list) for entry in node):
        return list(node)
    whole: dict[str, Any] = {}
    for entry in node:
        part = tidy(entry, depth + 1)
        if isinstance(part, dict):
            whole.update(part)
    return whole


def _is_wrapped(node: list[Any]) -> bool:
    if not node or not all(isinstance(entry, dict) and len(entry) == 1 for entry in node):
        return False
    names = {next(iter(entry)) for entry in node}
    return len(names) == 1 and next(iter(names)) in WRAPPED


def _tidy_dict(node: dict[str, Any], depth: int) -> Any:
    numbered = [key for key in node if key.isdecimal()]
    if numbered and all(key.isdecimal() or key == "count" for key in node):
        entries = [node[key] for key in sorted(numbered, key=int)]
        if _is_wrapped(entries):
            return [tidy(next(iter(entry.values())), depth + 1) for entry in entries]
    whole = {key: tidy(value, depth + 1) for key, value in node.items() if key not in numbered}
    for key in numbered:
        part = tidy(node[key], depth + 1)
        if isinstance(part, dict):
            whole.update(part)
    return whole


def content(answer: Any) -> dict[str, Any]:
    """What is inside ``fantasy_content``, tidied."""
    inside = answer.get("fantasy_content") if isinstance(answer, dict) else None
    if inside is None:
        raise UnexpectedPayloadError("Yahoo's answer has no content")
    return as_dict(tidy(inside))


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_dicts(value: Any) -> list[dict[str, Any]]:
    """The dicts of a list (an empty list may have been tidied to an empty dict)."""
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def text(node: Mapping[str, Any], key: str) -> str | None:
    value = node.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    return value.strip() or None if isinstance(value, str) else None


def number(node: Mapping[str, Any], key: str) -> float | None:
    value = node.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        found = float(value)
    except ValueError:
        return None
    return found if math.isfinite(found) else None


def whole(node: Mapping[str, Any], key: str) -> int | None:
    found = number(node, key)
    return int(found) if found is not None and found == int(found) else None


def flag(node: Mapping[str, Any], key: str) -> bool:
    """Yahoo's yes: ``1``, ``"1"`` or ``true``."""
    value = node.get(key)
    return value is True or str(value).strip() == "1"
