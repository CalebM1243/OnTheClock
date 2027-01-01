"""Reading Sleeper's draft, picks and waiver rules when a field is empty or missing: what
no test noticed when the code was broken on purpose."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import TypeAdapter

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.espn.projections import EspnWeek
from ontheclock.adapters.sleeper.mapping import build_context, map_picks
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperUser,
)
from ontheclock.domain import DraftContext, DraftType, Position, RosterSlot
from ontheclock.waivers.addable import Add, espn_addable, last_run, run_schedule, sleeper_addable
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.sleeper_average import SleeperAverage, average_players
from tests.conftest import FIXED_NOW, load_sleeper
from tests.unit.test_sleeper_average import espn_line, live, sleeper_row, table

KEEPER_LEAGUE = "league_snake_3rr"
PICKS = TypeAdapter(list[SleeperPick])


def _mock(**changes: Any) -> DraftContext:
    return build_context(
        SleeperDraft.model_validate(load_sleeper("mock_linear", "draft") | changes)
    )


def _league(*, users: Any = None, **changes: Any) -> DraftContext:
    def read(kind: str) -> Any:
        return load_sleeper(KEEPER_LEAGUE, kind)

    return build_context(
        SleeperDraft.model_validate(read("draft")),
        league=SleeperLeague.model_validate(read("league") | changes),
        users=TypeAdapter(list[SleeperUser]).validate_python(
            read("users") if users is None else users
        ),
        rosters=TypeAdapter(list[SleeperRoster]).validate_python(read("rosters")),
    )


# ------------------------------------------------------------------- whose turn, whose pick


def test_a_mock_whose_order_is_not_drawn_yet_says_so() -> None:
    assert _mock().has_pick_order
    waiting = _mock(draft_order=None)
    assert not waiting.has_pick_order
    assert waiting.slot_to_manager_id == {}


def test_a_mock_auctions_sale_belongs_to_the_seat_that_paid() -> None:
    auction = _mock(type="auction")
    assert auction.settings.draft_type is DraftType.AUCTION
    raw = load_sleeper("mock_linear", "picks")[:1]
    raw[0] |= {"roster_id": None, "draft_slot": 3}
    [sale] = map_picks(PICKS.validate_python(raw), auction, FIXED_NOW)
    assert sale.manager.platform_id == "3"


def test_only_an_auction_has_a_nomination_clock() -> None:
    raw = load_sleeper("mock_linear", "draft")["settings"] | {"nomination_timer": 30}
    assert _mock(settings=raw).settings.nomination_timer_seconds is None
    assert _mock(settings=raw, type="auction").settings.nomination_timer_seconds == 30


@pytest.mark.parametrize(
    ("first", "last", "name"),
    [(None, "Defense", "Defense"), ("Cher", None, "Cher"), (None, None, None)],
)
def test_a_pick_with_half_a_name_is_read(first: Any, last: Any, name: str | None) -> None:
    raw = load_sleeper("mock_linear", "picks")[:1]
    raw[0]["metadata"] |= {"first_name": first, "last_name": last}
    [pick] = map_picks(PICKS.validate_python(raw), _mock(), FIXED_NOW)
    assert pick.player.name == (name or raw[0]["player_id"])


# ------------------------------------------------------------- a league that leaves things out


def test_a_member_without_any_settings_has_no_team_name() -> None:
    users = load_sleeper(KEEPER_LEAGUE, "users")
    for user in users:
        user["metadata"] = None
    managers = _league(users=users).managers
    assert {m.team_name for m in managers} == {None}
    assert managers[0].display_name == "Gridirongus"


def test_a_league_with_no_roster_or_scoring_falls_back_to_its_drafts() -> None:
    context = _league(roster_positions=[], scoring_settings={}, name="The league's own name")
    settings = load_sleeper(KEEPER_LEAGUE, "draft")["settings"]
    assert context.roster.count(RosterSlot.RB) == settings["slots_rb"]
    assert context.scoring.raw == {}
    label = load_sleeper(KEEPER_LEAGUE, "draft")["metadata"]["scoring_type"]
    assert context.scoring.platform_label == label
    assert context.scoring.points_per_reception == {"ppr": 1.0, "half_ppr": 0.5}[label]
    assert context.league_name == "The league's own name"


# --------------------------------------------------------------------------- waiver rules

WEDNESDAY = datetime(2027, 10, 6, 12, tzinfo=UTC)
RULES = {"waiver_day_of_week": 2.0, "waiver_clear_days": 2.0}


def _state(**changes: Any) -> Add:
    given: dict[str, Any] = {
        "settings": RULES,
        "transactions": [],
        "weeks": [WeekLines({}, WEDNESDAY)],
        "now": WEDNESDAY,
    } | changes
    return sleeper_addable(["p"], {"p": "BUF"}, **given)["p"]


def test_a_monday_waiver_day_is_a_day() -> None:
    assert run_schedule(RULES | {"waiver_day_of_week": 0.0}) == (0, 0)
    assert run_schedule(RULES | {"waiver_clear_days": 30.0}) == (2, 0)
    assert run_schedule(RULES | {"waiver_clear_days": 31.0}) is None


def test_before_todays_run_the_last_one_was_a_week_ago() -> None:
    # 6 October 2027 is a Wednesday; noon UTC is 5 AM Pacific, before a run at 9.
    run = last_run(WEDNESDAY, 2, 9)
    assert WEDNESDAY - run == timedelta(days=7) - timedelta(hours=4)


def test_a_week_with_no_games_puts_nobody_on_waivers() -> None:
    assert _state() is Add.NOW
    assert _state(weeks=[]) is Add.NOW


def test_a_game_this_minute_puts_its_players_on_waivers() -> None:
    def lines(kickoff: datetime) -> list[WeekLines]:
        return [WeekLines({"BUF": Game(None, None, True, kickoff)}, WEDNESDAY)]

    assert _state(weeks=lines(WEDNESDAY)) is Add.CLAIM
    assert _state(weeks=lines(WEDNESDAY + timedelta(minutes=1))) is Add.NOW
    # Rules that can't be read: a game in the last four days counts, an older one may not.
    unread: dict[str, Any] = {"settings": {}}
    assert _state(weeks=lines(WEDNESDAY - timedelta(days=3, hours=23)), **unread) is Add.CLAIM
    assert _state(weeks=lines(WEDNESDAY - timedelta(days=4, hours=1)), **unread) is Add.UNKNOWN


@pytest.mark.parametrize("stamp", [10**20, 0, -5, True, "1790000000000", None])
def test_a_drop_with_a_time_that_is_no_time_is_passed_over(stamp: object) -> None:
    drop = {"status": "complete", "drops": {"p": 1}, "status_updated": stamp}
    assert _state(transactions=[drop]) is Add.NOW


# ----------------------------------------------------------- ESPN's numbers read ahead of time


class _Espn:
    def __init__(self, fault: Exception | None = None) -> None:
        self.asked: list[tuple[int, int]] = []
        self.fault = fault

    async def week(self, season: int, week: int) -> None:
        self.asked.append((season, week))
        if self.fault is not None:
            raise self.fault


async def test_espns_week_is_read_ahead_and_a_failure_stays_quiet() -> None:
    espn = _Espn(RuntimeError("down"))
    average = SleeperAverage(espn, lambda: None)  # type: ignore[arg-type]
    await average.warm("2027", 5)
    await average.warm("next year", 5)
    assert espn.asked == [(2027, 5)]


def test_an_espn_player_whose_team_has_no_game_can_be_added() -> None:
    lines = WeekLines({"KC": Game(None, None, True, WEDNESDAY)}, WEDNESDAY)
    free: dict[str, tuple[str | None, int | None, str | None]] = {
        "bye": ("FREEAGENT", None, "BUF"),
        "no team": ("FREEAGENT", None, None),
        "just started": ("FREEAGENT", None, "KC"),
    }
    read_at = WEDNESDAY - timedelta(hours=1)
    assert espn_addable(free, read_at, WEDNESDAY, lines) == {
        "bye": Add.NOW,
        "no team": Add.NOW,
        "just started": Add.UNKNOWN,
    }


def test_a_player_sleeper_sent_no_row_for_costs_nobody_else_the_average() -> None:
    names = {"1": 11, "2": 12}
    index = SleeperIndex(
        SleeperPlayer(pid, f"Player {pid}", Position.RB, "ATL", espn_id=espn)
        for pid, espn in names.items()
    )
    week = EspnWeek(2026, 16, {e: espn_line(e, Position.RB, {24: 60.0}) for e in names.values()})
    players = {pid: live(pid, Position.RB, 10.0) for pid in names}
    rows = [sleeper_row("1", "RB", {"rush_yd": 100.0})]
    made = average_players(players, rows, week, index, table())
    assert made["1"].averaged
    assert made["2"] == players["2"]
