"""Reads nflverse's depth chart files (github.com/nflverse/nflverse-data, CC BY 4.0).

They come in two shapes. Through 2024: one row per player and week (``week``,
``club_code``, ``depth_team``, ``position``, ``depth_position``). From 2025: dated
snapshots (``dt``, ``team``, ``pos_abb``, ``pos_rank``), the whole season in one file of
about 90 MB, so the rows are read one at a time and only the newest snapshot's running
backs are held. Fullbacks sit in some running back lists and are left out by position.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

NAME_LIMIT = 60


@dataclass(frozen=True)
class Backfield:
    """A team's first and second running back; ``None`` when the chart doesn't say."""

    starter: str | None
    backup: str | None
    starter_id: str | None = None
    """``espn:<number>``, from the same row as the name, for the player's picture."""
    backup_id: str | None = None


@dataclass(frozen=True)
class Chart:
    taken: str
    """The newest snapshot's date (``2026-12-24``); empty for the old weekly shape."""
    teams: dict[str, Backfield]


def _number(text: str | None) -> int | None:
    return int(text) if text is not None and text.strip().isdecimal() else None


def _site_id(row: Mapping[str, str]) -> str:
    """``espn:<number>``, or ``""`` when the row has none."""
    number = (row.get("espn_id") or "").strip()
    return f"espn:{number}" if number.isdecimal() and len(number) <= 12 else ""


def _running_back(row: Mapping[str, str]) -> tuple[str, str, int, str, str, str] | None:
    """(snapshot, team, rank, player id, name, site id) for a running back's row, else ``None``."""
    if "pos_abb" in row:
        if row["pos_abb"] != "RB":
            return None
        stamp, team, rank = row["dt"], row["team"], _number(row["pos_rank"])
        player, name = row.get("gsis_id") or row["player_name"], row["player_name"]
    else:
        if row["position"] != "RB" or row["depth_position"] not in ("RB", "HB"):
            return None
        week = _number(row["week"])
        if week is None or row.get("game_type", "REG") != "REG":
            return None
        stamp, team, rank = f"{week:02d}", row["club_code"], _number(row["depth_team"])
        player, name = row.get("gsis_id") or row["full_name"], row["full_name"]
    name = name.strip()[:NAME_LIMIT]
    if rank is None or not team or not name:
        return None
    return stamp, team, rank, player, name, _site_id(row)


def _backfield(players: list[tuple[int, str, str, str]]) -> Backfield:
    """The clear first and second: two backs sharing a place is not clear."""
    best: dict[str, tuple[int, str, str]] = {}
    for rank, player, name, site_id in players:
        if player not in best or rank < best[player][0]:
            best[player] = (rank, name, site_id)
    ranked = sorted(best.values())
    if not ranked or (len(ranked) > 1 and ranked[1][0] == ranked[0][0]):
        return Backfield(None, None)
    _, starter, starter_id = ranked[0]
    backup, backup_id = None, ""
    if len(ranked) > 1 and (len(ranked) == 2 or ranked[2][0] != ranked[1][0]):
        _, backup, backup_id = ranked[1]
    return Backfield(starter, backup, starter_id or None, backup_id or None)


def read_chart(rows: Iterable[Mapping[str, str]]) -> Chart:
    """The newest snapshot's backfields."""
    newest = ""
    found: dict[str, list[tuple[int, str, str, str]]] = {}
    snapshots = False
    for row in rows:
        back = _running_back(row)
        if back is None:
            continue
        stamp, team, rank, player, name, site_id = back
        snapshots = "pos_abb" in row
        if stamp > newest:
            newest, found = stamp, {}
        if stamp == newest:
            found.setdefault(team, []).append((rank, player, name, site_id))
    teams = {team: _backfield(players) for team, players in found.items()}
    return Chart(newest[:10] if snapshots else "", teams)
