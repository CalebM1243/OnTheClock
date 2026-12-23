"""Waiver moves never count a week after the league's season is over (#498)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock.trades.espn import espn_trade_league
from ontheclock.waivers import live as live_module
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.live import DEFAULT_FINAL_WEEK, LiveAdvice
from ontheclock.waivers.season_end import final_week, playoff_weeks, sleeper_season
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league  # noqa: F401

SNAPSHOT = Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json"
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("teams", "round_type", "weeks"),
    [
        (6, 0, 3),
        (6, 1, 4),
        (6, 2, 6),
        (4, 0, 2),
        (4, 1, 3),
        (8, 2, 6),
        (2, 0, 1),
        (7, 0, 3),
        (0, 0, 0),
        (1, 2, 0),
        (6, 9, 3),
    ],
)
def test_playoff_weeks(teams: int, round_type: int, weeks: int) -> None:
    assert playoff_weeks(teams, round_type) == weeks


def test_the_season_never_runs_past_the_nfl() -> None:
    assert final_week(14, 3) == 17
    assert final_week(15, 6) == 18
    assert DEFAULT_FINAL_WEEK == 17


def test_sleeper_settings() -> None:
    assert sleeper_season({}, 12) == (14, 6, 3)
    assert sleeper_season({"playoff_week_start": 0}, 12)[0] == 14
    settings = {"playoff_week_start": 15, "playoff_teams": 6, "playoff_round_type": 2}
    assert sleeper_season(settings, 12) == (14, 6, 6)
    assert sleeper_season(settings, 4) == (14, 6, 4)  # only four teams to play it


@pytest.mark.parametrize(("start", "regular"), [(1, 14), (2, 1), (18, 17), (19, 14)])
def test_sleeper_playoff_start_bounds(start: int, regular: int) -> None:
    assert sleeper_season({"playoff_week_start": start}, 12)[0] == regular


def test_sleeper_round_type_and_the_default_field_of_six() -> None:
    # Six teams by default: three rounds, and a two-week final adds one week.
    assert sleeper_season({"playoff_round_type": 1}, 12) == (14, 6, 4)
    assert sleeper_season({"playoff_round_type": 2}, 12) == (14, 6, 6)


def _real(period: int, **changes: Any) -> list[tuple[int, str, float]]:
    raw = json.loads(SNAPSHOT.read_text(encoding="utf-8")) | {"period": period} | changes
    moves = []
    for team in raw["teams"]:
        snapshot = EspnWaiverSnapshot.model_validate(raw | {"teamId": team["id"]})
        for m in espn_advice(snapshot, AT).moves:
            moves.append((team["id"], m.add.name, round(m.gain, 1)))
    return moves


def test_the_real_league_counts_only_weeks_it_still_plays() -> None:
    sent = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert sent["finalScoringPeriod"] == 17  # the extension sends ESPN's own number
    assert _real(15) == [(3, "AJ Barner", 19.7)]  # 24.1 when weeks 18 was counted too
    # Week 17 alone counts, and a move then needs 3.1 points, not 10 (Helper.floor).
    # The Chiefs D/ST would add 3.3 to 3.5 for three more teams, but a defense still
    # needs all 10: the betting-line pick says which one to play this week.
    # Team 3's quarterback is Questionable, so his 16.4 counts as 10.4 (#595).
    assert _real(17) == [(3, "Tyler Higbee", 8.3), (3, "Geno Smith", 6.7)]
    assert _real(18) == []


@pytest.mark.parametrize("period", [15, 16, 17])
def test_a_snapshot_without_the_final_period_still_works(period: int) -> None:
    # An older extension: 14 weeks and six playoff teams also end at week 17.
    assert _real(period, finalScoringPeriod=None) == _real(period)


def test_espn_two_week_rounds_come_from_the_final_period() -> None:
    raw = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    raw |= {"regularWeeks": 12, "finalScoringPeriod": 18}
    shape = espn_trade_league(EspnWaiverSnapshot.model_validate(raw), AT)
    assert (shape.regular_weeks, shape.playoff_weeks, shape.last_week) == (12, 6, 18)
    # A final period before the regular season ends makes no sense: one week a round.
    raw |= {"finalScoringPeriod": 3}
    shape = espn_trade_league(EspnWaiverSnapshot.model_validate(raw), AT)
    assert shape.last_week == 15


@pytest.mark.parametrize(
    ("settings", "end"),
    [
        ({"playoff_week_start": 15, "playoff_teams": 4}, 15),  # two rosters: one round
        ({"playoff_week_start": 15, "playoff_teams": 2, "playoff_round_type": 0}, 15),
        ({"playoff_week_start": 14, "playoff_teams": 2, "playoff_round_type": 1}, 15),
        ({"playoff_week_start": 13, "playoff_teams": 2, "playoff_round_type": 2}, 14),
        ({}, 15),  # no settings: 14 weeks, and two rosters here play one round
    ],
)
def test_a_sleeper_league_values_no_week_after_its_final(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    settings: dict[str, int],
    end: int,
) -> None:
    ends: list[int] = []
    real = live_module.advise

    def spy(**kwargs: Any) -> LiveAdvice:
        ends.append(kwargs["season_end"])
        return real(**kwargs)

    monkeypatch.setattr("ontheclock.waivers.service.advise", spy)
    record = league.responses[f"/league/{LEAGUE}"]
    record["settings"] = record["settings"] | settings

    def moves(week: int) -> list[float] | None:
        league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": week}
        with _api() as api:
            answer = api.get(ROUTE, params={"user": "me_user"})
        if answer.status_code == 409:  # a league that says where it ends is over (#813)
            assert "season ended" in answer.text
            return None
        return [m["gain"] for m in answer.json()["moves"]]

    last, after = moves(end), moves(end + 1)
    assert last is not None
    assert ends == [end] + ([] if settings else [end])
    assert after == ([] if not settings else None)  # the season is over
    # In the final only that week counts, so no gain is more than the free RB's week.
    assert all(gain <= 15.0 for gain in last)


def test_mid_season_moves_count_four_weeks(league: FakeSleeperAPI) -> None:  # noqa: F811
    record = league.responses[f"/league/{LEAGUE}"]
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 9}

    def moves(settings: dict[str, int]) -> Any:
        record["settings"] = {"waiver_type": 2, "waiver_budget": 100} | settings
        with _api() as api:
            return api.get(ROUTE, params={"user": "me_user"}).json()["moves"]

    assert moves({}) == moves({"playoff_week_start": 16, "playoff_teams": 8})
