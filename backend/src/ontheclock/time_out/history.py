"""What each player missed in the last five seasons and why, from nflverse weekly rosters,
snap counts and injury reports (issue #2718). Written by ``ontheclock time-out history``
into one packed file the server reads; the server never fetches nflverse for it.

A season is a string with one letter a week:

* ``P`` played (a snap on offence, defence or special teams);
* ``H`` missed hurt: the injury report named a body part and he was inactive, on reserve,
  or listed out or doubtful; or he was on injured reserve or the unable-to-perform list;
* ``O`` missed, and nothing says he was hurt (suspended, rested, not dressed, no report);
* ``D`` dressed and never came on, with no injury said: not a game missed;
* ``B`` his club's week off;
* ``-`` not on a club (practice squad, released, retired, not in the league).

Only regular seasons, and only quarterbacks, backs, receivers, tight ends and kickers.
A player whose snaps can't be told apart (no id in the snap files) has no history at all.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ontheclock.domain.nfl import normalize_team
from ontheclock.nflverse.cache import Cache
from ontheclock.time_out.parts import LABELS, part_of

TABLES = ("injuries", "weekly_rosters", "snap_counts")
SEASONS = 5
FILE = Path(__file__).with_name("history.json.gz")
"""The packed file the server ships with."""
POSITIONS = ("QB", "RB", "FB", "WR", "TE", "K")
ON_ROSTER = frozenset({"ACT", "INA", "RES", "EXE"})
HURT_RESERVE = frozenset({"R01", "R04", "R48"})
"""Injured reserve, unable to perform, and reserve with a return: hurt even with no report."""
RECENT_REPORT = 2
"""A player on reserve drops off the report: one this many weeks back still names it."""

Rows = Iterable[Mapping[str, str]]


@dataclass
class _Player:
    sleeper: str = ""
    espn: str = ""
    pfr: str = ""
    roster: dict[int, tuple[str, str, str]] = field(default_factory=dict)
    """By week: club, status, the status's code."""
    reports: dict[int, tuple[str, str]] = field(default_factory=dict)
    """By week: the injury's words and the report's verdict."""


@dataclass(frozen=True)
class Season:
    weeks: str
    injuries: tuple[tuple[str, int, int], ...]
    """Body part (``""``: not named), first and last week missed with it."""


def _team(code: str) -> str:
    return normalize_team(code) or code


def _rosters(rows: Rows) -> dict[str, _Player]:
    players: dict[str, _Player] = {}
    for row in rows:
        if row["game_type"] != "REG" or row["position"] not in POSITIONS or not row["gsis_id"]:
            continue
        found = players.setdefault(row["gsis_id"], _Player())
        found.sleeper = row.get("sleeper_id") or found.sleeper
        found.espn = row.get("espn_id") or found.espn
        found.pfr = row.get("pfr_id") or found.pfr
        code = row.get("status_description_abbr", "")
        found.roster[int(row["week"])] = (_team(row["team"]), row["status"], code)
    return players


def _snaps(rows: Rows) -> tuple[dict[str, set[int]], set[tuple[str, int]]]:
    """The weeks each club played, and who had a snap when."""
    clubs: dict[str, set[int]] = {}
    played: set[tuple[str, int]] = set()
    for row in rows:
        if row["game_type"] != "REG":
            continue
        week = int(row["week"])
        clubs.setdefault(_team(row["team"]), set()).add(week)
        kinds = ("offense_snaps", "defense_snaps", "st_snaps")
        if any(float(row.get(kind) or 0) > 0 for kind in kinds):
            played.add((row["pfr_player_id"], week))
    return clubs, played


def _reports(rows: Rows, players: Mapping[str, _Player]) -> None:
    for row in rows:
        player = players.get(row["gsis_id"])
        words = row["report_primary_injury"] or row["practice_primary_injury"]
        if player is not None and words and row.get("game_type", "REG") == "REG":
            player.reports[int(row["week"])] = (words, row.get("report_status", ""))


def _hurt(player: _Player, week: int, status: str, code: str) -> bool:
    words, verdict = player.reports.get(week, ("", ""))
    if words and part_of(words) is not None:
        return status != "ACT" or verdict in ("Out", "Doubtful")
    if status != "RES":
        return False
    if code in HURT_RESERVE:
        return True
    return _before(player, week) is not None


def _before(player: _Player, week: int) -> str | None:
    for earlier in range(week - 1, week - 1 - RECENT_REPORT, -1):
        part = part_of(player.reports.get(earlier, ("", ""))[0])
        if part is not None:
            return part
    return None


def _letter(
    player: _Player,
    week: int,
    clubs: Mapping[str, set[int]],
    played: set[tuple[str, int]],
) -> str:
    at = player.roster.get(week)
    if at is None:
        # A club's week off can have no roster row: his club is the last one seen.
        seen = [w for w in player.roster if w < week]
        last = player.roster[max(seen)] if seen else None
        return "B" if last and last[1] in ON_ROSTER and week not in clubs.get(last[0], ()) else "-"
    team, status, code = at
    if status not in ON_ROSTER:
        return "-"
    if week not in clubs.get(team, ()):
        return "B"
    if (player.pfr, week) in played:
        return "P"
    if _hurt(player, week, status, code):
        return "H"
    return "D" if status == "ACT" else "O"


def _injuries(player: _Player, weeks: str) -> tuple[tuple[str, int, int], ...]:
    """Each stretch of games missed hurt. A week off doesn't end a stretch; another body
    part starts a new one."""
    found: list[list[object]] = []
    running = False
    for week, letter in enumerate(weeks, start=1):
        if letter == "B":
            continue
        if letter != "H":
            running = False
            continue
        part = part_of(player.reports.get(week, ("", ""))[0]) or _before(player, week) or ""
        if running and (not part or found[-1][0] in ("", part)):
            found[-1][0] = found[-1][0] or part
            found[-1][2] = week
        else:
            found.append([part, week, week])
        running = True
    return tuple((str(p), int(a), int(b)) for p, a, b in found)  # type: ignore[call-overload]


def espn_ids(rosters: Rows) -> dict[str, str]:
    """ESPN's number to Sleeper's, as nflverse's own rosters pair them."""
    return {p.espn: p.sleeper for p in _rosters(rosters).values() if p.espn and p.sleeper}


def season_history(rosters: Rows, snaps: Rows, injuries: Rows) -> dict[str, Season | None]:
    """By Sleeper id: one season of each player who was on a club in it; ``None`` for one
    whose snaps can't be told."""
    players = _rosters(rosters)
    clubs, played = _snaps(snaps)
    _reports(injuries, players)
    last = max((max(w) for w in clubs.values()), default=0)
    out: dict[str, Season | None] = {}
    for player in players.values():
        if not player.sleeper:
            continue
        if not player.pfr and any(at[1] in ON_ROSTER for at in player.roster.values()):
            out[player.sleeper] = None
            continue
        weeks = "".join(_letter(player, w, clubs, played) for w in range(1, last + 1))
        if any(letter in "PHOD" for letter in weeks):
            out[player.sleeper] = Season(weeks, _injuries(player, weeks))
        else:
            out.setdefault(player.sleeper, Season("", ()))
    return out


Table = dict[str, dict[int, Season]]
"""By Sleeper id, then season; a player on a roster with no game has no season."""


def table(by_season: Mapping[int, Mapping[str, Season | None]]) -> Table:
    unsure = {who for rows in by_season.values() for who, s in rows.items() if s is None}
    out: Table = {}
    for year, rows in sorted(by_season.items()):
        for who, season in rows.items():
            if season is not None and who not in unsure:
                seasons = out.setdefault(who, {})
                if season.weeks:
                    seasons[year] = season
    return out


def packed(found: Table, espn: Mapping[str, str], seasons: Sequence[int]) -> bytes:
    """The file's bytes: the same seasons always give the same bytes."""
    body = {
        "first": min(seasons),
        "last": max(seasons),
        "espn": {number: who for number, who in espn.items() if who in found},
        "players": {
            who: {str(y): [s.weeks, [list(i) for i in s.injuries]] for y, s in rows.items()}
            for who, rows in found.items()
        },
    }
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return gzip.compress(text.encode(), compresslevel=9, mtime=0)


def build(root: Path, last: int) -> tuple[Table, dict[str, str], range]:
    cache = Cache(root)
    seasons = range(last - SEASONS + 1, last + 1)
    by_season = {
        year: season_history(
            cache.rows("weekly_rosters", year),
            cache.rows("snap_counts", year),
            cache.rows("injuries", year),
        )
        for year in seasons
    }
    espn: dict[str, str] = {}
    for year in seasons:
        espn.update(espn_ids(cache.rows("weekly_rosters", year)))
    return table(by_season), espn, seasons


@dataclass(frozen=True)
class History:
    first: int
    last: int
    players: Table
    espn: Mapping[str, str]


def read(path: Path) -> History | None:
    """``None`` for a file that isn't there or can't be read: the view leaves the block out."""
    try:
        body = json.loads(gzip.decompress(path.read_bytes()))
        players = {
            who: {
                int(year): Season(weeks, tuple((str(p), int(a), int(b)) for p, a, b in found))
                for year, (weeks, found) in rows.items()
            }
            for who, rows in body["players"].items()
        }
        espn = {str(number): str(who) for number, who in body["espn"].items()}
        return History(int(body["first"]), int(body["last"]), players, espn)
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError):
        return None


@lru_cache(maxsize=1)
def held(path: Path) -> History | None:
    """:func:`read`, once."""
    return read(path)


def label(part: str) -> str:
    return LABELS.get(part, "Not named")
