"""A player's practice this week, for the answers about one league's players (issue
#2576): Who is hurt and the player view. From the days
:mod:`ontheclock.waivers.practice_days` keeps of nflverse's file (CC BY 4.0)."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import FastAPI

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.models import DomainModel
from ontheclock.waivers.practice_days import EASTERN, Mark, PracticeDays, Week, player_days

ON_RESERVE = frozenset({"IR", "PUP"})
"""Out for weeks: no practice line."""


class PracticeDay(DomainModel):
    day: date
    mark: Mark


class PracticeLine(DomainModel):
    days: list[PracticeDay]
    published: datetime
    """When the newest version of the report read for this week was published."""


def has_days(app: FastAPI, season: int | None, week: int) -> bool:
    """Whether anything is kept for this week: without it Sleeper's list isn't asked for."""
    keeper: PracticeDays | None = getattr(app.state, "practice_days", None)
    return keeper is not None and week in keeper.kept.seasons.get(season or 0, {})


def practice_line(
    app: FastAPI,
    player: SleeperPlayer | None,
    season: int | None,
    week: int,
    kickoff: datetime | None,
    injury: str | None,
    now: datetime,
) -> PracticeLine | None:
    """``None`` from his kickoff on, on reserve, or when the report doesn't list him: no
    line says nothing about his health. ``player``: Sleeper's own entry for him."""
    keeper: PracticeDays | None = getattr(app.state, "practice_days", None)
    if keeper is None or season is None or player is None or player.team is None:
        return None
    if kickoff is None or now >= kickoff or player.position is None:
        return None
    if (injury or "").strip().upper() in ON_RESERVE:
        return None
    held = keeper.kept.seasons.get(season, {}).get(week, Week())
    days = player_days(
        held,
        player.name,
        player.team,
        player.position.value,
        kickoff,
        now.astimezone(EASTERN).date(),
    )
    if not days:
        return None
    return PracticeLine(
        days=[PracticeDay(day=day, mark=mark) for day, mark in days],
        published=datetime.fromisoformat(held.published[-1]),
    )
