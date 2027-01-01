"""Question 6's quote file (docs/IN_SEASON_TEST_2026.md), made from two free layouts of The
Odds API's prices: one event's JSON as the API sends it, in a file named for when it was
asked for (``20261004T140000Z_<event>.json``), and CSV tables with one side of a price a row
(``event_id, commence_time, book, market, player_raw, side, line, price_american,
fetched_at``).

Over and under are paired, a player's name becomes the gsis id of who carries it on a team
playing that day, and the week is the schedule's. A price with no time it was taken is left
out. A game the JSON files priced at least half an hour before its kickoff is read from them
alone, so that a thinner table taken later doesn't stand in for them.

What comes out is private price data: never commit it."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from ontheclock.backtest.in_season.props import ANY_TD, BOOKS, EARLY_S, EASTERN, MARKETS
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
    source: str = ""
    """The file, to name it when it can't be read."""
    from_events: bool = False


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
                        str(path),
                        from_events=True,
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
                    str(path),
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
    under_only: int = 0
    replaced: set[str] = field(default_factory=set)
    """Games whose table rows were left out for the JSON files'."""
    staler: set[str] = field(default_factory=set)
    """Of those, the games whose table had a later copy a decision could have read."""

    def thinner(self) -> dict[int, tuple[int, int]]:
        """Week -> how many games' last copy a decision could read (taken :data:`EARLY_S`
        before the kickoff) lacks a book's market that an earlier such copy held, and how
        many (book, market) pairs it lacks. Counts only: no price, name or line."""
        copies: dict[tuple[int, str], dict[datetime, set[tuple[str, str]]]] = defaultdict(
            lambda: defaultdict(set)
        )
        for row in self.rows:
            taken = _when(row["snapshot_time"], "the quote file")
            kickoff = _when(row["commence_time"], "the quote file")
            if (kickoff - taken).total_seconds() >= EARLY_S:
                copies[int(row["week"]), row["event_id"]][taken].add(
                    (row["bookmaker"], row["market"])
                )
        found: dict[int, tuple[int, int]] = {}
        for (week, _), by_time in copies.items():
            *earlier, last = (pairs for _, pairs in sorted(by_time.items()))
            lacking = len(set().union(*earlier) - last)
            games, pairs = found.get(week, (0, 0))
            found[week] = (games + (lacking > 0), pairs + lacking)
        return found

    def summary(self) -> str:
        thinner = self.thinner()
        games: dict[int, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        sides: dict[tuple[int, str], list[int]] = defaultdict(lambda: [0, 0])
        for row in self.rows:
            games[int(row["week"])][row["event_id"]].add(row["snapshot_time"])
            sides[int(row["week"]), row["market"]][0 if row["under_odds"] else 1] += 1
        lines = []
        for week, found in sorted(games.items()):
            prices = sum(sum(n) for (w, _), n in sides.items() if w == week)
            times = sorted(len(t) for t in found.values())
            lines.append(
                f"week {week}: {prices} prices of {len(found)} games, "
                f"{times[0]} to {times[-1]} times a game"
            )
            thin, pairs = thinner.get(week, (0, 0))
            lines.append(
                f"  week {week}: the last copy before kickoff lacks a book's market that an "
                f"earlier copy held in {thin} of {len(found)} games ({pairs} book and market "
                "pairs, read from the earlier copy)"
            )
        for (week, market), (both, over) in sorted(sides.items()):
            lines.append(f"  week {week} {market}: {both} over and under, {over} over only")
        lines.append(f"prices with an under only, left out: {self.under_only}")
        lines.append(f"sides with no time it was taken, left out: {self.untimed}")
        lines.append(f"sides of no regular season game day, left out: {self.unscheduled}")
        lines.append(
            f"games read from the JSON files, not the tables: {len(self.replaced)} "
            f"(the table's copy was later for {len(self.staler)})"
        )
        names = ", ".join(f"{n} ({c})" for n, c in sorted(self.unmatched.items()))
        lines.append(f"names not matched to a player: {len(self.unmatched)}: {names}")
        return "\n".join(lines)


def _when(text: str, source: str) -> datetime:
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"{source}: {text!r} is not a time") from None
    if found.tzinfo is None:
        raise SystemExit(f"{source}: no time zone in {text!r}")
    return found


def _wanted(sides: Iterator[Side]) -> Iterator[tuple[Side, str]]:
    """The sides of the frozen books and markets, each with "over" or "under"."""
    for s in sides:
        side = SIDES.get(s.side.strip().lower())
        if s.book not in BOOKS or s.market not in MARKETS or side is None or not s.odds:
            continue
        if s.market == ANY_TD:
            if s.line not in ("", "0.5"):
                continue  # two or more touchdowns is another price
            s = replace(s, line="")
        if -100 < float(s.odds) < 100:
            raise SystemExit(f"{s.source}: {s.odds} is not an American price")
        yield s, side


def _read_in_time(s: Side) -> datetime | None:
    """When the price was taken, if a decision before its kickoff could read it."""
    if not s.taken or not s.commence:
        return None
    taken = _when(s.taken, s.source)
    return taken if (_when(s.commence, s.source) - taken).total_seconds() >= EARLY_S else None


def make(sides: Iterator[Side], schedule: Schedule, year: str) -> Made:
    """The quote file's rows: the frozen books and markets, over and under of one book, line
    and moment in one row."""
    made = Made([], Counter())
    found = list(_wanted(sides))
    early: dict[str, datetime] = {}
    """Game -> the latest of the JSON files' copies a decision could read."""
    for s, _ in found:
        if s.from_events and (taken := _read_in_time(s)):
            early[s.event] = max(taken, early.get(s.event, taken))
    paired: dict[tuple[str, ...], dict[str, str]] = {}
    for s, side in found:
        if s.event in early and not s.from_events:
            made.replaced.add(s.event)
            if (taken := _read_in_time(s)) and taken > early[s.event]:
                made.staler.add(s.event)
            continue
        if not s.taken:
            made.untimed += 1
            continue
        if not s.commence:
            made.unscheduled += 1
            continue
        _when(s.taken, s.source)
        day = _when(s.commence, s.source).astimezone(EASTERN).date().isoformat()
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
    made.under_only = len(paired) - len(made.rows)
    return made


def write(out: Path, rows: list[Mapping[str, str]]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
