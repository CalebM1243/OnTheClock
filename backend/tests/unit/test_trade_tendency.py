"""Who tends to trade (issue #779): the labels, where the counts come from, and that
nothing else about the trade ideas changes."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient

from ontheclock.api import trades as trades_api
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.trades import finder
from ontheclock.trades.analysis import analyze_trade
from ontheclock.trades.finder import Idea
from ontheclock.trades.store import KEEP_SECONDS, TradeLeagueStore
from ontheclock.trades.tendency import (
    FIRST_WEEK,
    LESS,
    MORE,
    Event,
    sleeper_events,
    tendencies,
)
from tests.conftest import FakeSleeperAPI
from tests.trade_helpers import make_league
from tests.unit.test_trade_finder import _any_model, season_league
from tests.unit.test_trades_api import LEAGUE, ROUTE, _roster, league  # noqa: F401

TEAMS = [str(n) for n in range(1, 10)]


def _events(trades: dict[str, int], moves: dict[str, int], week: int = 2) -> list[Event]:
    return [
        *(Event("trade", week, (t,)) for t, n in trades.items() for _ in range(n)),
        *(Event("move", week, (t,)) for t, n in moves.items() for _ in range(n)),
    ]


def test_the_top_third_trades_more_and_the_bottom_third_rarely() -> None:
    # team n made n trades and n moves: nine different scores
    events = _events({t: int(t) for t in TEAMS}, {t: int(t) for t in TEAMS})
    labels = tendencies(TEAMS, events, week=8)
    assert {t for t, label in labels.items() if label == MORE} == {"7", "8", "9"}
    assert {t for t, label in labels.items() if label == LESS} == {"1", "2", "3"}
    assert not {"4", "5", "6"} & labels.keys()  # the middle third: nothing


def test_moves_count_less_than_trades() -> None:
    # one team has 3 trades, another 3 moves: trades weigh more (0.716 against 0.452)
    events = _events({"1": 3}, {"2": 3})
    teams = ["1", "2", "3"]
    labels = tendencies(teams, events, week=6)
    assert labels == {"1": MORE, "3": LESS}  # team 2 sits in the middle


def test_no_label_before_week_four_or_with_fewer_than_three_teams() -> None:
    events = _events({"1": 5}, {"2": 1})
    assert tendencies(["1", "2", "3"], events, week=FIRST_WEEK - 1) == {}
    assert tendencies(["1", "2", "3"], events, week=FIRST_WEEK) != {}
    assert tendencies(["1", "2"], events, week=8) == {}


def test_no_events_means_everyone_is_level_and_nobody_is_labelled() -> None:
    assert tendencies(TEAMS, [], week=8) == {}


def test_a_tie_across_a_third_edge_goes_to_the_middle() -> None:
    # 6 teams, thirds of 2: teams 2, 3 tie at the top's edge, 4, 5 tie at the bottom's
    events = _events({"1": 9, "2": 3, "3": 3, "4": 1, "5": 1}, {})
    labels = tendencies(["1", "2", "3", "4", "5", "6"], events, week=8)
    assert labels == {"1": MORE, "6": LESS}


def test_only_weeks_before_this_one_count() -> None:
    teams = ["1", "2", "3"]
    later = [Event("trade", 8, ("1",)), Event("trade", 9, ("1",))]
    assert tendencies(teams, later, week=8) == {}
    assert tendencies(teams, [Event("trade", 7, ("1",))], week=8)["1"] == MORE


def test_a_trade_counts_for_both_teams_once() -> None:
    teams = ["1", "2", "3", "4", "5", "6"]
    events = [Event("trade", 3, ("1", "1", "2"))]
    labels = tendencies(teams, events, week=8)
    assert labels["1"] == labels["2"] == MORE


def test_sleeper_counts_complete_trades_and_every_waiver_claim_or_add() -> None:
    weeks: dict[int, Any] = {
        1: [
            {"type": "trade", "status": "complete", "roster_ids": [1, 2]},
            {"type": "trade", "status": "failed", "roster_ids": [3, 4]},
            {"type": "waiver", "status": "failed", "adds": {"p1": 3}, "drops": {"p2": 3}},
            {"type": "free_agent", "status": "complete", "adds": {"p3": 5}, "drops": None},
            {"type": "commissioner", "status": "complete", "adds": {"p4": 6}},
            "junk",
        ],
        2: "not a list",
    }
    assert sleeper_events(weeks) == [
        Event("trade", 1, ("1", "2")),
        Event("move", 1, ("3",)),
        Event("move", 1, ("5",)),
    ]


def test_no_name_is_kept() -> None:
    fields = {f for f in Event.__dataclass_fields__}
    assert fields == {"kind", "week", "teams"}


def test_the_ideas_and_their_order_are_the_same_with_and_without_labels() -> None:
    league_, _ = season_league()
    teams = [t.team_id for t in league_.teams]
    events = _events({t: i for i, t in enumerate(teams)}, {t: i for i, t in enumerate(teams)})
    labelled = replace(league_, tendency=tendencies(teams, events, league_.week))
    assert labelled.tendency
    plain = finder.find_trades(league_, "1", model=_any_model())
    again = finder.find_trades(labelled, "1", model=_any_model())
    assert [(i.team_id, i.gives, i.gets) for i in again] == [
        (i.team_id, i.gives, i.gets) for i in plain
    ]
    assert again == plain


def test_the_store_labels_an_espn_league_from_its_history_and_forgets_with_the_account() -> None:
    clock = [0.0]
    store = TradeLeagueStore(lambda: clock[0])
    league_ = replace(make_league(week=8), season=2026)
    store.put("me", "L", league_)
    assert store.get("me", "L") == league_  # no history read: no label
    teams = [t.team_id for t in league_.teams]
    store.keep_events("me", "L", 2026, _events({"1": 4}, {"1": 3, "2": 1}), age=0.0)
    got = store.get("me", "L")
    assert got is not None
    assert got.tendency == tendencies(teams, _events({"1": 4}, {"1": 3, "2": 1}), 8)
    assert got.tendency["1"] == MORE
    assert store.get("other", "L") is None
    clock[0] = KEEP_SECONDS - 1
    store.put("me", "L", league_, age=0.0)  # a fresh read of the league
    assert store.get("me", "L") is not None
    clock[0] = KEEP_SECONDS + 1  # the history is older than a week now
    store.put("me", "L", league_, age=0.0)
    again = store.get("me", "L")
    assert again is not None
    assert not again.tendency
    store.keep_events("me", "L", 2026, _events({"1": 4}, {}), age=0.0)
    assert store.forget("me") == 1
    assert store.get("me", "L") is None
    store.put("me", "L", league_)
    refreshed = store.get("me", "L")
    assert refreshed is not None
    assert not refreshed.tendency  # the events went with the account


def test_the_store_names_the_teams_of_a_read_that_keeps_no_names() -> None:
    store = TradeLeagueStore(lambda: 0.0)
    bare = make_league(week=8)
    assert store.labelled("me", "L", bare) == bare  # nothing kept: as it came
    names = {"1": "Aces", "2": "Bees"}
    kept = replace(bare, teams=tuple(replace(t, label=names[t.team_id]) for t in bare.teams[:2]))
    store.put("me", "L", kept)
    got = store.labelled("me", "L", bare)
    assert [t.label for t in got.teams] == ["Aces", "Bees", *(t.label for t in bare.teams[2:])]
    assert replace(got, teams=bare.teams) == bare  # nothing but the names
    assert [t.players for t in got.teams] == [t.players for t in bare.teams]
    assert store.labelled("other", "L", bare) == bare  # another person's league names nobody


def test_the_espn_history_snapshot_gives_events_by_team_number() -> None:
    from ontheclock.transactions.espn import EspnHistorySnapshot, tendency_events

    snapshot = EspnHistorySnapshot.model_validate(
        {
            "season": 2026,
            "lineup_slot_counts": {"0": 1, "2": 2},
            "weeks": [{"week": 1, "teams": []}],
            "moves": [
                {
                    "kind": "trade",
                    "week": 2,
                    "sides": [
                        {"team": 1, "gets": [10], "gives": [11]},
                        {"team": 2, "gets": [11], "gives": [10]},
                    ],
                },
                {"kind": "waiver", "week": 3, "sides": [{"team": 3, "gets": [12], "gives": []}]},
            ],
            "players": [],
        }
    )
    assert tendency_events(snapshot) == [Event("trade", 2, ("1", "2")), Event("move", 3, ("3",))]


# --------------------------------------------------------------------- routes


def _six_teams(fake: FakeSleeperAPI, transactions: dict[int, Any]) -> None:
    fake.responses[f"/league/{LEAGUE}/rosters"] = [
        _roster(n, "100000000000000001" if n == 1 else str(n), [f"q{n}", f"r{n}"], 6 - n % 3)
        for n in range(1, 7)
    ]
    fake.responses[f"/league/{LEAGUE}/users"] = []
    for number in range(1, 10):  # Sleeper answers a quiet week with an empty list
        fake.responses[f"/league/{LEAGUE}/transactions/{number}"] = transactions.get(number, [])


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_sleeper_page_labels_the_teams_from_the_weeks_before(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    _six_teams(
        league,
        {
            1: [{"type": "trade", "status": "complete", "roster_ids": [2, 3]}],
            2: [{"type": "waiver", "status": "complete", "adds": {"x": 2}, "drops": {"y": 2}}],
            3: [{"type": "trade", "status": "complete", "roster_ids": [2, 5]}],
            8: [{"type": "trade", "status": "complete", "roster_ids": [6, 6]}],
            9: [{"type": "trade", "status": "complete", "roster_ids": [1, 4]}],  # this week
        },
    )
    with _api() as api:
        body = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).json()
    labels = {t["teamId"]: t["tendency"] for t in body["teams"]}
    # team 2: two trades and a move; 3, 5, 6 one trade each (week 8 counts, week 9 won't);
    # 1 and 4 nothing
    assert labels == {"1": LESS, "2": MORE, "3": None, "4": LESS, "5": None, "6": None}


def test_a_week_that_cannot_be_read_gives_no_label_and_no_error(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    _six_teams(league, {1: [{"type": "trade", "status": "complete", "roster_ids": [2, 3]}]})
    league.broken[f"/league/{LEAGUE}/transactions/4"] = 500
    with _api() as api:
        response = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"})
    assert response.status_code == 200
    assert all(t["tendency"] is None for t in response.json()["teams"])


def test_an_idea_carries_the_other_teams_label() -> None:
    league_ = replace(make_league(), tendency={"2": MORE})
    out = trades_api.league_out(league_)
    assert [t.tendency for t in out.teams] == [None, MORE, None, None]
    mine, theirs = analyze_trade(league_, "1", "2", ["r1"], ["r2"]).sides
    idea = Idea("2", "Team 2", (mine, theirs), 7)
    shown = trades_api.ideas_out(league_, [idea], None).ideas
    assert [i.tendency for i in shown] == [MORE]
    assert trades_api.ideas_out(make_league(), [idea], None).ideas[0].tendency is None


def test_the_fit_is_what_the_issue_says() -> None:
    from ontheclock.trades.tendency import MOVES_WEIGHT, TRADES_WEIGHT

    assert (TRADES_WEIGHT, MOVES_WEIGHT) == (0.716, 0.452)


def test_a_league_of_movers_and_two_traders_is_labelled_by_the_mix_and_worded_for_it() -> None:
    """Teams 11 and 12 traded once each (with 2 moves); teams 1 to 4 never traded but made
    22 to 28 moves. The score puts the movers first, so the words must not claim they
    trade more: they say who is more likely to trade (which is what was measured)."""
    teams = [str(n) for n in range(1, 13)]
    events = [
        *_events({"11": 1, "12": 1}, {"11": 2, "12": 2}),
        *_events({}, {"1": 22, "2": 24, "3": 26, "4": 28}),
    ]
    labels = tendencies(teams, events, week=10)
    assert {t for t, label in labels.items() if label == MORE} == {"1", "2", "3", "4"}
    assert MORE == "More likely to trade"
    assert LESS == "Less likely to trade"
    assert "trades more" not in (MORE + LESS).lower()


def test_an_older_seasons_history_never_labels_this_seasons_teams() -> None:
    clock = [0.0]
    store = TradeLeagueStore(lambda: clock[0])
    now = replace(make_league(week=8), season=2026)
    store.put("me", "L", now)
    past = _events({"4": 4}, {"4": 3})
    this = _events({"1": 4}, {"1": 3, "2": 1})

    # older alone: no label (the seasons differ)
    store.keep_events("me", "L", 2025, past)
    got = store.get("me", "L")
    assert got is not None
    assert not got.tendency

    # this season's history, then an older one: the older one is ignored
    store.keep_events("me", "L", 2026, this)
    store.keep_events("me", "L", 2025, past)
    got = store.get("me", "L")
    assert got is not None
    assert got.tendency["1"] == MORE
    assert "4" not in got.tendency

    # a newer one replaces an older one that was kept first
    other = TradeLeagueStore(lambda: clock[0])
    other.put("me", "L", now)
    other.keep_events("me", "L", 2025, past)
    other.keep_events("me", "L", 2026, this)
    got = other.get("me", "L")
    assert got is not None
    assert got.tendency["1"] == MORE

    # an older one is kept once the newer one is a week old
    clock[0] = KEEP_SECONDS + 1
    store.put("me", "L", now, age=0.0)
    store.keep_events("me", "L", 2025, past)
    got = store.get("me", "L")
    assert got is not None
    assert not got.tendency  # (and 2025 is not this season)


def test_a_transactions_read_that_never_answers_still_gives_the_page(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: Any,
) -> None:
    import asyncio

    from ontheclock.trades import sleeper as sleeper_module

    _six_teams(league, {1: [{"type": "trade", "status": "complete", "roster_ids": [2, 3]}]})

    async def never(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(60)

    monkeypatch.setattr(sleeper_module, "read_week", never)
    monkeypatch.setattr(sleeper_module, "TENDENCY_SECONDS", 0.05)
    with _api() as api:
        response = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"})
    assert response.status_code == 200
    assert all(t["tendency"] is None for t in response.json()["teams"])


def test_history_events_are_limited_per_account_like_every_other_store() -> None:
    from ontheclock.trades.store import MAX_LEAGUES_PER_CALLER

    store = TradeLeagueStore(lambda: 0.0)
    this = _events({"1": 4}, {"1": 3})
    for n in range(MAX_LEAGUES_PER_CALLER + 1):
        store.keep_events("me", f"L{n}", 2026, this)
    store.keep_events("other", "L0", 2026, this)

    def kept(caller: str, league_id: str) -> bool:
        league_ = replace(make_league(week=8), season=2026)
        store.put(caller, league_id, league_)
        got = store.get(caller, league_id)
        return got is not None and bool(got.tendency)

    # the 11th league dropped this account's oldest; the newest and others' stay
    assert not store._events.get("me", "L0")
    assert store._events.get("me", f"L{MAX_LEAGUES_PER_CALLER}") is not None
    assert store._events.count("me") == MAX_LEAGUES_PER_CALLER
    assert store._events.get("other", "L0") is not None
    assert kept("other", "L0")

    # deletion still clears this account's events and only this account's
    store.forget("me")
    assert store._events.count("me") == 0
    assert store._events.get("other", "L0") is not None

    # an older season never replaces a newer one
    store.keep_events("other", "L0", 2025, _events({"4": 4}, {"4": 3}))
    kept_events = store._events.get("other", "L0")
    assert kept_events is not None
    assert kept_events[0] == 2026
