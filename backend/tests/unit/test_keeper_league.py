"""Reading a Sleeper keeper league for the keeper calculator, on the synthetic keeper
league fixture (no real league)."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperLeague,
    SleeperPick,
    SleeperTradedPick,
)
from ontheclock.domain.enums import RosterSlot
from ontheclock.recommend.keeper_league import (
    NotYourLeagueError,
    costs_of,
    format_of,
    lineup_of,
    pass_td_of,
    picks_of_roster,
    read_league,
    scoring_of,
    slots_of,
)
from tests.conftest import FakeSleeperAPI, load_sleeper

SCENARIO = "league_snake_3rr"
LEAGUE_ID = "1180000000000000001"
PAST_LEAGUE_ID = "1050000000000000001"
ME = "800000000000000003"  # slot 4 in the fixture's draft order


def test_lineup_of_reads_quarterbacks_flex_bench_and_kicker() -> None:
    assert lineup_of(["QB", "RB", "WR", "FLEX", "K", "BN", "BN"]) == ("1qb", 2, 1, True)
    assert lineup_of(["QB", "SUPER_FLEX", "FLEX", "WRRB_FLEX", "BN"]) == ("sf", 1, 2, False)
    assert lineup_of(["QB", "QB", "REC_FLEX", "FLEX", "FLEX", "FLEX"]) == ("2qb", 0, 3, False)


def test_slots_of_counts_each_kind_and_leaves_out_defenders() -> None:
    starters = ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "WRRB_FLEX", "SUPER_FLEX"]
    got = slots_of([*starters, "REC_FLEX", "DL", "LB", "IDP_FLEX", "BN", "BN"])
    assert {k.value: v for k, v in got.items()} == {
        "QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "WRRB_FLEX": 1,
        "REC_FLEX": 1, "SUPER_FLEX": 1, "BN": 2,
    }  # fmt: skip
    # No kicker and no D/ST: neither is listed.
    assert RosterSlot.K not in got
    assert RosterSlot.DEF not in got
    with_both = slots_of(["QB", "K", "DEF"])
    assert (with_both[RosterSlot.K], with_both[RosterSlot.DEF]) == (1, 1)


def test_slots_of_caps_counts_as_the_pages_take_them() -> None:
    got = slots_of(["WR"] * 12 + ["BN"] * 35)
    assert (got[RosterSlot.WR], got[RosterSlot.BENCH]) == (10, 30)


def test_pass_td_of_reads_the_points_and_nothing_when_not_said() -> None:
    assert pass_td_of({"pass_td": 4.0}) == 4.0
    assert pass_td_of({"pass_td": 5.0}) == 5.0
    assert pass_td_of({"pass_td": 6.0}) == 6.0
    assert pass_td_of({}) is None
    assert pass_td_of({"pass_td": 0.0}) is None


def test_format_of_carries_the_lineup_and_passing_touchdown() -> None:
    league = SleeperLeague.model_validate(
        {
            **load_sleeper(SCENARIO, "league"),
            "roster_positions": ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "BN"],
            "scoring_settings": {"rec": 1.0, "pass_td": 6.0},
        }
    )
    fmt = format_of(league, None, ME)
    assert fmt.slots[RosterSlot.WR] == 3
    assert RosterSlot.K not in fmt.slots
    assert (fmt.pass_td, fmt.kicker) == (6.0, False)


def test_scoring_of_buckets_points_per_reception() -> None:
    assert scoring_of({"rec": 1.0}) == ("ppr", 0.0)
    assert scoring_of({"rec": 0.5, "bonus_rec_te": 0.5}) == ("half", 0.5)
    assert scoring_of({}) == ("std", 0.0)
    assert scoring_of({"rec": 0.0, "bonus_rec_te": 9.0}) == ("std", 2.0)


def test_format_of_reads_the_coming_draft() -> None:
    league = SleeperLeague.model_validate(load_sleeper(SCENARIO, "league"))
    draft = SleeperDraft.model_validate(load_sleeper(SCENARIO, "draft"))
    fmt = format_of(league, draft, ME)
    assert (fmt.teams, fmt.lineup, fmt.scoring, fmt.bench, fmt.flex) == (12, "sf", "ppr", 6, 1)
    assert (fmt.draft_type, fmt.reversal_round, fmt.slot, fmt.max_keepers) == ("snake", 3, 4, 1)
    # No coming draft yet: a snake draft from the middle.
    bare = format_of(league, None, ME)
    assert (bare.draft_type, bare.slot, bare.reversal_round) == ("snake", None, 0)
    # Someone with no seat in the draft order has no slot.
    assert format_of(league, draft, "someone-else").slot is None


def _pick(player_id: str, round_no: int, amount: int | None = None) -> SleeperPick:
    return SleeperPick.model_validate(
        {
            "draft_id": "1",
            "pick_no": round_no,
            "round": round_no,
            "draft_slot": 1,
            "player_id": player_id,
            "metadata": {"amount": amount},
        }
    )


def test_costs_of_uses_last_seasons_round_less_rounds_earlier() -> None:
    picks = [_pick("1", 3), _pick("2", 1)]
    got = costs_of(["1", "2", "3"], picks, auction=False, rounds_earlier=1)
    assert [(c.player_id, c.round, c.drafted) for c in got] == [
        ("1", 2, True),
        ("2", 1, True),  # never before the first round
        ("3", None, False),  # a waiver pickup has no cost filled in
    ]
    priced = costs_of(["1"], [_pick("1", 3, amount=42)], auction=True, rounds_earlier=0)
    assert (priced[0].price, priced[0].round) == (42, None)


def _setup(fake: FakeSleeperAPI, players: list[str]) -> None:
    fake.load_scenario(SCENARIO)
    fake.add_past_season(
        SCENARIO, league_id=PAST_LEAGUE_ID, season="2026", current_league_id=LEAGUE_ID
    )
    rosters: list[dict[str, Any]] = load_sleeper(SCENARIO, "rosters")
    for roster in rosters:
        if roster["owner_id"] == ME:
            roster["players"] = players
    fake.responses[f"/league/{LEAGUE_ID}/rosters"] = rosters
    fake.responses["/user/tacotuesday"] = {"user_id": ME, "username": "tacotuesday"}


async def test_read_league_fills_costs_from_the_renewed_leagues_draft(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    # Last season (made-up picks 5000...): 5002 went 3rd (round 1), 5020 21st (round 2).
    _setup(fake_sleeper, ["5002", "5020", "9999", "5002"])
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday", rounds_earlier=1)
    assert read.cost_season == "2026"
    assert read.format.slot == 4
    assert read.format.reversal_round == 3
    assert [(c.player_id, c.round, c.drafted) for c in read.candidates] == [
        ("5002", 1, True),
        ("5020", 1, True),
        ("9999", None, False),
    ]


async def test_read_league_without_a_finished_draft_fills_no_costs(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    rosters = load_sleeper(SCENARIO, "rosters")
    fake_sleeper.responses[f"/league/{LEAGUE_ID}/rosters"] = rosters
    fake_sleeper.responses["/user/tacotuesday"] = {"user_id": ME, "username": "tacotuesday"}
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.cost_season is None
    assert read.candidates == ()


async def test_read_league_refuses_a_stranger_and_an_unknown_league(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    _setup(fake_sleeper, ["5002"])
    fake_sleeper.responses["/user/stranger"] = {"user_id": "123", "username": "stranger"}
    with pytest.raises(NotYourLeagueError):
        await read_league(sleeper_client, LEAGUE_ID, "stranger")
    with pytest.raises(NotFoundError):
        await read_league(sleeper_client, "1999999999999999999", "tacotuesday")
    with pytest.raises(NotFoundError):
        await read_league(sleeper_client, LEAGUE_ID, "nobody-here")


def test_format_of_gives_the_drafts_start_only_when_it_is_a_real_date() -> None:
    league = SleeperLeague.model_validate(load_sleeper(SCENARIO, "league"))
    raw = load_sleeper(SCENARIO, "draft")
    for start, expected in ((1_787_000_000_000, 1_787_000_000_000), (None, None), (0, None)):
        draft = SleeperDraft.model_validate({**raw, "start_time": start})
        assert format_of(league, draft, ME).draft_date == expected
    assert format_of(league, None, ME).draft_date is None


@pytest.mark.parametrize(
    ("statuses", "drafted"),
    [
        ([], False),  # no draft at all is not "drafted"
        (["pre_draft"], False),
        (["drafting"], True),
        (["paused"], True),
        (["complete"], True),
        (["pre_draft", "complete"], False),  # a rookie draft still to come
        (["complete", "drafting"], True),
    ],
)
async def test_read_league_says_whether_a_draft_has_started(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    statuses: list[str],
    drafted: bool,
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    raw = load_sleeper(SCENARIO, "draft")
    fake_sleeper.responses[f"/league/{LEAGUE_ID}/drafts"] = [
        {**raw, "draft_id": f"d{n}", "status": status} for n, status in enumerate(statuses)
    ]
    for n in range(len(statuses)):
        fake_sleeper.responses[f"/draft/d{n}/picks"] = []
    fake_sleeper.responses[f"/league/{LEAGUE_ID}/rosters"] = load_sleeper(SCENARIO, "rosters")
    fake_sleeper.responses["/user/tacotuesday"] = {"user_id": ME, "username": "tacotuesday"}
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.format.drafted is drafted


def _rookie_league(**settings: Any) -> SleeperLeague:
    raw = load_sleeper(SCENARIO, "league")
    return SleeperLeague.model_validate(
        {**raw, "settings": {**raw["settings"], "type": 2, **settings}}
    )


def _coming(rounds: int, **over: Any) -> SleeperDraft:
    raw = load_sleeper(SCENARIO, "draft")
    return SleeperDraft.model_validate(
        {
            **raw,
            "status": "pre_draft",
            "type": "linear",
            "settings": {**raw["settings"], "rounds": rounds, "reversal_round": 0},
            "slot_to_roster_id": {str(n): n for n in range(1, 13)},
            **over,
        }
    )


def test_a_dynasty_league_s_short_coming_draft_is_a_rookie_draft() -> None:
    fmt = format_of(_rookie_league(), _coming(4), ME)
    assert (fmt.rookie_draft, fmt.draft_rounds, fmt.draft_type) == (True, 4, "linear")


@pytest.mark.parametrize(
    ("league", "rounds"),
    [
        (_rookie_league(), 22),  # the startup draft
        (_rookie_league(type=1), 4),  # a keeper league with a short draft
        (_rookie_league(type=0), 4),
    ],
)
def test_other_drafts_are_not_rookie_drafts(league: SleeperLeague, rounds: int) -> None:
    fmt = format_of(league, _coming(rounds), ME)
    assert (fmt.rookie_draft, fmt.draft_rounds) == (False, None)
    assert "rookieDraft" not in fmt.model_dump(by_alias=True)


def test_a_room_that_offers_rookies_only_is_a_rookie_draft() -> None:
    raw = _coming(4).model_dump()
    raw["settings"]["player_type"] = 1
    fmt = format_of(_rookie_league(type=0), SleeperDraft.model_validate(raw), ME)
    assert fmt.rookie_draft


def test_the_picks_count_the_traded_ones() -> None:
    draft = _coming(3)
    traded = [
        SleeperTradedPick(season=draft.season, round=2, roster_id=4, owner_id=1),
        SleeperTradedPick(season=draft.season, round=3, roster_id=9, owner_id=4),
        SleeperTradedPick(season="2099", round=1, roster_id=4, owner_id=2),  # another year
    ]
    assert picks_of_roster(draft, traded, 4) == (4, 28, 33)
    snake = _coming(3, type="snake")
    assert picks_of_roster(snake, [], 4) == (4, 21, 28)
    assert picks_of_roster(_coming(3, slot_to_roster_id=None), traded, 4) == ()
    # Before the order is set Sleeper still puts roster 4 in column 4.
    assert picks_of_roster(_coming(3, draft_order=None), traded, 4) == ()
    assert picks_of_roster(_coming(3, type="auction"), traded, 4) == ()


async def test_read_league_gives_a_rookie_draft_your_picks(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    _setup(fake_sleeper, ["5002"])
    league = _rookie_league().model_dump(mode="json")
    fake_sleeper.responses[f"/league/{LEAGUE_ID}"] = league
    draft = _coming(4).model_dump(mode="json")
    fake_sleeper.responses[f"/league/{LEAGUE_ID}/drafts"] = [draft]
    fake_sleeper.responses[f"/draft/{draft['draft_id']}/traded_picks"] = [
        {"season": draft["season"], "round": 1, "roster_id": 2, "owner_id": 3}
    ]
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.format.rookie_draft
    assert read.format.my_picks == (2, 3, 15, 27, 39)  # roster 3's own, and one bought


@pytest.mark.parametrize(("traded", "picks"), [(200, (2, 3, 15, 27)), (500, None)])
async def test_a_redraft_still_ahead_counts_your_traded_picks(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, traded: int, picks: object
) -> None:
    _setup(fake_sleeper, ["5002"])
    draft = _coming(3).model_dump(mode="json")
    fake_sleeper.responses[f"/league/{LEAGUE_ID}/drafts"] = [draft]
    path = f"/draft/{draft['draft_id']}/traded_picks"
    fake_sleeper.responses[path] = [
        {"season": draft["season"], "round": 1, "roster_id": 2, "owner_id": 3}
    ]
    if traded != 200:
        fake_sleeper.broken[path] = traded
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert not read.format.rookie_draft
    assert read.format.my_picks == (picks or ())
