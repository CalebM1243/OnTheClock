"""One league's season from a person's side, and the sums over all of them. Pure.

A league counts when its season is over and it was played through. Best ball, guillotine
and one-week leagues have no normal record and are counted apart; a league never finished,
given up by week 5 or without a team of theirs is left out, and both are said."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from ontheclock.adapters.sleeper.seasons import obj, to_int
from ontheclock.waivers.elimination_sleeper import is_guillotine

Kind = Literal["counted", "apart", "playing", "left_out"]
GIVEN_UP_WEEK = 5
TAKEN_MOST = 10

Record = dict[str, Any]


def _rows(value: object) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _points(settings: Mapping[str, Any]) -> float:
    return (to_int(settings.get("fpts")) or 0) + (to_int(settings.get("fpts_decimal")) or 0) / 100


def _line(roster: Mapping[str, Any]) -> tuple[int, int, int, float]:
    settings = obj(roster.get("settings"))
    wins, losses, ties = (to_int(settings.get(k)) or 0 for k in ("wins", "losses", "ties"))
    return wins, losses, ties, _points(settings)


def my_roster(rosters: object, user_id: str) -> dict[str, Any] | None:
    for roster in _rows(rosters):
        co = roster.get("co_owners")
        if roster.get("owner_id") == user_id or (isinstance(co, list) and user_id in co):
            return roster
    return None


def kind_of(league: Mapping[str, Any], points: float, current: str) -> Kind:
    if league.get("status") != "complete":
        return "playing" if str(league.get("season")) == current else "left_out"
    settings = obj(league.get("settings"))
    last, first = to_int(settings.get("last_scored_leg")), to_int(settings.get("start_week"))
    if settings.get("best_ball") or is_guillotine(league):
        return "apart"
    if last is not None and last == (first or 1):
        return "apart"
    if points <= 0 or (last is not None and last <= GIVEN_UP_WEEK):
        return "left_out"
    return "counted"


def _playoffs(bracket: object, roster_id: int) -> tuple[bool, bool]:
    """Whether the team was in the winners' bracket, and whether it won its final."""
    games = _rows(bracket)
    made = any(roster_id in (game.get("t1"), game.get("t2")) for game in games)
    title = any(game.get("p") == 1 and game.get("w") == roster_id for game in games)
    return made, title


def record_of(
    league: Mapping[str, Any],
    rosters: object,
    bracket: object,
    picks: object,
    user_id: str,
    current: str,
) -> Record:
    """What is kept of one league."""
    base: Record = {
        "leagueId": str(league.get("league_id")),
        "season": str(league.get("season")),
        "name": str(league.get("name") or "")[:80],
    }
    mine = my_roster(rosters, user_id)
    if mine is None:
        return {**base, "kind": "left_out"}
    wins, losses, ties, points = _line(mine)
    everyone = [_line(r) for r in _rows(rosters)]
    share = wins + ties / 2
    roster_id = to_int(mine.get("roster_id")) or 0
    made, title = _playoffs(bracket, roster_id)
    taken = [
        {
            "playerId": str(p.get("player_id")),
            "name": " ".join(
                str(obj(p.get("metadata")).get(k) or "") for k in ("first_name", "last_name")
            ).strip(),
            "position": obj(p.get("metadata")).get("position"),
        }
        for p in _rows(picks)
        if to_int(p.get("roster_id")) == roster_id and not p.get("is_keeper")
    ]
    return {
        **base,
        "kind": kind_of(league, points, current),
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "points": round(points, 2),
        "teams": len(everyone),
        "place": 1 + sum((w + t / 2, p) > (share, points) for w, _l, t, p in everyone),
        "pointsPlace": 1 + sum(p > points for *_x, p in everyone),
        "playoffs": made,
        "title": title,
        "taken": taken,
    }


def _share(season: Mapping[str, Any]) -> float:
    games = season["wins"] + season["losses"] + season["ties"]
    return (season["wins"] + season["ties"] / 2) / games if games else 0.0


def totals(records: Sequence[Record]) -> dict[str, Any]:
    """The sums over the leagues that count. Titles include the leagues counted apart."""
    counted = [r for r in records if r["kind"] == "counted"]
    seasons: dict[str, dict[str, Any]] = {}
    for record in counted:
        season = seasons.setdefault(
            record["season"], {"season": record["season"], "wins": 0, "losses": 0, "ties": 0}
        )
        for key in ("wins", "losses", "ties"):
            season[key] += record[key]
    by_year = [seasons[year] for year in sorted(seasons)]
    drafted: Counter[str] = Counter()
    who: dict[str, dict[str, Any]] = {}
    for record in records:
        if record["kind"] == "left_out":
            continue
        for player in record.get("taken", []):
            drafted[player["playerId"]] += 1
            who[player["playerId"]] = player
    return {
        "seasons": by_year,
        "leagues": len(counted),
        "wins": sum(r["wins"] for r in counted),
        "losses": sum(r["losses"] for r in counted),
        "ties": sum(r["ties"] for r in counted),
        "playoffs": sum(r["playoffs"] for r in counted),
        "titles": sum(bool(r.get("title")) for r in records if r["kind"] in ("counted", "apart")),
        "best": max(by_year, key=_share)["season"] if len(by_year) > 1 else None,
        "worst": min(by_year, key=_share)["season"] if len(by_year) > 1 else None,
        "apart": sum(r["kind"] == "apart" for r in records),
        "leftOut": sum(r["kind"] == "left_out" for r in records),
        "taken": [
            {**who[player_id], "times": times}
            for player_id, times in sorted(
                drafted.items(), key=lambda item: (-item[1], who[item[0]]["name"])
            )[:TAKEN_MOST]
            if times > 1
        ],
    }
