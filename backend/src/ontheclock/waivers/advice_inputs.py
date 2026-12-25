"""What the waiver advice is worked out from, as read for one Sleeper team. A module of its
own: January's test loads :mod:`ontheclock.waivers.service`, whose classes stay as they are."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.waivers.elimination_sleeper import SleeperElimination
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.news import NewsWindow
from ontheclock.waivers.small_moves import WednesdayOutlook
from ontheclock.waivers.stand_in import Source


@dataclass(frozen=True)
class AdviceInputs:
    """A Sleeper league as ``WaiverService.advice_inputs`` read it."""

    inputs: dict[str, Any]
    """The arguments of :func:`~ontheclock.waivers.live.advise`."""
    chop: SleeperElimination | None
    league: Mapping[str, Any]
    rosters: Sequence[Any]
    team: Mapping[str, Any]
    window: NewsWindow | None
    fresh: int
    source: Source
    helper: Helper | None
    forecast: WednesdayOutlook | None
    keeps: bool = False
    """The league keeps players from year to year."""
    before_week_1: bool = False
    """The regular season hasn't started."""
