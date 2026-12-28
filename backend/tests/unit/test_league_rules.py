"""A league's rules in plain words (issue #2038)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.league_facts import espn_facts, sleeper_facts
from ontheclock.league_rules import Facts, different, per_yard, rules
from ontheclock.main import create_app
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit.test_api_swap_espn import WAIVERS as ESPN_WAIVERS
from tests.unit.test_api_swap_espn import _body as espn_body

READ = datetime(2026, 11, 22, 18, 0, tzinfo=UTC)
SPOTS = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", "BN", "BN"]
SCORING = {
    "pass_yd": 0.04,
    "pass_td": 4.0,
    "pass_int": -1.0,
    "rush_yd": 0.1,
    "rec": 1.0,
    "rec_yd": 0.1,
    "fum_lost": -2.0,
    "xpm": 1.0,
    "sack": 1.0,
    "pts_allow_0": 10.0,
    "pts_allow_1_6": 7.0,
    "pts_allow_14_20": 0.0,
    "bonus_rec_wr": 0.0,
}


def _sleeper(
    scoring: dict[str, float] | None = None,
    slots: list[str] | None = None,
    **settings: float,
) -> dict[str, Any]:
    return {
        "roster_positions": SPOTS if slots is None else slots,
        "scoring_settings": SCORING if scoring is None else scoring,
        "settings": {"playoff_week_start": 15, "playoff_teams": 6, **settings},
    }


def _words(facts: Facts) -> dict[str, dict[str, str]]:
    return {g.title: {r.label: r.value for r in g.rows} for g in rules(facts)}


@pytest.mark.parametrize(
    ("rate", "words"),
    [
        (0.04, "1 point for each 25 yards"),
        (0.05, "1 point for each 20 yards"),
        (0.1, "1 point for each 10 yards"),
        (0.03, "3 points for each 100 yards"),
        (-0.1, "-1 point for each 10 yards"),
        (1.0, "1 point for each yard"),
    ],
)
def test_a_rate_per_yard_reads_as_yards_per_point(rate: float, words: str) -> None:
    assert per_yard(rate, "yard") == words


def test_a_plain_league_reads_in_plain_words() -> None:
    facts = sleeper_facts(_sleeper(reserve_slots=2, waiver_type=2, waiver_budget=100))
    words = _words(facts)
    assert words["Lineup"]["Running back"] == "2"
    assert words["Lineup"]["Injured reserve"] == "2"
    assert words["Passing"] == {
        "Passing yards": "1 point for each 25 passing yards",
        "Passing touchdown": "4 points",
        "Interception thrown": "-1 point",
    }
    assert words["Defense"]["By points allowed"] == "0: 10, 1 to 6: 7, 14 to 20: 0"
    assert "Wide receiver catch, extra" not in words["Catching"]
    assert words["Pickups"]["Bidding money for the season"] == "$100"
    assert words["Season"]["Playoffs start"] == "Week 15"
    assert different(facts) == []


def test_claim_day_deadline_review_and_median() -> None:
    facts = sleeper_facts(
        _sleeper(
            waiver_type=0,
            waiver_day_of_week=2,
            trade_deadline=11,
            trade_review_days=1,
            league_average_match=1,
            playoff_round_type=2,
            playoff_seed_type=1,
        )
    )
    words = _words(facts)
    assert words["Pickups"]["Claims run"] == "Wednesdays, early in the morning"
    assert words["Trades"] == {
        "Trade deadline": "After week 11's last game",
        "Time to review a trade": "1 day",
    }
    assert words["Season"]["Playoff rounds"] == "Two weeks each"
    assert words["Season"]["Matchups"] == "Seeds are set again after each round"
    assert "Middle score" in words["Season"]
    assert different(facts) == ["Each week you also play the league's middle score."]


def test_trades_switched_off_and_no_deadline() -> None:
    assert _words(sleeper_facts(_sleeper(disable_trades=1)))["Trades"] == {"Trades": "Switched off"}
    assert _words(sleeper_facts(_sleeper(trade_deadline=0)))["Trades"] == {"Trade deadline": "None"}


def test_what_is_different_is_at_most_four_biggest_first() -> None:
    scoring = {**SCORING, "rec": 0.0, "bonus_rec_te": 0.5, "pass_td": 6.0, "pass_yd": 0.05}
    slots = [*SPOTS, "SUPER_FLEX", "LB"]
    assert different(sleeper_facts(_sleeper(scoring, slots))) == [
        "Catches score nothing.",
        "Tight ends get 0.5 points extra for a catch.",
        "Two quarterbacks can start.",
        "A passing touchdown is worth 6 points.",
    ]


def test_half_catch_is_usual_and_a_third_is_not() -> None:
    assert different(sleeper_facts(_sleeper({**SCORING, "rec": 0.5}))) == []
    assert different(sleeper_facts(_sleeper({**SCORING, "rec": 0.25}))) == [
        "A catch is worth 0.25 points."
    ]


def test_defenders_get_their_own_closed_group() -> None:
    facts = sleeper_facts(_sleeper({**SCORING, "idp_tkl_solo": 1.5}, [*SPOTS, "IDP_FLEX"]))
    group = next(g for g in rules(facts) if g.title == "Defenders")
    assert group.closed
    assert _words(facts)["Defenders"] == {"Solo tackle": "1.5 points"}


def test_a_key_with_no_words_is_listed_as_the_site_spells_it() -> None:
    words = _words(sleeper_facts(_sleeper({**SCORING, "punt_yd_avg_50p": 2.0})))
    assert words["Other"] == {"punt_yd_avg_50p": "2 points"}


@pytest.mark.parametrize(
    ("key", "group"),
    [
        ("kr_td", "Special teams"),
        ("pr_td", "Special teams"),
        ("def_kr_td", "Defense"),
        ("def_pr_td", "Defense"),
        ("def_st_tkl_solo", "Defense"),
        ("def_forced_punts", "Defense"),
        ("tkl_solo", "Defense"),
        ("tkl_ast", "Defense"),
        ("fg_ret_yd", "Defense"),
        ("blk_kick_ret_yd", "Defense"),
        ("fgmiss_50_59", "Kicking"),
        ("fgmiss_60p", "Kicking"),
        ("bonus_def_int_td_50p", "Bonuses"),
        ("bonus_def_fum_td_50p", "Bonuses"),
        ("idp_pass_def_3p", "Defenders"),
        ("bonus_sack_2p", "Defenders"),
        ("bonus_tkl_10p", "Defenders"),
    ],
)
def test_keys_real_leagues_pay_read_in_words(key: str, group: str) -> None:
    words = _words(sleeper_facts(_sleeper({key: 0.5})))
    assert "Other" not in words
    [label] = words[group]
    assert "_" not in label


def test_a_guillotine_league_has_no_playoffs_and_best_ball_is_told() -> None:
    assert _words(sleeper_facts(_sleeper(type=3)))["Season"] == {
        "Playoffs": "None: the lowest score goes out each week."
    }
    assert sleeper_facts(_sleeper(best_ball=1)).best_ball


def test_a_league_with_nothing_said_has_no_groups() -> None:
    assert rules(sleeper_facts({})) == []


def test_each_scoring_value_is_the_one_the_advice_uses() -> None:
    table = league_table(league_scoring(1.0, 0.0, table=SCORING))
    assert sleeper_facts(_sleeper()).scoring == table


def _espn(**fields: Any) -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(
        {
            "season": 2026,
            "period": 11,
            "teamId": 1,
            "lineupSlotCounts": {"0": 1, "2": 2, "4": 2, "16": 1, "20": 5, "21": 1},
            "teams": [{"id": 1, "players": []}],
            "players": [],
            **fields,
        }
    )


def test_an_espn_league_reads_with_its_own_points_allowed_bands() -> None:
    items = [
        {"statId": 3, "points": 0.04},
        {"statId": 53, "points": 0.5},
        {"statId": 92, "points": 0, "pointsOverrides": {"16": 1}},
        {"statId": 125, "points": 0, "pointsOverrides": {"16": -5}},
        {"statId": 999, "points": 2},
    ]
    deadline = int(datetime(2026, 11, 25, 17, tzinfo=UTC).timestamp() * 1000)
    snapshot = _espn(
        scoringItems=items,
        faabBudget=100,
        regularWeeks=14,
        playoffTeams=6,
        finalScoringPeriod=17,
        tradeDeadline=deadline,
    )
    words = _words(espn_facts(snapshot, READ))
    assert words["Lineup"] == {
        "Quarterback": "1",
        "Running back": "2",
        "Wide receiver": "2",
        "Team defense": "1",
        "Bench": "5",
        "Injured reserve": "1",
    }
    assert words["Defense"]["By points allowed"] == "14 to 17: 1, 46 or more: -5"
    assert words["Other"] == {"A rule we can't name (ESPN's number 999)": "2 points"}
    assert words["Trades"] == {"Trade deadline": "Wed, Nov 25, 2026"}
    assert words["Season"] == {
        "Regular season": "14 matchups",
        "Playoff teams": "6",
        "Playoffs": "Weeks 15 to 17",
    }


@pytest.mark.parametrize(
    ("stat", "value", "expected"),
    [
        (125, -5.0, None),
        (125, -4.0, {"46 or more points allowed": "-4 points"}),
        (121, 0.5, {"18 to 21 points allowed": "0.5 points"}),
        (209, 1.0, {"One-point safety": "1 point"}),
        (53, 1.5, {"Catch, for some positions": "1.5 points"}),
        (101, 4.0, {"Kickoff return touchdown": "4 points"}),
        (999, 2.0, {"A rule we can't name (ESPN's number 999)": "2 points"}),
    ],
)
def test_an_unread_espn_rule_is_said_in_words_once(
    stat: int, value: float, expected: dict[str, str] | None
) -> None:
    facts = Facts(scoring={f"espn_stat_{stat}": value}, points_allowed=[("46 or more", -5.0)])
    assert _words(facts).get("Other") == expected


def test_the_recorded_espn_league_shows_no_codes() -> None:
    found = 0
    for path in (Path(__file__).parents[1] / "fixtures/espn/league/snapshots").glob("*.json"):
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        if "scoringItems" not in snapshot:
            continue
        found += 1
        other = _words(espn_facts(EspnWaiverSnapshot.model_validate(snapshot), READ)).get("Other")
        assert not [label for label in other or {} if "ESPN" in label or "points allowed" in label]
        assert (other or {}).get("One-point safety") == "1 point"
    assert found


def test_an_older_extensions_copy_says_only_what_it_holds() -> None:
    words = _words(espn_facts(_espn(), READ))
    assert list(words) == ["Lineup"]


ROUTE_ESPN = "/api/v1/espn/leagues/42/rules"


def _app(**settings: Any) -> TestClient:
    given = {"environment": "test", "api_requests_per_minute": 100_000, **settings}
    return TestClient(create_app(Settings(**given)))


def test_a_sleeper_league_over_the_route(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    with _app() as api:
        response = api.get(f"{ROUTE}/rules")
        assert response.status_code == 200, response.text
        missing = api.get("/api/v1/sleeper/leagues/999/rules")
    body = response.json()
    assert body["partial"] is False
    assert body["readAt"] is None
    assert body["groups"][0]["title"] == "Lineup"
    assert missing.status_code == 404


def test_signed_out_is_a_401() -> None:
    with _app(api_token=SecretStr("secret-token-0123456789")) as api:
        for path in (f"{ROUTE}/rules", ROUTE_ESPN):
            assert api.get(path).status_code == 401


def test_an_espn_league_over_the_route_read_and_not_read() -> None:
    with _app() as api:
        assert api.get(ROUTE_ESPN).status_code == 404
        assert api.post(ESPN_WAIVERS, json=espn_body()).status_code == 200
        response = api.get(ROUTE_ESPN)
        assert response.status_code == 200, response.text
    body = response.json()
    assert body["partial"] is True
    assert body["readAt"] is not None
    assert body["groups"]


def test_yards_past_thirty_are_plural_in_the_middle() -> None:
    assert per_yard(0.1, "yard past 30") == "1 point for each 10 yards past 30"
    assert per_yard(1.0, "yard past 30") == "1 point for each yard past 30"
    assert per_yard(0.03, "yard past 30") == "3 points for each 100 yards past 30"
