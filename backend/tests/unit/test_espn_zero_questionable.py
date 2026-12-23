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
ZERO: dict[str, Any] = {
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


def test_exactly_at_the_edge_and_after_kickoff() -> None:
    assert _counted(_zero(KICKOFF - INACTIVES_OUT)) == pytest.approx(16.7)
    assert _counted(_zero(KICKOFF)) == pytest.approx(
        16.7
    )  # his game starting changes nothing (#893)
    assert _counted(_zero(KICKOFF + timedelta(minutes=1))) == pytest.approx(16.7)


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


def test_espns_own_number_is_kept_when_it_is_not_0() -> None:
    """Only a 0 is replaced: ESPN 8.0 after the inactives is not swapped for Sleeper's
    16.7 (it is averaged with it as before)."""
    players = [_player(1, 8.0, "QUESTIONABLE"), _player(2, 2.4), _player(3, 10.0)]
    news = _news(16.7, "Questionable", read=KICKOFF - timedelta(minutes=80))
    news.rows["s1"].stats["rec_yd"] = 167.0
    week = _week(news, **(ZERO | {"players": players}))
    assert _counted(week) == pytest.approx((8.0 + 16.7) / 2)
    assert week.players["1"].this_week != pytest.approx(16.7)
    assert week.players["1"].sleeper_number is None  # ESPN had a number: nothing to explain


def test_a_settled_zero_counts_sleepers_number_not_an_average_with_it() -> None:
    week = _zero(KICKOFF - timedelta(minutes=89))
    player = week.players["1"]
    assert player.this_week == pytest.approx(16.7)
    assert player.averaged is False


@pytest.mark.parametrize("status", ["DOUBTFUL", "OUT", "ACTIVE"])
def test_only_questionable_gets_the_both_numbers_wording(status: str) -> None:
    """A Doubtful, Out or healthy player at ESPN 0 with a Sleeper number is not
    'Questionable' (an Active one reaches the later guards)."""
    from dataclasses import replace

    from ontheclock.adapters.espn.mapping import nfl_team
    from ontheclock.alerts_push.decide import alert_for
    from ontheclock.alerts_push.store import Told

    news = _news(16.7, "Questionable", read=KICKOFF - timedelta(minutes=91))
    news.rows["s1"].stats["rec_yd"] = 167.0
    week = _week(news, **(ZERO | {"players": [_player(1, 0.0, status), _player(2, 2.4)]}))
    assert week.players["1"].sleeper_number is None  # the guard in the ESPN reader
    # The two later guards too, with the number forced on: the wording stays out.
    week.players["1"] = replace(week.players["1"], sleeper_number=16.7)
    advice = advise(week)
    assert advice.holes
    assert all("Questionable: ESPN projects 0" not in h.reason for h in advice.holes)
    team = nfl_team(1)
    assert team
    alert = alert_for(week, advice, {team: KICKOFF}, KICKOFF, 70, Told(0, frozenset(), False))
    assert alert is not None
    assert "ESPN projects 0, Sleeper" not in alert.lines[0]


def test_the_alert_line_is_exact() -> None:
    from ontheclock.adapters.espn.mapping import nfl_team
    from ontheclock.alerts_push.decide import alert_for
    from ontheclock.alerts_push.store import Told

    week = _zero(KICKOFF - timedelta(minutes=91))
    team = nfl_team(1)
    assert team
    alert = alert_for(week, advise(week), {team: KICKOFF}, KICKOFF, 70, Told(0, frozenset(), False))
    assert alert is not None
    assert (
        alert.lines[0]
        == "Player 1 is questionable: ESPN projects 0, Sleeper 16.7. Start Player 2 (+2.4)."
    )
