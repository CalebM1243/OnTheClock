"""What the Waivers advice told a person to pick up in one week of one league (issue #2184).

Projections change, so it can't be worked out again later. Two looks are kept: the last one
before the week's claims run, and the last one of Sunday morning. A pickup a later look
drops is forgotten, unless the person has made it by then. Nothing here says how the
players did: that is read once their weeks are final.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, time
from zoneinfo import ZoneInfo

from ontheclock.lineups.record import Man

PICKUPS = 3
"""The first moves of the list: further down, each assumes all the ones before it."""
MAX_MADE = 30
EASTERN = ZoneInfo("America/New_York")
SUNDAY = 6
SUNDAY_CLOSES = time(13)
"""The early games start: from then on the Sunday look stays as it was."""


@dataclass(frozen=True)
class Pickup:
    add: Man
    drop: Man | None
    """``None``: an open spot, or somebody moved to injured reserve."""
    gain: float
    bid: int | None


@dataclass(frozen=True)
class Look:
    pickups: tuple[Pickup, ...]
    seen: datetime


@dataclass(frozen=True)
class KeptPickups:
    team_id: str
    main: Look | None
    """The last look before the claims ran (with no claim to run, before Sunday)."""
    sunday: Look | None
    roster: tuple[str, ...]
    """The team as last seen: ESPN can't be asked later."""
    made: tuple[str, ...]
    """Advised players who have since been seen on the team."""
    runs: datetime | None = None
    """When this week's first claims run, if an answer said."""
    seen: datetime | None = None


@dataclass(frozen=True)
class Seen:
    """What one Waivers answer says, as far as it is kept."""

    team_id: str
    roster: tuple[str, ...]
    pickups: tuple[Pickup, ...]
    runs: datetime | None


def seen_week(kept: KeptPickups | None, seen: Seen, now: datetime) -> KeptPickups | None:
    """``kept`` brought up to what the answer of ``now`` says. ``None``: nothing to keep."""
    if kept is not None and kept.team_id != seen.team_id:
        kept = None  # another team of this league: not the same person's record
    if kept is None:
        if not seen.pickups:
            return None
        kept = KeptPickups(seen.team_id, None, None, seen.roster, ())
    mine = set(seen.roster)
    advised = [p.add.player_id for look in (kept.main, kept.sunday) if look for p in look.pickups]
    made = tuple(dict.fromkeys([*kept.made, *(i for i in advised if i in mine)]))[:MAX_MADE]
    local = now.astimezone(EASTERN)
    main, sunday, runs = kept.main, kept.sunday, kept.runs
    if local.weekday() == SUNDAY:
        if local.time() < SUNDAY_CLOSES:
            sunday = _look(sunday, seen, made, now)
    elif runs is None or now < runs:
        main = _look(main, seen, made, now)
        runs = seen.runs
    return replace(
        kept, main=main, sunday=sunday, roster=seen.roster, made=made, runs=runs, seen=now
    )


def _look(old: Look | None, seen: Seen, made: tuple[str, ...], now: datetime) -> Look:
    """The new look, and with it the pickups already made: a player on the team is no
    longer listed, but he was advised."""
    listed = {p.add.player_id for p in seen.pickups}
    done = [] if old is None else [p for p in old.pickups if p.add.player_id in made]
    return Look((*(p for p in done if p.add.player_id not in listed), *seen.pickups), now)
