"""Question 6's quote file (docs/IN_SEASON_TEST_2026.md), made from two free layouts of The
Odds API's prices: one event's JSON as the API sends it, in a file named for when it was
asked for (``20261004T140000Z_<event>.json``), and CSV tables with one side of a price a row
(``event_id, commence_time, book, market, player_raw, side, line, price_american,
fetched_at``).

Over and under are paired, a player's name becomes the gsis id of who carries it on a team
playing that day, and the week is the schedule's. A price with no time it was taken is left
out. What comes out is private price data: never commit it."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from ontheclock.backtest.in_season.props import BOOKS, EASTERN, MARKETS
from ontheclock.domain.nfl import name_key, normalize_team

COLUMNS = (
    "season",
    "week",
    "event_id",
    "bookmaker",
    "market",
    "player_id",
    "line",
    "over_odds",
    "under_odds",
    "commence_time",
    "snapshot_time",
)
EVENT_FILE = re.compile(r"(\d{8}T\d{6}Z)_(\w+)\.json")
SKILL = ("QB", "RB", "FB", "WR", "TE")
MAX_FILE_BYTES = 64 * 1024 * 1024
SIDES = {"over": "over", "yes": "over", "under": "under", "no": "under"}


@dataclass(frozen=True)
class Side:
    event: str
    commence: str
    book: str
    market: str
    player: str
    """The name as the book writes it."""
    team: str | None
    side: str
    line: str
    odds: str
    taken: str


def _line(value: object) -> str:
    return "" if value is None or value == "" else f"{float(str(value)):g}"


def event_sides(folder: Path) -> Iterator[Side]:
    """The sides of every price in the folder's event files."""
    for path in sorted(folder.glob("*.json")):
        named = EVENT_FILE.fullmatch(path.name)
        if named is None:
            raise SystemExit(f"{path}: expected <YYYYmmddTHHMMSSZ>_<event id>.json")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise SystemExit(f"{path} is too large")
        taken = datetime.strptime(named[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).isoformat()
        event = json.loads(path.read_text("utf-8"))
        for book in event.get("bookmakers") or ():
            for market in book.get("markets") or ():
                for outcome in market.get("outcomes") or ():
                    yield Side(
                        str(event["id"]),
                        event["commence_time"],
                        book["key"],
                        market["key"],
                        str(outcome.get("description") or ""),
                        None,
                        str(outcome.get("name") or ""),
                        _line(outcome.get("point")),
                        str(outcome.get("price") or ""),
                        taken,
                    )


def table_sides(folder: Path) -> Iterator[Side]:
    """The sides of every row in the folder's tables."""
    needed = {"event_id", "commence_time", "book", "market", "side", "line", "price_american"}
    for path in sorted(folder.glob("*.csv")):
        if path.stat().st_size > MAX_FILE_BYTES:
            raise SystemExit(f"{path} is too large")
        with path.open(newline="", encoding="utf-8") as handle:
            rows = csv.DictReader(handle)
            if missing := needed - set(rows.fieldnames or ()):
                raise SystemExit(f"{path}: no column {', '.join(sorted(missing))}")
            for row in rows:
                yield Side(
                    row["event_id"],
                    row["commence_time"] or "",
                    row["book"],
                    row["market"],
                    row.get("player_raw") or row.get("player") or "",
                    normalize_team(row.get("team")),
                    row["side"],
                    _line(row["line"]),
                    row["price_american"],
                    row.get("fetched_at") or "",
                )


@dataclass
class Schedule:
    """The season's games and rosters, to place a quote and to name its player."""

    weeks: dict[str, int] = field(default_factory=dict)
    """Eastern date -> week."""
    playing: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    """Eastern date -> teams."""
    players: dict[tuple[int, str], set[tuple[str, str, str]]] = field(
        default_factory=lambda: defaultdict(set)
    )
    """(week, name) -> (gsis id, team, position)."""

    @classmethod
    def read(cls, games: Path, nflverse: Path, year: str) -> Schedule:
        found = cls()
        roster = nflverse / "weekly_rosters" / f"roster_weekly_{year}.csv"
        for path in (games, roster):
            if not path.is_file():
                raise SystemExit(f"missing {path}")
        with games.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if row["season"] == year and row["game_type"] == "REG" and row["gameday"]:
                    found.weeks[row["gameday"]] = int(row["week"])
                    for code in (row["home_team"], row["away_team"]):
                        if team := normalize_team(code):
                            found.playing[row["gameday"]].add(team)
        with roster.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                team = normalize_team(row["team"])
                if row["game_type"] != "REG" or not row["gsis_id"] or team is None:
                    continue
                last = row.get("last_name") or ""
                names = {row["full_name"], f"{row.get('football_name') or ''} {last}"}
                for name in names:
                    found.players[int(row["week"]), name_key(name)].add(
                        (row["gsis_id"], team, row["position"])
                    )
        return found

    def player(self, week: int, day: str, name: str, team: str | None) -> str | None:
        """The one player of that name on a team playing that day; ``None``: nobody, or
        more than one even among those who carry and catch the ball."""
        found = {
            p for p in self.players.get((week, name_key(name)), ()) if p[1] in self.playing[day]
        }
        if len({p[0] for p in found}) > 1 and team:
            found = {p for p in found if p[1] == team} or found
        if len({p[0] for p in found}) > 1:
            found = {p for p in found if p[2] in SKILL}
        ids = {p[0] for p in found}
        return ids.pop() if len(ids) == 1 else None


@dataclass
class Made:
    rows: list[dict[str, str]]
    unmatched: Counter[str]
    """Names no one player could be found for, by how many prices."""
    untimed: int = 0
    unscheduled: int = 0

    def summary(self) -> str:
        games: dict[int, set[str]] = defaultdict(set)
        prices: Counter[int] = Counter()
        for row in self.rows:
            games[int(row["week"])].add(row["event_id"])
            prices[int(row["week"])] += 1
        lines = [f"week {w}: {prices[w]} prices of {len(games[w])} games" for w in sorted(games)]
        lines.append(f"sides with no time it was taken, left out: {self.untimed}")
        lines.append(f"sides of no regular season game day, left out: {self.unscheduled}")
        names = ", ".join(f"{n} ({c})" for n, c in sorted(self.unmatched.items()))
        lines.append(f"names not matched to a player: {len(self.unmatched)}: {names}")
        return "\n".join(lines)


def make(sides: Iterator[Side], schedule: Schedule, year: str) -> Made:
    """The quote file's rows: the frozen books and markets, over and under of one book, line
    and moment in one row."""
    made = Made([], Counter())
    paired: dict[tuple[str, ...], dict[str, str]] = {}
    for s in sides:
        side = SIDES.get(s.side.strip().lower())
        if s.book not in BOOKS or s.market not in MARKETS or side is None or not s.odds:
            continue
        if not s.taken:
            made.untimed += 1
            continue
        if not s.commence:
            made.unscheduled += 1
            continue
        kickoff = datetime.fromisoformat(s.commence.replace("Z", "+00:00"))
        day = kickoff.astimezone(EASTERN).date().isoformat()
        week = schedule.weeks.get(day)
        if week is None:
            made.unscheduled += 1
            continue
        player = schedule.player(week, day, s.player, s.team)
        if player is None:
            made.unmatched[s.player] += 1
            continue
        key = (s.event, s.book, s.market, player, s.line, s.taken)
        row = paired.get(key)
        if row is None:
            row = paired[key] = dict.fromkeys(COLUMNS, "") | {
                "season": year,
                "week": str(week),
                "event_id": s.event,
                "bookmaker": s.book,
                "market": s.market,
                "player_id": player,
                "line": s.line,
                "commence_time": s.commence,
                "snapshot_time": s.taken,
            }
        row[f"{side}_odds"] = s.odds
    made.rows = [row for _, row in sorted(paired.items()) if row["over_odds"]]
    return made


def write(out: Path, rows: list[Mapping[str, str]]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
