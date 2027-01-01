"""The league's last week, told beside the advice. A module of its own: January's test loads
:mod:`ontheclock.waivers.live`, whose classes stay as they are."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any

from ontheclock.waivers.live import LiveAdvice


@dataclass(frozen=True)
class SeasonAdvice(LiveAdvice):
    """The live page's advice."""

    last_week: bool = False
    """This is the last week of the league's season."""


def with_last_week(advice: LiveAdvice, inputs: Mapping[str, Any]) -> SeasonAdvice:
    """``advice``, knowing whether its week is the season's last. ``inputs``: what
    :func:`~ontheclock.waivers.live.advise` was asked with."""
    return SeasonAdvice(
        **{f.name: getattr(advice, f.name) for f in fields(LiveAdvice)},
        last_week=inputs["week"] >= inputs["season_end"],
    )


def in_last_week(advice: LiveAdvice) -> bool:
    return isinstance(advice, SeasonAdvice) and advice.last_week
