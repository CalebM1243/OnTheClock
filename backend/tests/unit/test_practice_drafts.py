"""Practice drafts: the limits, the view, the person's picks and the league practice."""

from __future__ import annotations

import asyncio
import itertools
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.practice.drafts import (
    AVAILABLE_MAX,
    MAX_OWN_UNDOS,
    NO_STYLES,
    NothingToUndoError,
    PlayerUnavailableError,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    PracticeLimits,
    StaleBoardError,
    name_matches,
    search_form,
)
from ontheclock.practice.league import YOU, PracticeSettings
from ontheclock.prediction.live import LivePredictor
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import follower, make_table
from tests.unit.test_practice_espn import snapshot

SETTINGS = PracticeSettings(teams=4, bench=6, slot=2)
LEAGUE = "1180000000000000001"


def service(players: int = 300, strength: float = 6.0) -> PredictionService:
    table = make_table(players, key="2027/ppr")
    model = follower(strength)

    def predictor_for(_context: object) -> LivePredictor:
        return LivePredictor(model, table, runs=50, max_rounds=None, team_range=None)

    return PredictionService(predictor_for, PredictionLimits(runs=50, workers=1))


def drafts(
    predictions: PredictionService | None = None,
    sleeper: SleeperClient | None = None,
    **kwargs: object,
) -> PracticeDrafts:
    values: dict[str, object] = {"season": lambda: "2027", "seed": 7, **kwargs}
    held = predictions if predictions is not None else service()  # an empty service is falsy
    return PracticeDrafts(held, sleeper, **values)  # type: ignore[arg-type]


async def take_best(draft: PracticeDraft) -> None:
    (best,) = await draft.available(limit=1)
    await draft.pick(best.player_id)


# ------------------------------------------------------------------- the limits


def test_the_limits_by_default() -> None:
    limits = PracticeLimits()
    assert limits.max_drafts == 60
    assert limits.per_client == 2
    assert limits.idle_seconds == 3 * 3600
    assert limits.max_seconds == 12 * 3600
    assert limits.cpu_seconds == 20
    assert limits.room_shift == 0.25


@pytest.mark.parametrize(
    "bad",
    [
        {"max_drafts": 0},
        {"per_client": 0},
        {"idle_seconds": 0},
        {"max_seconds": 0},
        {"cpu_seconds": 0},
        {"cpu_seconds": -1},
        {"room_shift": -0.01},
    ],
)
def test_limits_that_cant_work_are_refused(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        PracticeLimits(**bad)  # type: ignore[arg-type]


def test_the_smallest_limits_are_allowed() -> None:
    limits = PracticeLimits(
        max_drafts=1, per_client=1, idle_seconds=0.1, max_seconds=0.1, cpu_seconds=0.1
    )
    assert (limits.max_drafts, limits.per_client) == (1, 1)
    assert PracticeLimits(room_shift=0).room_shift == 0


async def test_one_draft_a_client_replaces_the_last() -> None:
    held = drafts(limits=PracticeLimits(per_client=1, max_drafts=2))
    first = await held.create(SETTINGS, owner=None, client="c")
    second = await held.create(SETTINGS, owner=None, client="c")
    assert held.get(first.draft_id) is None
    assert held.get(second.draft_id) is second
    assert len(held) == 1


# ------------------------------------------------------------- the players left


async def test_the_list_of_players_left_is_sixty_long_by_default_and_at_least_one() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    assert len(await draft.available()) == 60
    assert len(await draft.available(limit=0)) == 1
    assert len(await draft.available(limit=-5)) == 1


async def test_the_list_of_players_left_holds_at_most_three_hundred() -> None:
    big = PracticeSettings(teams=16, bench=6, slot=1)  # 240 picks: a 400-player board
    draft = await drafts(service(players=500)).create(big, owner=None, client="c")
    assert len(await draft.available(limit=10_000)) == AVAILABLE_MAX == 300


async def test_the_adp_shown_is_the_public_one_for_the_leagues_size_to_one_decimal() -> None:
    draft = await drafts(limits=PracticeLimits(room_shift=0)).create(
        SETTINGS, owner=None, client="c"
    )
    shown = {p.player_id: p for p in await draft.available(limit=300)}
    # ADP 5 of a 12-team table is pick 5 * 4 / 12 of a 4-team draft; never before pick 1.
    assert shown["p004"].adp == 1.7
    assert shown["p010"].adp == 3.7
    assert shown["p001"].adp == 1.0
    assert shown["p004"].name == "Player 4"
    assert shown["p004"].position == "K"


# --------------------------------------------------------------------- the view


async def test_the_view_names_the_teams_and_shows_the_last_twelve_picks() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    await take_best(draft)
    view = await draft.view()
    picks = draft.engine.picks
    assert view.picks_made == len(picks) == 6  # the person is on the clock at pick 7
    assert [r.pick_no for r in view.recent] == list(range(1, 7))
    for _ in range(3):
        await take_best(draft)
    view = await draft.view()
    picks = draft.engine.picks
    assert len(picks) > 12
    assert len(view.recent) == 12
    assert [r.pick_no for r in view.recent] == [p.pick_no for p in picks[-12:]]
    for shown, pick in zip(view.recent, picks[-12:], strict=True):
        mine = pick.manager.platform_id == "m2"
        assert shown.is_you is mine
        assert shown.team == (YOU if mine else f"Team {pick.manager.platform_id[1:]}")
        assert shown.name == pick.player.name
    assert [r.pick_no for r in view.mine] == [p.pick_no for p in picks if p.draft_slot == 2]
    assert [(m.slot, m.name) for m in view.leaguemates] == [
        (1, "Team 1"),
        (2, YOU),
        (3, "Team 3"),
        (4, "Team 4"),
    ]
    assert view.manager_id == "m2"
    assert view.clock is not None
    assert view.clock_team == YOU


# ------------------------------------------------------------- the person's turn


async def test_the_person_may_take_the_best_player_on_the_board() -> None:
    first = PracticeSettings(teams=4, bench=6, slot=1)
    draft = await drafts(limits=PracticeLimits(room_shift=0)).create(first, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    assert not draft.engine.picks
    assert draft._live.universe.player_ids[0] == "p000"
    with pytest.raises(PlayerUnavailableError):
        await draft.pick("nobody")  # not the player at the top of the board
    assert not draft.engine.picks
    view = await draft.pick("p000")
    assert view.mine[0].name == "Player 0"


async def test_taking_a_pick_back_gives_the_turn_the_player_and_the_board_back() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    assert not (await draft.view()).can_undo
    with pytest.raises(NothingToUndoError, match="no pick to take back"):
        await draft.undo()
    opened = await draft.view()
    before, taste = await draft.available(limit=300), draft._live.universe
    await take_best(draft)
    second = await draft.view()
    await take_best(draft)
    # Two of the person's turns, one press each; the picks of the seats after them go too.
    view = await draft.undo()
    assert (view.picks_made, view.your_turn, len(view.mine)) == (second.picks_made, True, 1)
    view = await draft.undo()
    assert (view.picks_made, view.your_turn, view.can_undo) == (opened.picks_made, True, False)
    assert await draft.available(limit=300) == before
    assert draft._live.universe is taste, "the room keeps its taste"
    # Board, source and pick model agree on who is gone, and the draft goes on to its end.
    while not (await draft.view()).complete:
        await take_best(draft)
        live = draft._live
        gone = {p.player.platform_id for p in draft.engine.picks}
        assert {live.universe.player_ids[j] for j in np.flatnonzero(~live.state.available[0])} == (
            gone
        )
        assert await draft.source.fetch_picks(draft.context) == list(draft.engine.picks)
    with pytest.raises(NothingToUndoError, match="over"):
        await draft.undo()


async def test_a_stale_undo_changes_nothing_and_there_are_only_so_many() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    await take_best(draft)
    made = len(draft.engine.picks)
    with pytest.raises(StaleBoardError):
        await draft.undo(expected=made - 1)
    assert len(draft.engine.picks) == made
    for _ in range(MAX_OWN_UNDOS):
        assert (await draft.view()).can_undo
        await draft.undo(expected=len(draft.engine.picks))
        await take_best(draft)
    assert not (await draft.view()).can_undo
    with pytest.raises(NothingToUndoError, match="picks in one practice draft"):
        await draft.undo()


async def test_a_draft_the_person_starts_is_not_over_before_it_begins() -> None:
    first = PracticeSettings(teams=4, bench=6, slot=1)
    draft = await drafts().create(first, owner=None, client="c")
    seen: list[object] = []

    async def read() -> None:
        async for event in draft.source.events():
            seen.append(event)

    reader = asyncio.create_task(read())
    await asyncio.sleep(0.05)
    assert not reader.done(), "nobody has picked: the source must keep following"
    assert len(seen) == 1
    reader.cancel()


async def test_a_random_slot_can_be_any_of_the_teams() -> None:
    slots = set()
    for seed in range(16):
        held = drafts(seed=seed)
        draft = await held.create(PracticeSettings(teams=4), owner=None, client="c")
        slots.add((await draft.view()).slot)
    assert slots == {1, 2, 3, 4}


# ----------------------------------------------------------- the computer seats


async def test_the_computer_seats_are_cut_off_only_past_their_time() -> None:
    """Drawn from the model (here: the worst player left) while the clock reads exactly
    the cut-off; the best player left only once it is past."""

    def held(after: float) -> PracticeDrafts:
        # created_at and the cut-off are read at 0; every later look at the clock reads
        # ``after``.
        calls = itertools.count()
        predictions = service(strength=-8.0)
        limits = PracticeLimits(cpu_seconds=1.0, room_shift=0)
        return drafts(
            predictions, limits=limits, monotonic=lambda: 0.0 if next(calls) < 2 else after
        )

    on_time = await held(1.0).create(SETTINGS, owner=None, client="c")
    (drawn,) = on_time.engine.picks
    assert int(drawn.player.platform_id.removeprefix("p")) > 100
    late = await held(1.001).create(SETTINGS, owner=None, client="c")
    (hurried,) = late.engine.picks
    assert hurried.player.platform_id == "p000"


async def test_a_room_with_a_full_spread_of_taste_drafts_from_its_own_board() -> None:
    draft = await drafts(limits=PracticeLimits(room_shift=1.0)).create(
        SETTINGS, owner=None, client="c"
    )
    assert isinstance(draft, PracticeDraft)
    room = draft._live.universe.player_ids
    assert list(room) != sorted(room)


async def test_a_board_that_runs_out_ends_the_draft_with_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A list this short is refused before the draft; past that check, it still ends cleanly.
    monkeypatch.setattr(PracticeDraft, "for_everyone", 1_000)
    ended: list[str] = []
    held = drafts(service(players=2), on_end=lambda d: ended.append(d.draft_id))
    last = PracticeSettings(teams=4, bench=6, slot=4)  # three computer picks, two players
    with pytest.raises(PracticeError, match="no players are left"):
        await held.create(last, owner=None, client="c")
    assert len(held) == 0
    assert len(ended) == 1


# ----------------------------------------------------------------- the registry


async def test_the_hub_gets_the_source_of_a_draft_being_held_only() -> None:
    held = drafts()
    draft = await held.create(SETTINGS, owner=None, client="c")
    assert held.source_for(draft.draft_id) is draft.source
    held.end(draft.draft_id)
    with pytest.raises(NotFoundError):
        held.source_for(draft.draft_id)
    with pytest.raises(NotFoundError):
        held.source_for("practice-" + "0" * 32)


# ------------------------------------------------------------- a Sleeper league


async def test_a_league_cant_be_read_without_a_sleeper_client() -> None:
    with pytest.raises(PracticeError, match="can't be read here"):
        await drafts().peek_league(LEAGUE)


async def test_a_league_practice_needs_the_persons_team_and_one_in_the_league(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    with pytest.raises(PracticeError, match="which team is yours"):
        await held.create(PracticeSettings(sleeper_league=LEAGUE), owner=None, client="c")
    with pytest.raises(PracticeError, match="isn't in this league"):
        await held.create(
            PracticeSettings(sleeper_league=LEAGUE, team="99"), owner=None, client="c"
        )
    assert len(held) == 0


async def test_a_league_that_cant_be_practiced_says_why(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = []
    held = drafts(sleeper=sleeper_client)
    with pytest.raises(PracticeError, match="no draft"):
        await held.peek_league(LEAGUE)
    with pytest.raises(PracticeError, match="no draft"):
        await held.create(PracticeSettings(sleeper_league=LEAGUE, team="5"), owner=None, client="c")


async def test_a_league_is_practiced_in_its_board_order_with_its_names(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    teams = dict(await held.peek_league(LEAGUE))
    assert list(teams) == [str(n) for n in range(1, 13)]  # 2 before 10 (#1553)
    assert teams["12"] == "Team 12"  # a team nobody owns has no name of its own
    draft = await held.create(
        PracticeSettings(sleeper_league=LEAGUE, team="5"), owner=None, client="c"
    )
    view = await draft.view()
    assert view.slot == 9  # roster 5 drafts ninth in this league
    assert view.manager_id == "5"
    assert view.your_turn
    assert view.picks_made == 8
    mates = view.leaguemates
    assert [m.slot for m in mates] == list(range(1, 13))
    names = {m.slot: m.name for m in mates}
    assert names[9] == YOU
    assert [m.name for m in mates].count(YOU) == 1
    assert names[6] == teams["12"]  # nobody's
    assert names[1] == draft.context.manager("9").name
    # The advice and the report beside the page call every other team the same.
    managers = {m.draft_slot: m.name for m in draft.context.managers}
    assert {s: n for s, n in managers.items() if s != 9} == {
        s: n for s, n in names.items() if s != 9
    }
    assert all(r.team == names[r.pick_no] for r in view.recent)
    assert NO_STYLES in view.notes


@pytest.mark.parametrize(("spot", "named"), [(2, None), (6, "Team 12")])
async def test_a_league_practice_from_another_spot_swaps_two_teams(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, spot: int, named: str | None
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    plain = await held.create(
        PracticeSettings(sleeper_league=LEAGUE, team="5"), owner=None, client="c"
    )
    before = {m.slot: m.name for m in (await plain.view()).leaguemates}
    draft = await held.create(
        PracticeSettings(sleeper_league=LEAGUE, team="5", slot=spot), owner=None, client="c"
    )
    view = await draft.view()
    after = {m.slot: m.name for m in view.leaguemates}
    # The other team takes the person's old spot and keeps its name.
    other = named or before[spot]
    assert view.slot == spot
    assert view.picks_made == spot - 1
    assert after == {**before, spot: YOU, 9: other}
    assert f"You swapped spots with {other} for this practice." in view.notes


async def test_asking_for_the_leagues_own_spot_changes_nothing(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    draft = await held.create(
        PracticeSettings(sleeper_league=LEAGUE, team="5", slot=9), owner=None, client="c"
    )
    view = await draft.view()
    assert view.slot == 9
    assert not [n for n in view.notes if "swapped" in n]


async def test_an_espn_league_practice_from_another_spot(fake_sleeper: FakeSleeperAPI) -> None:
    held = drafts()
    held.espn_leagues.put("c", "424242", snapshot(3))
    plain = await held.create(PracticeSettings(espn_league="424242"), owner=None, client="c")
    was = await plain.view()
    spot = 1 if was.slot != 1 else 2
    draft = await held.create(
        PracticeSettings(espn_league="424242", slot=spot), owner=None, client="c"
    )
    view = await draft.view()
    before = {m.slot: m.name for m in was.leaguemates}
    after = {m.slot: m.name for m in view.leaguemates}
    assert view.slot == spot
    assert after == {**before, spot: YOU, was.slot: before[spot]}
    assert f"You swapped spots with {before[spot]} for this practice." in view.notes
    with pytest.raises(PracticeError, match="draft spots are 1 to 10"):
        await held.create(PracticeSettings(espn_league="424242", slot=11), owner=None, client="c")


async def test_a_spot_the_league_doesnt_have_or_one_given_by_hand_is_refused(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    with pytest.raises(PracticeError, match="draft spots are 1 to 12"):
        await held.create(
            PracticeSettings(sleeper_league=LEAGUE, team="5", slot=13), owner=None, client="c"
        )
    with pytest.raises(PracticeError, match="own draft order"):
        await held.create(
            PracticeSettings(sleeper_league=LEAGUE, team="5", slot=2, mode="byHand"),
            owner=None,
            client="c",
        )
    assert len(held) == 0


# ------------------------------------------------- players only the advice can name


def extras(count: int = 6) -> list[PlayerRef]:
    return [
        PlayerRef(
            platform_id=f"x{i:02d}",
            player_key=f"sleeper:x{i:02d}",
            name=f"Extra Kicker {i}",
            position=Position.K,
            nfl_team="DAL",
        )
        for i in range(count)
    ]


async def _extra_players(_season: str) -> list[PlayerRef]:
    return extras()


@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_a_player_only_the_advice_names_can_be_found_and_taken(seed: int) -> None:
    first = PracticeSettings(teams=4, bench=6, slot=1)
    held = drafts(extra_players=_extra_players, seed=seed, limits=PracticeLimits(room_shift=0))
    draft = await held.create(first, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    found = await draft.available(query="Extra Kicker 3")
    assert [p.player_id for p in found] == ["x03"]
    view = await draft.pick("x03")
    assert [p.name for p in view.mine] == ["Extra Kicker 3"]
    with pytest.raises(PlayerUnavailableError):
        await draft.pick("x03")  # now taken


async def test_added_players_sit_after_every_listed_one_so_the_computer_is_unchanged() -> None:
    first = PracticeSettings(teams=4, bench=6, slot=1)
    kept = []
    for extra in (None, _extra_players):
        held = drafts(extra_players=extra, seed=5, limits=PracticeLimits(room_shift=0))
        draft = await held.create(first, owner=None, client="c")
        assert isinstance(draft, PracticeDraft)
        for _ in range(10):
            await take_best(draft)
        kept.append([pick.player.player_key for pick in draft.engine.picks])
    assert kept[0] == kept[1]
    assert len(kept[0]) >= 40


async def test_a_failing_source_of_added_players_does_not_stop_a_practice_draft() -> None:
    async def broken(_season: str) -> list[PlayerRef]:
        raise RuntimeError("no projections")

    draft = await drafts(extra_players=broken).create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    assert await draft.available(query="Extra") == []


@pytest.mark.parametrize(
    ("needle", "name"),
    [
        ("James Cook", "James Cook III"),
        ("James Cook III", "James Cook"),
        ("Amon-Ra St Brown", "Amon-Ra St. Brown"),
        ("Amon Ra St Brown", "Amon-Ra St. Brown"),
        ("DAndre Swift", "D'Andre Swift"),
        ("dandre swift", "D\u2019Andre Swift"),
        ("Marvin Harrison", "Marvin Harrison Jr."),
        ("Jose", "José Ramirez"),
        ("Kenneth Walker", "Kenneth Walker III"),
    ],
)
def test_search_ignores_suffixes_periods_apostrophes_hyphens_and_accents(
    needle: str, name: str
) -> None:
    assert name_matches(needle, name)


def test_search_still_tells_players_apart() -> None:
    assert not name_matches("James Conner", "James Cook III")
    assert not name_matches("Cook III Smith", "James Cook")


async def test_a_player_on_both_lists_is_shown_once() -> None:
    both = PlayerRef(
        platform_id="p005",
        player_key="sleeper:p005",
        name="Player 5",
        position=Position.WR,
        nfl_team=None,
    )

    async def added(_season: str) -> list[PlayerRef]:
        return [both, *extras(2)]

    draft = await drafts(extra_players=added).create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    shown = [p.player_id for p in await draft.available(limit=300)]
    assert shown.count("p005") == 1
    assert shown.count("x00") == 1


def _service_with_no_position_for(player_id: str) -> PredictionService:
    """A service whose table lists ``player_id`` with no fantasy position (a two-way player
    Sleeper calls a defensive back)."""
    table = make_table(300, key="2027/ppr")
    entries = tuple(
        e.model_copy(update={"position": None}) if e.player_id == player_id else e
        for e in table.entries
    )
    held = table.model_copy(update={"entries": entries})

    def predictor_for(_context: object) -> LivePredictor:
        return LivePredictor(follower(6.0), held, runs=50, max_rounds=None, team_range=None)

    return PredictionService(predictor_for, PredictionLimits(runs=50, workers=1))


async def _position_shown(player_id: str, added: list[PlayerRef]) -> str | None:
    async def extra(_season: str) -> list[PlayerRef]:
        return added

    held = drafts(_service_with_no_position_for(player_id), extra_players=extra)
    draft = await held.create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    (found,) = [p for p in await draft.available(limit=300) if p.player_id == player_id]
    return found.position


async def test_a_player_the_table_has_no_position_for_gets_the_one_the_projections_read() -> None:
    twoway = PlayerRef(
        platform_id="p007",
        player_key="sleeper:p007",
        name="Player 7",
        position=Position.WR,
        nfl_team=None,
    )
    assert await _position_shown("p007", [twoway]) == "WR"


async def test_a_two_way_player_drafted_is_on_the_board_with_the_projections_position() -> None:
    twoway = PlayerRef(
        platform_id="p007",
        player_key="sleeper:p007",
        name="Player 7",
        position=Position.WR,
        nfl_team=None,
    )

    async def extra(_season: str) -> list[PlayerRef]:
        return [twoway]

    held = drafts(_service_with_no_position_for("p007"), extra_players=extra)
    draft = await held.create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    view = await draft.pick("p007")
    assert [p.position for p in view.mine if p.name == "Player 7"] == ["WR"]
    assert [p.player.position for p in draft.engine.picks if p.player.platform_id == "p007"] == [
        Position.WR
    ]


async def test_a_player_with_no_position_anywhere_stays_without_one() -> None:
    assert await _position_shown("p007", extras(2)) is None


async def test_a_position_the_table_has_is_never_replaced_by_the_projections_one() -> None:
    other = PlayerRef(
        platform_id="p008",
        player_key="sleeper:p008",
        name="Player 8",
        position=Position.K,
        nfl_team=None,
    )

    async def extra(_season: str) -> list[PlayerRef]:
        return [other]

    draft = await drafts(extra_players=extra).create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    (found,) = [p for p in await draft.available(limit=300) if p.player_id == "p008"]
    assert found.position == "QB"  # the table's, not the K the projections gave


async def test_added_players_come_after_the_listed_ones_in_the_order_given() -> None:
    draft = await drafts(extra_players=_extra_players).create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    shown = [p.player_id for p in await draft.available(limit=300)]
    assert shown[-6:] == [f"x{i:02d}" for i in range(6)]
    adps = [p.adp for p in await draft.available(limit=300)]
    assert adps == sorted(adps)


@pytest.mark.parametrize("text", [".", "'", "-", "\u2019"])
async def test_a_search_of_only_marks_finds_nobody(text: str) -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    assert await draft.available(query=text, limit=300) == []


async def test_a_search_of_only_a_suffix_is_what_was_typed() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    assert await draft.available(query="Jr", limit=300) == []  # nobody here has one
    assert len(await draft.available(query="", limit=300)) > 100


def test_a_suffix_is_dropped_only_after_another_word() -> None:
    assert search_form("V") == "v"
    assert search_form("Jr.") == "jr"
    assert search_form("Marvin Harrison Jr.") == "marvin harrison"
    assert not name_matches(".", "Player 1")


_CASES = json.loads(
    (
        Path(__file__).resolve().parents[3]
        / "clients"
        / "tests"
        / "fixtures"
        / "name-search-cases.json"
    ).read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", _CASES["forms"], ids=lambda case: repr(case["text"]))
def test_search_form_gives_the_forms_the_panels_finder_is_tested_against(
    case: dict[str, str],
) -> None:
    """The panel's finder (``clients/src/core/finder.ts``) reads names by the same rule:
    both sides are tested against the one table of cases."""
    assert search_form(case["text"]) == case["form"]


@pytest.mark.parametrize(
    "case", _CASES["matches"], ids=lambda case: f"{case['needle']!r} in {case['name']!r}"
)
def test_name_matches_gives_the_answers_the_panels_finder_is_tested_against(
    case: dict[str, Any],
) -> None:
    assert name_matches(case["needle"], case["name"]) is case["match"]


# --------------------------------------------------------------- enough players


@pytest.mark.parametrize("draft_type", ["snake", "auction"])
async def test_a_draft_longer_than_the_player_list_is_refused_at_the_start(draft_type: str) -> None:
    held = drafts(service(players=100))
    long = PracticeSettings(teams=10, bench=6, slot=2, draft_type=draft_type)  # type: ignore[arg-type]
    before = await held.create(SETTINGS, owner="me", client="me")
    with pytest.raises(PracticeError, match="enough players"):
        await held.create(long, owner="me", client="me")
    assert held.get(before.draft_id) is before


async def test_a_team_is_called_the_same_by_the_page_and_the_advice(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    held = drafts(sleeper=sleeper_client)
    draft = await held.create(
        PracticeSettings(sleeper_league=LEAGUE, team="5"), owner=None, client="c"
    )
    context = draft.context
    # The list to choose your team from goes by username: the page finds yours by it.
    users = {
        u["user_id"]: u["display_name"] for u in fake_sleeper.responses[f"/league/{LEAGUE}/users"]
    }
    teams = dict(await held.peek_league(LEAGUE))
    for m in context.managers:
        if m.user_id is not None:
            assert teams[m.platform_id] == users[m.user_id]
    shown = {mate.slot: mate.name for mate in (await draft.view()).leaguemates}
    others = [m for m in context.managers if m.platform_id != "5"]
    assert [shown[m.draft_slot or 0] for m in others] == [m.name for m in others]
    assert any(m.team_name and teams[m.platform_id] != m.team_name for m in others)
