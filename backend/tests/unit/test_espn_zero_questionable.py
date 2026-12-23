"""ESPN projects 0 for a Questionable player Sleeper still projects (issue #809): once
the inactive list is out and Sleeper was read after it, Sleeper's number counts."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from ontheclock.lineups.advice import advise
from ontheclock.waivers.live import INACTIVES_OUT
from tests.unit.test_espn_sleeper_word import (
    KICKOFF,
    _counted,
    _news,
    _player,
    _week,
)

SCORING = [{"statId": 42, "points": 0.1}]
ZERO = {
    "scoringItems": SCORING,
    "players": [_player(1, 0.0, "QUESTIONABLE"), _player(2, 2.4), _player(3, 10.0)],
}


def _zero(read: Any, number: float | None = 16.7, tag: str | None = "Questionable") -> Any:
    news = _news(number, tag, read=read)
    if number:
        news.rows["s1"].stats["rec_yd"] = number * 10
    return _week(news, **ZERO)


def test_sleepers_number_counts_after_the_inactives() -> None:
    week = _zero(KICKOFF - timedelta(minutes=89))
    assert _counted(week) == pytest.approx(16.7)
    advice = advise(week)
    assert advice.holes == ()
    assert advice.changes == ()
    assert advice.best[0][1] == "1"


def test_before_the_inactives_he_stays_0_and_the_reason_names_both() -> None:
    week = _zero(KICKOFF - timedelta(minutes=91))
    assert _counted(week) == 0.0
    [hole] = advise(week).holes
    assert hole.reason == "Questionable: ESPN projects 0, Sleeper 16.7"


def test_exactly_at_the_edge() -> None:
    assert _counted(_zero(KICKOFF - INACTIVES_OUT)) == pytest.approx(16.7)
    assert _counted(_zero(KICKOFF)) == 0.0


@pytest.mark.parametrize("status", ["OUT", "DOUBTFUL", "INJURY_RESERVE"])
def test_out_doubtful_and_reserve_are_unchanged(status: str) -> None:
    news = _news(16.7, "Questionable", read=KICKOFF - timedelta(minutes=30))
    news.rows["s1"].stats["rec_yd"] = 167.0
    week = _week(news, **(ZERO | {"players": [_player(1, 0.0, status), _player(2, 2.4)]}))
    assert _counted(week) == 0.0


@pytest.mark.parametrize("number", [0.0, None])
def test_sleeper_at_0_or_no_number_stays_0(number: float | None) -> None:
    week = _zero(KICKOFF - timedelta(minutes=30), number)
    assert _counted(week) == 0.0
    [hole] = advise(week).holes
    assert "Sleeper 16.7" not in hole.reason


def test_without_scoring_rules_he_stays_0() -> None:
    news = _news(16.7, read=KICKOFF - timedelta(minutes=30))
    week = _week(news, **(ZERO | {"scoringItems": None}))
    assert _counted(week) == 0.0


def test_the_alert_names_both_numbers() -> None:
    from ontheclock.adapters.espn.mapping import nfl_team
    from ontheclock.alerts_push.decide import alert_for
    from ontheclock.alerts_push.store import Told

    week = _zero(KICKOFF - timedelta(minutes=91))
    advice = advise(week)
    team = nfl_team(1)
    assert team
    alert = alert_for(week, advice, {team: KICKOFF}, KICKOFF, 70, Told(0, frozenset(), False))
    assert alert is not None
    assert "ESPN projects 0, Sleeper 16.7" in alert.lines[0]


def test_no_alert_to_bench_him_once_sleeper_settles_it() -> None:
    from ontheclock.adapters.espn.mapping import nfl_team
    from ontheclock.alerts_push.decide import alert_for
    from ontheclock.alerts_push.store import Told

    week = _zero(KICKOFF - timedelta(minutes=80))
    team = nfl_team(1)
    assert team
    assert (
        alert_for(week, advise(week), {team: KICKOFF}, KICKOFF, 40, Told(0, frozenset(), False))
        is None
    )
