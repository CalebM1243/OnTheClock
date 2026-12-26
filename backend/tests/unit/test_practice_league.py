"""The league a practice draft is held in: the person's settings, or a Sleeper league."""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, RosterSlot
from ontheclock.practice.league import (
    MAX_HAND_PICKS,
    YOU,
    LeagueNotUsableError,
    PracticeSettings,
    context_for,
    read_sleeper_league,
    roster_for,
)
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180000000000000001"
DRAFT_PATH = "/draft/1180000000000000101"
# The fixture league's board: slot -> roster id.
BOARD = {1: "9", 2: "8", 3: "11", 4: "3", 5: "6", 6: "12", 7: "10", 8: "1", 9: "5", 10: "7"}
BOARD |= {11: "4", 12: "2"}


# ----------------------------------------------------------------- the settings


def test_the_persons_slot_must_be_one_of_the_teams() -> None:
    assert PracticeSettings(teams=8, slot=8).slot == 8
    with pytest.raises(ValidationError, match="past the last team"):
        PracticeSettings(teams=8, slot=9)
    # With a league, its own size decides (the settings' teams are not used).
    assert PracticeSettings(teams=8, slot=9, sleeper_league=LEAGUE).slot == 9


def test_the_settings_by_default() -> None:
    settings = PracticeSettings()
    assert settings.teams == 12
    assert settings.bench == 6
    assert settings.flex == 1
    assert settings.lineup == "1qb"
    assert settings.scoring == "ppr"
    assert settings.kicker is True
    assert settings.slot is None


@pytest.mark.parametrize(
    ("field", "most"),
    [("teams", 16), ("bench", 20), ("flex", 3), ("te_premium", 2.0)],
)
def test_the_largest_settings_allowed(field: str, most: float) -> None:
    assert getattr(PracticeSettings.model_validate({field: most}), field) == most
    with pytest.raises(ValidationError):
        PracticeSettings.model_validate({field: most + 1})


@pytest.mark.parametrize(("field", "least"), [("teams", 4), ("bench", 0), ("flex", 0)])
def test_the_smallest_settings_allowed(field: str, least: int) -> None:
    assert getattr(PracticeSettings.model_validate({field: least}), field) == least
    with pytest.raises(ValidationError):
        PracticeSettings.model_validate({field: least - 1})


def test_a_slot_and_a_team_id_are_bounded() -> None:
    assert PracticeSettings(teams=16, slot=16).slot == 16
    with pytest.raises(ValidationError):
        PracticeSettings(slot=17, sleeper_league=LEAGUE)
    with pytest.raises(ValidationError):
        PracticeSettings(slot=0)
    assert PracticeSettings(sleeper_league=LEAGUE, team="x" * 40).team == "x" * 40
    with pytest.raises(ValidationError):
        PracticeSettings(sleeper_league=LEAGUE, team="x" * 41)


def test_the_usual_roster() -> None:
    assert roster_for(PracticeSettings()).slots == {
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.WR: 2,
        RosterSlot.TE: 1,
        RosterSlot.FLEX: 1,
        RosterSlot.DEF: 1,
        RosterSlot.BENCH: 6,
        RosterSlot.K: 1,
    }


def test_the_roster_follows_the_lineup_kicker_flex_and_bench() -> None:
    two = roster_for(PracticeSettings(lineup="2qb")).slots
    assert two[RosterSlot.QB] == 2
    assert RosterSlot.SUPER_FLEX not in two
    sf = roster_for(PracticeSettings(lineup="sf")).slots
    assert sf[RosterSlot.QB] == 1
    assert sf[RosterSlot.SUPER_FLEX] == 1
    bare = roster_for(PracticeSettings(kicker=False, flex=0, bench=0)).slots
    assert set(bare) == {RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE, RosterSlot.DEF}
    assert roster_for(PracticeSettings(flex=3, bench=20)).slots[RosterSlot.FLEX] == 3


def test_the_context_is_a_snake_draft_with_the_person_in_their_slot() -> None:
    context = context_for(
        PracticeSettings(teams=6, bench=4), draft_id="practice-x", season="2027", slot=4
    )
    assert context.platform is Platform.SLEEPER
    assert context.draft_id == "practice-x"
    assert context.season == "2027"
    assert context.league_id is None
    assert context.status is DraftStatus.DRAFTING
    assert context.league_kind is LeagueKind.REDRAFT
    assert context.settings.draft_type is DraftType.SNAKE
    assert context.settings.teams == 6
    assert context.settings.rounds == 1 + 2 + 2 + 1 + 1 + 1 + 4 + 1
    assert context.slot_to_manager_id == {s: f"m{s}" for s in range(1, 7)}
    assert [(m.platform_id, m.draft_slot, m.display_name) for m in context.managers] == [
        ("m1", 1, "Team 1"),
        ("m2", 2, "Team 2"),
        ("m3", 3, "Team 3"),
        ("m4", 4, YOU),
        ("m5", 5, "Team 5"),
        ("m6", 6, "Team 6"),
    ]


@pytest.mark.parametrize(
    ("scoring", "lineup", "ppr", "label"),
    [
        ("ppr", "1qb", 1.0, "ppr"),
        ("half", "1qb", 0.5, "half_ppr"),
        ("std", "1qb", 0.0, "std"),
        ("half", "sf", 0.5, "2qb"),
        ("std", "2qb", 0.0, "2qb"),
    ],
)
def test_the_scoring_and_the_list_it_names(
    scoring: str, lineup: str, ppr: float, label: str
) -> None:
    settings = PracticeSettings.model_validate(
        {"scoring": scoring, "lineup": lineup, "te_premium": 0.5}
    )
    context = context_for(settings, draft_id="practice-x", season="2027", slot=1)
    assert context.scoring.points_per_reception == ppr
    assert context.scoring.te_reception_bonus == 0.5
    assert context.scoring.platform_label == label


# --------------------------------------------------------------- a Sleeper league


async def read(client: SleeperClient, seed: int = 0) -> Any:
    return await read_sleeper_league(
        client,
        LEAGUE,
        draft_id="practice-abc",
        season="2028",
        rng=random.Random(seed),  # noqa: S311 - not security
    )


def league_draft(fake: FakeSleeperAPI) -> dict[str, Any]:
    draft: dict[str, Any] = fake.responses[DRAFT_PATH]
    return draft


def small_league(fake: FakeSleeperAPI, teams: int) -> None:
    """The fixture league cut down to its first ``teams`` rosters, seated in id order."""
    draft = copy.deepcopy(league_draft(fake))
    draft["settings"]["teams"] = teams
    draft["slot_to_roster_id"] = {str(s): s for s in range(1, teams + 1)}
    fake.responses[f"/league/{LEAGUE}/drafts"] = [draft]
    rosters = fake.responses[f"/league/{LEAGUE}/rosters"]
    fake.responses[f"/league/{LEAGUE}/rosters"] = rosters[:teams]


async def test_a_league_is_read_as_a_draft_still_to_be_held(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    context = await read(sleeper_client)
    assert context.draft_id == "practice-abc"
    assert context.season == "2028"
    assert context.status is DraftStatus.DRAFTING
    assert context.league_kind is LeagueKind.REDRAFT  # a keeper league, practiced as redraft
    assert context.keepers == ()
    assert context.traded_picks == ()
    assert context.start_time is None
    assert context.settings.teams == 12
    # The board order the league's draft had is kept.
    assert context.slot_to_manager_id == BOARD
    assert {m.platform_id: m.draft_slot for m in context.managers} == {
        pid: slot for slot, pid in BOARD.items()
    }


async def test_a_league_with_no_draft_cant_be_practiced(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = []
    with pytest.raises(LeagueNotUsableError, match="no draft"):
        await read(sleeper_client)


@pytest.mark.parametrize(
    ("start_times", "seasons", "kind"),
    [
        ((1, 2), ("2027", "2027"), "auction"),  # the later start is the auction
        ((2, 1), ("2027", "2027"), "snake"),
        ((None, None), ("2026", "2027"), "auction"),  # no start times: the later season
        ((None, None), ("2027", "2026"), "snake"),
        ((None, 1), ("2028", "2027"), "auction"),  # a start time beats none
    ],
)
async def test_the_settings_come_from_the_latest_draft(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    start_times: tuple[int | None, int | None],
    seasons: tuple[str, str],
    kind: str,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    snake = copy.deepcopy(league_draft(fake_sleeper))
    auction = copy.deepcopy(snake)
    auction["type"] = "auction"
    auction["draft_id"] = "1180000000000000199"
    snake["start_time"], auction["start_time"] = start_times
    snake["season"], auction["season"] = seasons
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [snake, auction]
    assert (await read(sleeper_client)).settings.draft_type == kind


async def test_a_dynasty_league_cant_be_practiced(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["type"] = 2
    with pytest.raises(LeagueNotUsableError, match="dynasty"):
        await read(sleeper_client)


async def test_a_league_s_own_pick_clock_is_left_out(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert league_draft(fake_sleeper)["settings"]["pick_timer"] == 90
    assert (await read(sleeper_client)).settings.pick_timer_seconds is None


async def test_a_guillotine_league_keeps_its_kind_so_no_playoff_odds_are_shown(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert (await read(sleeper_client)).league_kind is LeagueKind.REDRAFT
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["type"] = 3
    assert (await read(sleeper_client)).league_kind is LeagueKind.GUILLOTINE


async def test_a_league_whose_settings_cant_be_read_is_refused(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft = copy.deepcopy(league_draft(fake_sleeper))
    draft["sport"] = "nba"
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [draft]
    with pytest.raises(LeagueNotUsableError, match="couldn't read this league"):
        await read(sleeper_client)


async def test_four_teams_is_the_smallest_league(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    small_league(fake_sleeper, 4)
    context = await read(sleeper_client)
    assert context.slot_to_manager_id == {1: "1", 2: "2", 3: "3", 4: "4"}
    small_league(fake_sleeper, 3)
    with pytest.raises(LeagueNotUsableError, match="teams"):
        await read(sleeper_client)


async def test_a_league_whose_teams_dont_match_its_draft_is_refused(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft = copy.deepcopy(league_draft(fake_sleeper))
    draft["settings"]["teams"] = 14
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [draft]
    with pytest.raises(LeagueNotUsableError, match="teams"):
        await read(sleeper_client)


@pytest.mark.parametrize(
    "board",
    [
        {"1": 1, "2": 2, "3": 3},  # a slot with nobody
        {"1": 1, "2": 2, "3": 3, "4": 3},  # a team in two slots
        {},  # no order yet
    ],
)
async def test_a_board_order_that_isnt_set_is_drawn_at_random(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, board: dict[str, int]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    small_league(fake_sleeper, 4)
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"][0]["slot_to_roster_id"] = board
    orders = set()
    for seed in range(6):
        context = await read(sleeper_client, seed)
        slots = context.slot_to_manager_id
        assert sorted(slots) == [1, 2, 3, 4]
        assert sorted(slots.values()) == ["1", "2", "3", "4"]
        assert {m.platform_id: m.draft_slot for m in context.managers} == {
            pid: slot for slot, pid in slots.items()
        }
        orders.add(tuple(slots.values()))
    assert len(orders) > 1  # drawn, not the order the rosters come in


def slots_of(**counts: int) -> dict[RosterSlot, int]:
    return {RosterSlot(name): count for name, count in counts.items()}


def test_the_leagues_own_slots_replace_the_usual_ones() -> None:
    settings = PracticeSettings(
        slots=slots_of(QB=1, RB=2, WR=3, TE=1, FLEX=0, DEF=1, BN=5),
        flex=3,
        bench=20,
        kicker=True,
    )
    assert roster_for(settings).slots == {
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.WR: 3,
        RosterSlot.TE: 1,
        RosterSlot.DEF: 1,
        RosterSlot.BENCH: 5,
    }
    context = context_for(settings, draft_id="d", season="2027", slot=1)
    assert context.roster.slots[RosterSlot.WR] == 3
    assert context.settings.rounds == 13


@pytest.mark.parametrize(
    ("slots", "label"),
    [
        ({"QB": 1, "RB": 2, "BN": 3}, "half_ppr"),
        ({"QB": 2, "RB": 2, "BN": 3}, "2qb"),
        ({"QB": 1, "SUPER_FLEX": 1, "BN": 3}, "2qb"),
    ],
)
def test_the_slots_pick_the_ranking_list(slots: dict[str, int], label: str) -> None:
    settings = PracticeSettings(scoring="half", slots=slots_of(**slots))
    context = context_for(settings, draft_id="d", season="2027", slot=1)
    assert context.scoring.platform_label == label


def test_six_point_passing_touchdowns_reach_the_scoring() -> None:
    usual = context_for(PracticeSettings(), draft_id="d", season="2027", slot=1)
    six = context_for(PracticeSettings(pass_td=6), draft_id="d", season="2027", slot=1)
    assert usual.scoring.passing_td_points == 4.0
    assert six.scoring.passing_td_points == 6.0
    assert league_table(six.scoring)["pass_td"] == 6.0
    with pytest.raises(ValidationError):
        PracticeSettings(pass_td=5)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "slots",
    [
        {},
        {"BN": 5},
        {"QB": 1, "DL": 1},
        {"RB": 11},
        {"QB": 10, "RB": 10, "WR": 1},
        {"RB": 10, "WR": 10, "BN": 17},
        {"RB": 1, "BN": 21},
        {"RB": -1},
    ],
)
def test_slots_past_the_limits_are_refused(slots: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        PracticeSettings.model_validate({"slots": slots})


def test_the_most_slots_allowed() -> None:
    settings = PracticeSettings(teams=16, slots=slots_of(RB=10, WR=10, BN=16))
    assert roster_for(settings).size * settings.teams <= MAX_HAND_PICKS
