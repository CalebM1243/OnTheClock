"""Draft-day injury status by season, read from the picks of real drafts.

A pick keeps the player's status as it stood when he was taken (see
:class:`~ontheclock.prediction.corpus.CorpusPick`), so old drafts say what was known
on their own date. One table per season: for each draft week and player, each status
seen that week and in how many drafts. The week is as fine as a corpus dates a draft.

A draft can run for weeks past the one it started in, so a pick whose news is newer
than the end of that week is left out too (and counted): it was not known then.
Picks whose status was dropped (``status_late``) or never stored (corpora before
version 4) are left out. A blank ``injury_status`` next to a ``status`` is a healthy
player; a pick with neither says nothing.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import CorpusDraft

TOP_PLAYERS = 150
"""Coverage is measured on this many players, the first off the board."""
UNDRAFTED_PICK = 200
"""Where a draft that left a player out counts him when ranking players."""
COLUMNS = (
    "week",
    "player_id",
    "name",
    "position",
    "status",
    "injury_status",
    "news_date",
    "drafts",
)


@dataclass(slots=True)
class SeasonStatuses:
    drafts: int = 0
    seen: Counter[tuple[str, str, str, str]] = field(default_factory=Counter)
    """(week, player, status, injury status) -> drafts."""
    news: dict[tuple[str, str, str, str], int] = field(default_factory=dict)
    """The latest news stamp behind each row (epoch milliseconds)."""
    players: dict[str, tuple[str, Position | None]] = field(default_factory=dict)
    picks: defaultdict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    dated: set[str] = field(default_factory=set)
    late: int = 0
    """Picks whose status was dropped for a stamp later than the draft."""
    after_week: int = 0
    """Picks left out for news from after the week the draft started."""

    def add(self, draft: CorpusDraft) -> None:
        self.drafts += 1
        week_over = None if draft.start_week is None else _week_over_ms(draft.start_week)
        for pick in draft.picks:
            self.players[pick.player_id] = (pick.name, pick.position)
            self.picks[pick.player_id].append(min(pick.pick_no, UNDRAFTED_PICK))
            self.late += pick.status_late
            if (
                draft.start_week is None
                or week_over is None
                or (pick.status is None and pick.injury_status is None)
            ):
                continue
            if pick.news_updated is not None and pick.news_updated >= week_over:
                self.after_week += 1
                continue
            key = (draft.start_week, pick.player_id, pick.status or "", pick.injury_status or "")
            self.seen[key] += 1
            self.dated.add(pick.player_id)
            if pick.news_updated is not None:
                self.news[key] = max(pick.news_updated, self.news.get(key, 0))

    def top_players(self, count: int = TOP_PLAYERS) -> list[str]:
        """The first ``count`` players by average pick. Team defenses have no injury
        status, so they are not players here."""

        def average(player: str) -> float:
            picks = self.picks[player]
            return (sum(picks) + UNDRAFTED_PICK * max(0, self.drafts - len(picks))) / self.drafts

        people = [p for p, (_, position) in self.players.items() if position is not Position.DEF]
        return sorted(people, key=lambda p: (average(p), p))[:count]

    def coverage(self) -> float:
        """The share of the top players with a dated status."""
        top = self.top_players()
        return sum(p in self.dated for p in top) / len(top) if top else 0.0


def season_statuses(drafts: Iterable[CorpusDraft]) -> dict[str, SeasonStatuses]:
    """Statuses by season. Mock drafts are left out: nobody there has to live with
    the pick, and many are run months from any season."""
    seasons: defaultdict[str, SeasonStatuses] = defaultdict(SeasonStatuses)
    for draft in drafts:
        if not draft.is_mock:
            seasons[draft.season].add(draft)
    return dict(seasons)


def write_table(path: Path, statuses: SeasonStatuses) -> int:
    """Write one season's table as CSV; returns the number of rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        for key, drafts in sorted(statuses.seen.items()):
            week, player, status, injury = key
            name, position = statuses.players[player]
            stamp = statuses.news.get(key)
            news = "" if stamp is None else _day(stamp)
            writer.writerow((week, player, name, position or "", status, injury, news, drafts))
    return len(statuses.seen)


def _week_over_ms(week: str) -> int:
    """The first millisecond (UTC) after an ISO week such as ``2026-W35``."""
    monday = date.fromisocalendar(int(week[:4]), int(week[6:]), 1) + timedelta(days=7)
    return int(datetime(monday.year, monday.month, monday.day, tzinfo=UTC).timestamp() * 1000)


def _day(epoch_ms: int) -> str:
    try:
        return datetime.fromtimestamp(epoch_ms / 1000, UTC).date().isoformat()
    except (OverflowError, ValueError, OSError):  # a stamp no calendar holds
        return ""
