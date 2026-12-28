"""Reading a Sleeper keeper league: the format's bounds and fallbacks, and how far back
the costs are looked for (synthetic keeper league fixture, no real league)."""

from __future__ import annotations

from typing import Any

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague, SleeperPick
from ontheclock.recommend.keeper_league import (
    MAX_LEAGUE_HOPS,
    costs_of,
    format_of,
    newest_draft,
    read_league,
    scoring_of,
)
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.unit.test_keeper_league import LEAGUE_ID, ME, PAST_LEAGUE_ID, SCENARIO, _setup


def _league(**changes: Any) -> SleeperLeague:
    raw = load_sleeper(SCENARIO, "league")
    settings = raw["settings"] | changes.pop("settings", {})
    return SleeperLeague.model_validate(raw | changes | {"settings": settings})


def _draft(**changes: Any) -> SleeperDraft:
    raw = load_sleeper(SCENARIO, "draft")
    settings = raw["settings"] | changes.pop("settings", {})
    return SleeperDraft.model_validate(raw | changes | {"settings": settings})


# ------------------------------------------------------------------ the format


def test_scoring_buckets_include_their_lower_edge() -> None:
    assert scoring_of({"rec": 0.75})[0] == "ppr"
    assert scoring_of({"rec": 0.74})[0] == "half"
    assert scoring_of({"rec": 0.25})[0] == "half"
    assert scoring_of({"rec": 0.24})[0] == "std"


def test_team_count_falls_back_to_the_settings_then_twelve() -> None:
    assert format_of(_league(total_rosters=None, settings={"num_teams": 10}), None, ME).teams == 10
    assert format_of(_league(total_rosters=14, settings={"num_teams": 10}), None, ME).teams == 14
    bare = _league(total_rosters=None, settings={"num_teams": None})
    assert format_of(bare, None, ME).teams == 12


def test_team_count_is_held_to_two_through_twenty() -> None:
    assert format_of(_league(total_rosters=1), None, ME).teams == 2
    assert format_of(_league(total_rosters=2), None, ME).teams == 2
    assert format_of(_league(total_rosters=20), None, ME).teams == 20
    assert format_of(_league(total_rosters=24), None, ME).teams == 20


def test_bench_is_held_to_thirty() -> None:
    thirty = ["QB", *["BN"] * 30]
    assert format_of(_league(roster_positions=thirty), None, ME).bench == 30
    assert format_of(_league(roster_positions=[*thirty, "BN"]), None, ME).bench == 30


def test_no_coming_draft_means_a_200_dollar_snake_with_no_reversal() -> None:
    fmt = format_of(_league(), None, ME)
    assert (fmt.draft_type, fmt.budget, fmt.reversal_round, fmt.slot) == ("snake", 200, 0, None)


def test_coming_draft_without_a_reversal_or_budget() -> None:
    draft = _draft(settings={"reversal_round": None, "budget": None})
    fmt = format_of(_league(), draft, ME)
    assert (fmt.reversal_round, fmt.budget, fmt.slot) == (0, 200, 4)


def test_auction_budget_is_held_to_one_through_a_thousand() -> None:
    def budget(amount: int) -> int:
        draft = _draft(type="auction", settings={"budget": amount})
        fmt = format_of(_league(), draft, ME)
        assert fmt.draft_type == "auction"
        return fmt.budget

    assert budget(1000) == 1000
    assert budget(1500) == 1000
    assert budget(1) == 1
    assert budget(-5) == 1


def test_draft_slot_must_be_a_seat_in_the_league() -> None:
    def slot(seat: int) -> int | None:
        return format_of(_league(), _draft(draft_order={ME: seat}), ME).slot

    assert [slot(s) for s in (0, 1, 12, 13)] == [None, 1, 12, None]


def test_max_keepers_is_held_to_the_calculators_range() -> None:
    assert format_of(_league(settings={"max_keepers": 9}), None, ME).max_keepers == 6
    assert format_of(_league(settings={"max_keepers": 0}), None, ME).max_keepers is None


# ------------------------------------------------------------------- the costs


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


def test_an_auction_cost_is_marked_drafted() -> None:
    got = costs_of(["1", "2"], [_pick("1", 3, amount=42)], auction=True, rounds_earlier=0)
    assert [(c.price, c.drafted) for c in got] == [(42, True), (None, False)]


def test_newest_draft_is_by_season_then_start_time() -> None:
    def done(draft_id: str, season: str, start: int | None) -> SleeperDraft:
        return _draft(draft_id=draft_id, season=season, start_time=start, status="complete")

    drafts = [done("11", "2026", None), done("12", "2026", 5), done("13", "2025", 9)]
    newest = newest_draft(drafts, complete=True)
    assert newest is not None
    assert newest.draft_id == "12"
    only_unset = newest_draft([done("11", "2026", None), done("13", "2025", 9)], complete=True)
    assert only_unset is not None
    assert only_unset.draft_id == "11"


async def test_read_league_by_default_costs_last_seasons_round(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    # 5020 went 21st in last season's 12-team draft: round 2.
    _setup(fake_sleeper, ["5020"])
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.rounds_earlier == 0
    assert [(c.player_id, c.round) for c in read.candidates] == [("5020", 2)]


async def test_read_league_takes_the_newest_complete_draft_not_an_older_one(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    _setup(fake_sleeper, ["5020"])
    fake_sleeper.add_past_season(
        SCENARIO, league_id="1040000000000000001", season="2025", current_league_id=PAST_LEAGUE_ID
    )
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.cost_season == "2026"


def _chain(fake: FakeSleeperAPI, complete_at: int) -> None:
    """Renewed leagues back from the current one; only the ``complete_at``-th back has
    a finished draft."""
    _setup(fake, ["5020"])
    newer = LEAGUE_ID
    for back in range(1, complete_at + 1):
        league_id = f"10{back}0000000000000001"
        fake.add_past_season(
            SCENARIO,
            league_id=league_id,
            season=str(2027 - back),
            current_league_id=newer,
            status="complete" if back == complete_at else "pre_draft",
        )
        newer = league_id


async def test_costs_are_looked_for_two_renewed_leagues_back(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    assert MAX_LEAGUE_HOPS == 2
    _chain(fake_sleeper, complete_at=2)
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.cost_season == "2025"
    assert read.candidates[0].round == 2


async def test_costs_are_not_looked_for_three_renewed_leagues_back(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    _chain(fake_sleeper, complete_at=3)
    read = await read_league(sleeper_client, LEAGUE_ID, "tacotuesday")
    assert read.cost_season is None
    assert read.candidates[0].drafted is False
