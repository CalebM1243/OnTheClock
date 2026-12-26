"""Yahoo's JSON made plain, and a Yahoo league put into Sleeper's shape
(adapters/yahoo/answers.py and season.py): the cases the made-up league doesn't have."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.yahoo import season
from ontheclock.adapters.yahoo.answers import content, flag, number, text, tidy, whole
from ontheclock.trades.deadline import closes_at


def _player(number_: int, spot: str = "BN", **more: Any) -> dict[str, Any]:
    return {"player_id": str(number_), "selected_position": {"position": spot}, **more}


def _resolve(player: Any) -> str:
    return f"p{whole(player, 'player_id')}"


def _hash(guid: str) -> str:
    return f"mark-{guid.lower()}"


# ---------------------------------------------------------------------------- answers


def test_an_object_in_pieces_becomes_one() -> None:
    pieces = [[{"team_key": "1.l.2.t.3"}, {"name": "A"}, []], {"team_points": {"total": "5"}}]
    assert tidy(pieces) == {
        "team_key": "1.l.2.t.3",
        "name": "A",
        "team_points": {"total": "5"},
    }


def test_lists_come_in_three_shapes() -> None:
    counted = {"0": {"team": [{"name": "A"}]}, "1": {"team": [{"name": "B"}]}, "count": 2}
    assert tidy(counted) == [{"name": "A"}, {"name": "B"}]
    assert tidy([{"stat": {"stat_id": 4}}]) == [{"stat_id": 4}]  # one thing is still a list
    # Past nine the text order would be 0, 1, 10, 11, 2.
    many = {str(i): {"team": {"n": i}} for i in range(12)}
    assert [t["n"] for t in tidy({**many, "count": 12})] == list(range(12))


def test_a_part_under_a_number_joins_the_rest() -> None:
    assert tidy({"week": "3", "0": {"teams": {"0": {"team": {"a": 1}}, "count": 1}}}) == {
        "week": "3",
        "teams": [{"a": 1}],
    }


def test_nonsense_is_refused_or_nothing() -> None:
    nothing: tuple[Any, ...] = (None, [], {}, {"fantasy_content": None}, "text")
    for answer in nothing:
        with pytest.raises(UnexpectedPayloadError):
            content(answer)
    deep: Any = {}
    for _ in range(60):
        deep = {"a": deep}
    with pytest.raises(UnexpectedPayloadError):
        content({"fantasy_content": deep})
    node = {"a": "x", "b": True, "c": "nan", "d": "1.5", "e": " 7 ", "f": "1"}
    assert [number(node, k) for k in "abcde"] == [None, None, None, 1.5, 7.0]
    assert [whole(node, k) for k in "de"] == [None, 7]
    assert text(node, "b") is None
    assert (flag(node, "f"), flag(node, "a"), flag(node, "b")) == (True, False, True)


# --------------------------------------------------------------------------- ids, weeks


@pytest.mark.parametrize("key", ["461.l.6288", "7.l.1", "1234.l.999999999"])
def test_a_league_key_and_its_number_go_both_ways(key: str) -> None:
    number_ = season.league_number(key)
    assert number_ is not None
    assert number_.isdecimal()
    assert season.league_key(number_) == key


def test_other_keys_have_no_number() -> None:
    for key in (None, "", "nfl.l.6288", "461.l.", "461.l.1234567890", "461.p.4"):
        assert season.league_number(key) is None
    assert season.league_key("461000000000") is None
    assert season.league_key("12") is None


def test_a_week_runs_from_tuesday_to_monday() -> None:
    calendar = season.Calendar.of({"start_date": "2026-09-10", "start_week": "1"})
    assert calendar is not None
    days = [(9, 1), (9, 10), (9, 14), (9, 15), (9, 21), (9, 22), (12, 29)]
    assert [calendar.week_of(date(2026, m, d)) for m, d in days] == [1, 1, 1, 2, 2, 3, 17]
    assert season.Calendar.of({}) is None


# ----------------------------------------------------------------------------- league


def _league(**settings: Any) -> dict[str, Any]:
    spots = [{"position": p, "count": "1"} for p in ("QB", "W/R/T", "BN", "IR", "HC")]
    return {
        "league_key": "471.l.5",
        "name": "x" * 200,
        "season": "2026",
        "num_teams": 2,
        "current_week": "3",
        "start_week": "1",
        "start_date": "2026-09-10",
        "settings": {"roster_positions": spots, **settings},
    }


def test_the_leagues_rules_in_sleepers_words() -> None:
    made = season.league_of(
        {**_league(uses_faab="1", trade_end_date="2026-11-14"), "renew": "461_77"},
        [{"faab_balance": "20"}, {"faab_balance": "180"}],
    )
    assert made["previous_league_id"] == "461000000077"
    assert made["roster_positions"] == ["QB", "FLEX", "BN", "BN"]  # an unknown spot: bench
    assert len(made["name"]) == season.MAX_NAME
    rules = made["settings"]
    assert rules["reserve_slots"] == 1
    assert (rules["waiver_type"], rules["waiver_budget"]) == (2, 180)
    # The day Yahoo gives, never a week: a week's last game can be days later.
    assert closes_at(rules) == datetime(2026, 11, 15, 4, 59, tzinfo=UTC)
    assert "trade_deadline" not in rules
    assert rules["last_scored_leg"] == 2
    assert rules["playoff_week_start"] == 0  # Yahoo says no playoffs

    plain = season.league_of(_league(), [])
    assert plain["settings"]["waiver_type"] == 0
    assert "waiver_budget" not in plain["settings"]
    assert closes_at(plain["settings"]) is None
    for odd in ("0000-00-00", "soon", "9999-12-31", "0001-01-01"):
        made = season.league_of(_league(trade_end_date=odd), [])
        assert closes_at(made["settings"]) is None
    assert plain["previous_league_id"] is None


def test_where_a_league_is_in_its_season() -> None:
    assert season.status_of({"draft_status": "predraft"}) == "pre_draft"
    assert season.status_of({"draft_status": "drafting"}) == "drafting"
    assert season.status_of({"draft_status": "postdraft"}) == "in_season"
    assert season.status_of({"draft_status": "postdraft", "is_finished": 1}) == "complete"


def test_a_league_without_settings_is_not_read() -> None:
    for league in ({}, {"league_key": "471.l.5"}, _league(roster_positions=[])):
        with pytest.raises(UnexpectedPayloadError):
            season.league_of(league, [])


# ------------------------------------------------------------------------------ teams


def test_a_roster_with_reserve_an_empty_spot_and_money() -> None:
    slots = [("QB", "QB"), ("WR", "WR"), ("WR", "WR"), ("BN", "BN")]
    team = {
        "team_key": "471.l.5.t.2",
        "managers": [{"guid": "ABC"}],
        "faab_balance": "35",
        "waiver_priority": 4,
        "roster": {
            "players": [
                _player(1, "WR"),
                _player(2, "QB"),
                _player(3, "IR"),
                _player(4),
                _player(5, "NA"),
            ]
        },
    }
    standing = {
        **team,
        "team_standings": {
            "outcome_totals": {"wins": "5", "losses": 3},
            "points_for": "901.5",
            "points_against": "890",
        },
    }
    (made,) = season.rosters_of([team], [standing], slots, 100, _resolve, _hash)
    assert made["owner_id"] == "mark-abc"
    assert made["starters"] == ["p2", "p1", season.EMPTY]
    assert made["reserve"] == ["p3", "p5"]
    assert made["players"] == ["p1", "p2", "p3", "p4", "p5"]
    assert made["settings"] == {
        "wins": 5,
        "losses": 3,
        "ties": 0,
        "fpts": 901,
        "fpts_decimal": 50,
        "fpts_against": 890,
        "fpts_against_decimal": 0,
        "waiver_position": 4,
        "waiver_budget_used": 65,
    }


def test_whose_team_it_is() -> None:
    def owner(**team: Any) -> str:
        return season.owner_of({"team_key": "471.l.5.t.2", **team}, _hash)

    assert owner(is_owned_by_current_login=1) == season.ME
    assert owner(managers=[{"guid": "A"}, {"guid": "B", "is_current_login": "1"}]) == season.ME
    assert owner(managers=[{"guid": "A"}]) == "mark-a"
    assert owner(managers=[{"guid": "--"}]) == "team:471.l.5.t.2"  # hidden at Yahoo
    assert owner() == "team:471.l.5.t.2"  # nobody in another season


def test_a_playoff_week_off_has_no_opponent() -> None:
    def side(team: int, points: str) -> dict[str, Any]:
        return {"team_key": f"471.l.5.t.{team}", "team_points": {"total": points}}

    games = [{"teams": [side(1, "80.5"), side(2, "70")]}]
    teams = [
        {**side(t, "60"), "roster": {"players": [_player(t, "QB", player_points={"total": "9"})]}}
        for t in (1, 2, 3)
    ]
    made = season.matchups_of(games, teams, [("QB", "QB")], _resolve)
    assert [(m["roster_id"], m["matchup_id"], m["points"]) for m in made] == [
        (1, 1, 80.5),
        (2, 1, 70.0),
        (3, None, 60.0),
    ]
    assert made[2]["players_points"] == {"p3": 9.0}


# ----------------------------------------------------------------- transactions, draft


def _move(who: int, to: int | None = None, gone: int | None = None, **more: Any) -> Any:
    data = {**more}
    if to is not None:
        data["destination_team_key"] = f"471.l.5.t.{to}"
    if gone is not None:
        data["source_team_key"] = f"471.l.5.t.{gone}"
    return {"player_id": who, "transaction_data": data}


def test_moves_by_kind_and_week() -> None:
    calendar = season.Calendar(date(2026, 9, 10), 1)
    tuesday = 1789459200  # 2026-09-15 08:00 UTC: the night the second week starts
    items: list[dict[str, Any]] = [
        {
            "transaction_id": "3",
            "type": "add/drop",
            "status": "successful",
            "timestamp": str(tuesday),
            "faab_bid": "12",
            "players": [_move(1, to=2, source_type="waivers"), _move(2, gone=2)],
        },
        {
            "transaction_id": "2",
            "type": "trade",
            "status": "successful",
            "timestamp": tuesday - 1,
            "players": [_move(3, to=1, gone=2), _move(4, to=2, gone=1)],
        },
        {"type": "trade", "status": "proposed", "timestamp": tuesday, "players": [_move(5, to=1)]},
        {"type": "commish", "status": "successful", "timestamp": tuesday},
        {"type": "add", "players": [_move(6, to=1)]},
        {"type": "drop", "timestamp": tuesday, "players": [_move(7, gone=1)]},
    ]
    made = season.transactions_of(items, calendar, _resolve)
    assert sorted(made) == [1, 2]
    (trade,) = made[1]
    assert trade["type"] == "trade"
    assert (trade["adds"], trade["drops"]) == ({"p3": 1, "p4": 2}, {"p3": 2, "p4": 1})
    claim, drop = made[2]
    assert (claim["type"], claim["settings"]) == ("waiver", {"waiver_bid": 12})
    assert (claim["adds"], claim["drops"], claim["roster_ids"]) == ({"p1": 2}, {"p2": 2}, [2])
    assert (drop["type"], drop["adds"], drop["drops"]) == ("free_agent", None, {"p7": 1})


def test_an_auction_keeps_its_prices() -> None:
    results = [
        {"pick": 1, "round": 1, "cost": "55", "team_key": "471.l.5.t.2", "player_key": "471.p.9"},
        {"pick": 2, "round": 1, "team_key": "471.l.5.t.1"},  # not made yet
    ]
    made = season.picks_of(results, lambda p: str(p["player_key"]), auction=True)
    assert made == [
        {
            "pick_no": 1,
            "round": 1,
            "roster_id": 2,
            "player_id": "471.p.9",
            "metadata": {"amount": 55},
        }
    ]
    draft = season.draft_of(_league(is_auction_draft="1", draft_time="1788000000"), "d", 15)
    assert (draft["type"], draft["start_time"]) == ("auction", 1788000000000)


@pytest.mark.parametrize("kind", ["D", "DP"])
def test_defensive_players_rules_are_not_counted_as_unread(kind: str) -> None:
    """The page's notice about defensive players covers theirs."""

    def rule(stat: int, name: str, scored_by: str) -> dict[str, Any]:
        kinds = [{"position_type": scored_by}]
        return {"stat_id": stat, "name": name, "stat_position_types": kinds}

    found = season.league_of(
        _league(
            stat_categories={
                "stats": [
                    rule(5, "Passing Touchdowns", "O"),
                    rule(38, "Tackle Solo", kind),
                    rule(40, "Sack", kind),
                    rule(90, "Moustaches", "O"),
                ]
            },
            stat_modifiers={"stats": [{"stat_id": s, "value": "2"} for s in (5, 38, 40, 90)]},
        ),
        [],
    )
    assert found["scoring_not_read"] == [90]
    assert found["scoring_settings"]["pass_td"] == 2
