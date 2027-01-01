"""The last week of the season is a fact for the page: it stays out of ``LiveAdvice``,
which a sealed test loads as it was."""

from __future__ import annotations

from dataclasses import fields

from ontheclock.waivers.keeping import keeping
from ontheclock.waivers.last_week import SeasonAdvice, in_last_week
from ontheclock.waivers.live import LiveAdvice


def test_only_the_pages_advice_knows_the_last_week() -> None:
    names = {f.name for f in fields(LiveAdvice)}
    assert "last_week" not in names
    assert {f.name for f in fields(SeasonAdvice)} == names | {"last_week"}


def test_a_keeper_league_still_hears_of_the_last_week() -> None:
    last = SeasonAdvice(17, (), (), (), None, None, season=2025, last_week=True)
    assert in_last_week(keeping(last))
    plain = LiveAdvice(17, (), (), (), None, None, season=2025)
    assert not in_last_week(plain)
    assert not in_last_week(keeping(plain))
