"""The season's dates (issue #2983)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.season_dates import SeasonDate, espn_dates, sleeper_dates, week_ends
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import ScheduledGame
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install

EASTERN = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 1, tzinfo=UTC)
# Week 1 ends Mon 14 Sep 2026; each later week a week on, over the change to winter time.
ENDS = {
    week: datetime(2026, 9, 14, 20, 15, tzinfo=EASTERN) + timedelta(weeks=week - 1)
    for week in range(1, 19)
}


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _sleeper(draft: int | None = None, **settings: float) -> dict[str, SeasonDate]:
    league = {"settings": {"playoff_week_start": 15, "playoff_teams": 6, **settings}}
    return {row.key: row for row in sleeper_dates(league, draft, ENDS)}


def test_a_week_is_its_last_kickoff_across_winter_time() -> None:
    games = [
        ScheduledGame(9, "KC", "BUF", datetime(2026, 11, 8, 13, tzinfo=EASTERN), None, None),
        ScheduledGame(9, "NYJ", "NE", datetime(2026, 11, 9, 20, 15, tzinfo=EASTERN), None, None),
        ScheduledGame(19, "KC", "BUF", datetime(2027, 1, 16, 16, tzinfo=EASTERN), None, None),
    ]
    ends = week_ends(games)
    assert list(ends) == [9]
    assert ends[9].astimezone(UTC) == datetime(2026, 11, 10, 1, 15, tzinfo=UTC)
    assert ENDS[1].utcoffset() != ENDS[11].utcoffset()


def test_a_sleeper_league_in_order() -> None:
    draft = datetime(2026, 9, 1, 19, tzinfo=UTC)
    rows = sleeper_dates(
        {
            "settings": {
                "playoff_week_start": 15,
                "playoff_teams": 6,
                "trade_deadline": 11,
                "waiver_day_of_week": 2,
                "playoff_round_type": 0,
            }
        },
        _ms(draft),
        ENDS,
    )
    assert [r.key for r in rows] == [
        "draft",
        "pickups",
        "deadline",
        "regular_end",
        "playoffs-1",
        "playoffs-2",
        "final",
    ]
    by = {r.key: r for r in rows}
    assert by["draft"].at == draft
    assert by["pickups"].note == "Wednesdays, early in the morning"
    assert (by["deadline"].last_week, by["deadline"].week_ends) == (11, ENDS[11])
    assert by["regular_end"].last_week == 14
    assert (by["final"].label, by["final"].first_week, by["final"].last_week) == (
        "Championship",
        17,
        17,
    )


def test_two_week_rounds_and_a_two_week_final() -> None:
    both = _sleeper(playoff_teams=4, playoff_round_type=2)
    assert (both["playoffs-1"].first_week, both["playoffs-1"].last_week) == (15, 16)
    assert (both["final"].first_week, both["final"].last_week) == (17, 18)
    final = _sleeper(playoff_teams=4, playoff_round_type=1)
    assert (final["final"].first_week, final["final"].last_week) == (16, 17)


def test_no_deadline_trades_off_and_nothing_said() -> None:
    assert _sleeper(trade_deadline=99)["deadline"].label == "No trade deadline"
    assert _sleeper(disable_trades=1)["deadline"].label == "Trades are switched off"
    assert "deadline" not in _sleeper()


def test_no_playoffs() -> None:
    for settings in ({"playoff_week_start": 0}, {"playoff_teams": 0}, {"type": 3}):
        rows = _sleeper(**settings)
        assert rows["playoffs-1"].label == "No playoffs"
        assert "final" not in rows


def test_a_league_that_says_nothing_has_no_dates() -> None:
    assert sleeper_dates({}, None, ENDS) == []


def test_without_a_schedule_the_week_is_still_said() -> None:
    [end, *_] = sleeper_dates({"settings": {"playoff_week_start": 15}}, None, {})
    assert (end.last_week, end.week_ends) == (14, None)


def _espn(**fields: Any) -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(
        {
            "season": 2026,
            "period": 11,
            "teamId": 1,
            "lineupSlotCounts": {"0": 1},
            "teams": [{"id": 1, "players": []}],
            "players": [],
            "regularWeeks": 14,
            "playoffTeams": 4,
            "finalScoringPeriod": 17,
            **fields,
        }
    )


def _espn_rows(
    snapshot: EspnWaiverSnapshot, page: EspnLeague | None = None, draft: int | None = None
) -> dict[str, SeasonDate]:
    return {r.key: r for r in espn_dates(snapshot, page, draft, ENDS, NOW)}


def test_espn_gives_moments_and_the_next_claims_run() -> None:
    deadline = datetime(2026, 11, 25, 17, tzinfo=UTC)
    run = datetime(2026, 11, 4, 8, tzinfo=UTC)
    players = [
        {"id": 1, "fullName": "A", "defaultPositionId": 2, "waiverProcessDate": _ms(run)},
        {"id": 2, "fullName": "B", "defaultPositionId": 2, "waiverProcessDate": _ms(NOW) - 1},
    ]
    rows = _espn_rows(_espn(tradeDeadline=_ms(deadline), players=players))
    assert rows["deadline"].at == deadline
    assert rows["pickups"].at == run


def test_espn_no_deadline_is_said_and_an_unknown_one_left_out() -> None:
    assert _espn_rows(_espn(tradeDeadline=0))["deadline"].label == "No trade deadline"
    assert "deadline" not in _espn_rows(_espn())


def test_espn_rounds_split_by_the_last_scoring_period() -> None:
    one = _espn_rows(_espn(finalScoringPeriod=16))
    assert (one["playoffs-1"].last_week, one["final"].last_week) == (15, 16)
    two = _espn_rows(_espn(finalScoringPeriod=18))
    assert (two["playoffs-1"].first_week, two["playoffs-1"].last_week) == (15, 16)
    # Three weeks for two rounds: which round is long isn't known.
    unknown = _espn_rows(_espn())
    assert "playoffs-1" not in unknown
    assert (unknown["final"].first_week, unknown["final"].last_week) == (None, 17)


def test_espn_rounds_from_the_league_page() -> None:
    page = EspnLeague.model_validate(
        {
            "id": 1,
            "seasonId": 2026,
            "settings": {
                "scheduleSettings": {
                    "matchupPeriodCount": 14,
                    "playoffTeamCount": 4,
                    "matchupPeriodLength": 1,
                    "playoffMatchupPeriodLength": 1,
                    "variablePlayoffMatchupPeriodLength": True,
                    "playoffMatchupPeriodLengthByRound": {"1": 1, "2": 2},
                }
            },
        }
    )
    rows = _espn_rows(_espn(), page)
    assert rows["playoffs-1"].last_week == 15
    assert (rows["final"].first_week, rows["final"].last_week) == (16, 17)


def test_espn_knockout_and_two_week_matchups() -> None:
    assert _espn_rows(_espn(leagueType=6))["playoffs-1"].label == "No playoffs"
    page = EspnLeague.model_validate(
        {
            "id": 1,
            "seasonId": 2026,
            "settings": {"scheduleSettings": {"matchupPeriodLength": 2}},
        }
    )
    assert "regular_end" not in _espn_rows(_espn(), page)


def test_the_route_sends_the_dates_and_the_league_name(fake_sleeper: FakeSleeperAPI) -> None:
    install(
        fake_sleeper,
        name="  Sunday Club ",
        draft_id="77",
        settings={"playoff_week_start": 15, "playoff_teams": 4, "trade_deadline": 11},
    )
    fake_sleeper.responses["/draft/77"] = {
        "draft_id": "77",
        "type": "snake",
        "status": "pre_draft",
        "season": "2026",
        "start_time": _ms(datetime(2026, 9, 1, 19, tzinfo=UTC)),
        "settings": {"teams": 4, "rounds": 15},
    }
    with TestClient(create_app(Settings(environment="test"))) as api:
        body = api.get(f"{ROUTE}/rules").json()
    assert (body["season"], body["leagueName"]) == (2026, "Sunday Club")
    assert [r["key"] for r in body["dates"]][:3] == ["draft", "deadline", "regular_end"]
    assert body["dates"][0]["at"].startswith("2026-09-01T19:00")


def test_a_draft_that_cannot_be_read_leaves_the_rest(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper, draft_id="999")
    with TestClient(create_app(Settings(environment="test"))) as api:
        response = api.get(f"{ROUTE}/rules")
    assert response.status_code == 200, response.text
    assert "draft" not in [r["key"] for r in response.json()["dates"]]
