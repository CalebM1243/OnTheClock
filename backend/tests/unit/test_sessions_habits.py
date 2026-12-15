"""Leaguemates' habits in words, from their past drafts."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from ontheclock.adapters.espn.history import EspnPastSeason, past_drafts
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import CorpusPick
from ontheclock.prediction.priors import HistoryReport, ManagerStart
from ontheclock.sessions.habits import _Draft, _drafts_of, habits_of, with_habits
from ontheclock.sessions.history import EspnHistory, HistorySettings
from ontheclock.sessions.predictions import ModelStore
from tests.espn_helpers import PICK_ORDER, espn_league, espn_past_season, owner_key
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_espn_history import Feeds, sleeper_index_payload

QB, RB, WR, TE, K, DEF = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K,
                          Position.DEF)  # fmt: skip


def draft(
    positions: list[Position],
    *,
    teams: int = 10,
    superflex: bool = False,
    adp: dict[str, float] | None = None,
    slot: int = 1,
) -> _Draft:
    """One manager's picks, one a round, from ``slot`` of a snake draft."""
    picks = []
    for round_no, position in enumerate(positions, start=1):
        column = slot if round_no % 2 else teams + 1 - slot
        number = (round_no - 1) * teams + column
        picks.append(
            CorpusPick(
                pick_no=number,
                round=round_no,
                team=slot,
                player_id=f"p{round_no}",
                position=position,
            )
        )
    return _Draft(tuple(picks), len(positions), teams, superflex, adp or {})


BALANCED = [RB, WR, WR, RB, QB, TE, WR, RB, WR, RB, WR, QB, TE, RB, K, DEF]


def test_a_balanced_draft_shows_no_habit() -> None:
    assert habits_of([draft(BALANCED)]) == ()


def test_early_qb_and_te_are_named_with_their_count() -> None:
    early = [QB, TE, *BALANCED[2:]]
    assert habits_of([draft(early), draft(early)]) == (
        "Takes a QB early: 2 of 2 past drafts",
        "Takes a TE early: 2 of 2 past drafts",
    )
    # Half the drafts is enough, and one draft says so.
    assert habits_of([draft(early), draft(BALANCED)])[0] == "Takes a QB early: 1 of 2 past drafts"
    assert habits_of([draft(early)])[0] == "Takes a QB early: 1 of 1 past draft"
    # Less than half is not a habit.
    assert habits_of([draft(early), draft(BALANCED), draft(BALANCED)]) == ()


def test_superflex_qbs_are_no_habit() -> None:
    early = [QB, QB, *BALANCED[2:]]
    assert habits_of([draft(early, superflex=True)]) == ()


def test_waiting_on_qb() -> None:
    late = [RB, WR, WR, RB, TE, WR, RB, WR, QB, RB, WR, RB, TE, QB, K, DEF]
    assert habits_of([draft(late)]) == ("Waits on QB: 1 of 1 past draft",)
    # A board too short to tell says nothing.
    assert habits_of([draft(late[:8])]) == ()


def test_opening_runs() -> None:
    rb = [RB, RB, RB, WR, QB, *BALANCED[5:]]
    wr = [WR, WR, WR, WR, QB, *BALANCED[5:]]
    assert habits_of([draft(rb)]) == ("Starts RB-heavy: 1 of 1 past draft",)
    assert habits_of([draft(wr)]) == ("Starts WR-heavy: 1 of 1 past draft",)


def test_an_early_kicker() -> None:
    kicker = [*BALANCED[:9], K, *BALANCED[10:14], WR, DEF]
    assert habits_of([draft(kicker)]) == ("Takes a K or D/ST early: 1 of 1 past draft",)


def test_reaches_against_adp() -> None:
    picks = draft(BALANCED)
    # Every one of rounds 1-8 taken 20 picks (two rounds) before its ADP, or on time.
    reach = {p.player_id: p.pick_no + 20.0 for p in picks.picks}
    on_time = {p.player_id: float(p.pick_no) for p in picks.picks}
    assert habits_of([draft(BALANCED, adp=reach)]) == ("Reaches for players: 1 of 1 past draft",)
    assert habits_of([draft(BALANCED, adp=on_time)]) == ()


# --------------------------------------------------------- each rule's edges


def _with(position: Position, round_no: int, rounds: int = 16) -> list[Position]:
    """A balanced draft whose only ``position`` comes in ``round_no``."""
    filler = [p for p in BALANCED if p is not position] + [WR] * rounds
    picks = filler[: rounds - 1]
    picks.insert(round_no - 1, position)
    return picks


def test_an_early_qb_or_te_is_one_in_rounds_one_to_three() -> None:
    for position, name in ((QB, "Takes a QB early"), (TE, "Takes a TE early")):
        assert name in "".join(habits_of([draft(_with(position, 3))]))
        assert name not in "".join(habits_of([draft(_with(position, 4))]))


def test_waiting_on_qb_means_none_before_round_nine() -> None:
    assert "Waits on QB" in "".join(habits_of([draft(_with(QB, 9))]))
    assert "Waits on QB" not in "".join(habits_of([draft(_with(QB, 8))]))
    # A draft of eight rounds can't say whether its manager waits until round nine.
    short = draft([RB, WR, WR, RB, TE, WR, RB, WR])
    assert "Waits on QB" not in "".join(habits_of([short]))


def test_an_rb_heavy_start_needs_three_in_the_first_five_rounds() -> None:
    assert habits_of([draft([RB, RB, RB, WR, QB, *BALANCED[5:]])])[0].startswith("Starts RB")
    assert habits_of([draft([RB, RB, WR, WR, QB, *BALANCED[5:]])]) == ()
    assert "Starts RB" in "".join(habits_of([draft([RB, WR, RB, WR, RB, *BALANCED[5:]])]))
    # Fewer than five opening picks (a team that traded picks away) can't say.
    assert habits_of([draft([RB, RB, RB, WR])]) == ()


def test_an_early_kicker_is_one_with_more_than_three_rounds_to_go() -> None:
    assert "K or D/ST early" in "".join(habits_of([draft(_with(K, 12))]))  # 4 rounds left
    assert "K or D/ST early" not in "".join(habits_of([draft(_with(K, 13))]))  # 3 left
    assert "K or D/ST early" in "".join(habits_of([draft(_with(DEF, 12))]))


def _adp_with_reaches(count: int, by: float = 15.0) -> dict[str, float]:
    """ADP for a 10-team draft where ``count`` of rounds 1-8 are taken ``by`` picks
    early and the rest on time (1.5 rounds of 10 teams is 15 picks: a reach)."""
    picks = draft(BALANCED).picks
    return {p.player_id: p.pick_no + (by if p.round <= count else 0.0) for p in picks}


def test_reaching_takes_three_picks_a_round_and_a_half_early() -> None:
    assert habits_of([draft(BALANCED, adp=_adp_with_reaches(3))]) == (
        "Reaches for players: 1 of 1 past draft",
    )
    assert habits_of([draft(BALANCED, adp=_adp_with_reaches(2))]) == ()
    assert habits_of([draft(BALANCED, adp=_adp_with_reaches(3, by=14.0))]) == ()


def test_picks_without_adp_are_skipped_and_too_few_with_it_cant_say() -> None:
    """Rookies and players the ADP table doesn't know are left out of the count;
    fewer than four of rounds 1-8 with ADP say nothing either way."""
    known = _adp_with_reaches(3)
    for missing in ("p5", "p6", "p7", "p8"):
        known.pop(missing)
    assert habits_of([draft(BALANCED, adp=known)]) == ("Reaches for players: 1 of 1 past draft",)
    known.pop("p4")  # three left with ADP: too few to judge
    assert habits_of([draft(BALANCED, adp=known)]) == ()


def test_at_most_three_habits_most_consistent_first() -> None:
    lots = [QB, TE, K, *BALANCED[3:]]
    one = draft(lots)
    two = draft([QB, *BALANCED[1:]])
    out = habits_of([one, two])
    assert out[0] == "Takes a QB early: 2 of 2 past drafts"
    assert len(out) <= 3


def test_past_three_habits_the_most_consistent_are_shown_ties_in_list_order() -> None:
    lots = draft([QB, TE, K, *BALANCED[3:]])
    reach = {p.player_id: p.pick_no + 20.0 for p in lots.picks}
    first = draft([QB, TE, K, *BALANCED[3:]], adp=reach)  # QB, TE, K early; reaches
    second = draft([K, *BALANCED[1:]])  # K early only; no ADP: can't say about reaches
    assert habits_of([first, second]) == (
        "Reaches for players: 1 of 1 past draft",
        "Takes a K or D/ST early: 2 of 2 past drafts",
        "Takes a QB early: 1 of 2 past drafts",  # ties with the TE, which comes later
    )
    # One draft: all four hold in 1 of 1, so the first three in the list's order.
    assert habits_of([first]) == (
        "Takes a QB early: 1 of 1 past draft",
        "Takes a TE early: 1 of 1 past draft",
        "Reaches for players: 1 of 1 past draft",
    )


def test_a_kept_player_makes_no_habit() -> None:
    season = espn_past_season("2026")
    index = SleeperIndex.from_payload(sleeper_index_payload())
    (past,), _ = past_drafts(
        [EspnPastSeason.model_validate(season)], index, league_id="1", current_season="2027"
    )
    first = past.picks[0]
    account = past.team_managers[first.team]
    assert account is not None

    def habits(*, keeper: bool) -> tuple[str, ...]:
        changed = first.model_copy(update={"position": QB, "is_keeper": keeper})
        drafted = past.model_copy(update={"picks": (changed, *past.picks[1:])})
        return habits_of(_drafts_of([drafted], {account}, None)[account])

    assert "Takes a QB early: 1 of 1 past draft" in habits(keeper=False)
    assert not any("QB early" in text for text in habits(keeper=True))


def test_only_whole_snake_drafts_of_known_managers_are_read() -> None:
    season = espn_past_season("2026")
    index = SleeperIndex.from_payload(sleeper_index_payload())
    (past,), _ = past_drafts(
        [EspnPastSeason.model_validate(season)], index, league_id="1", current_season="2027"
    )
    accounts = {a for a in past.team_managers.values() if a}
    assert set(_drafts_of([past], accounts, None)) == accounts
    # A board with picks missing says nothing about anyone.
    cut = past.model_copy(update={"picks": past.picks[:-1]})
    assert _drafts_of([cut], accounts, None) == {}
    # A team with no manager key (an empty team, an older extension) is nobody's.
    first = next(iter(past.team_managers))
    keyless = past.model_copy(update={"team_managers": {**past.team_managers, first: None}})
    assert len(_drafts_of([keyless], accounts | {""}, None)) == len(accounts) - 1


# ------------------------------------------------------------------ in the report


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    folder = write_sleeper_models(tmp_path / "models")
    add_adp_season(folder, "2026/ppr")
    add_adp_season(folder, "2027/ppr")
    return folder


def test_matched_managers_get_their_habits_and_excluded_ones_do_not(
    models_dir: Path, tmp_path: Path
) -> None:
    season = espn_past_season("2026")
    # Every past player is a QB: everyone took a QB in round 1.
    for player in season["players"]:
        player["defaultPositionId"] = 1
    index = SleeperIndex.from_payload(
        {pid: {**info, "position": "QB"} for pid, info in sleeper_index_payload().items()}
    )
    drafts, _ = past_drafts(
        [EspnPastSeason.model_validate(season)], index, league_id="1", current_season="2027"
    )
    league = EspnLeague.model_validate(espn_league(owner_keys=True))
    context, _ = build_context(league, draft_id="espn-feed", league_id="1", season="2027")
    report = HistoryReport(
        managers_total=10,
        managers_matched=10,
        drafts_used=1,
        managers=tuple(ManagerStart(manager_id=str(t), matched=True) for t in PICK_ORDER),
    )
    shown = with_habits(report, context, drafts, None, exclude={owner_key(5)})
    by_team = {m.manager_id: m.habits for m in shown.managers}
    assert by_team["2"] == ("Takes a QB early: 1 of 1 past draft",)
    assert by_team["5"] == ()  # asked to be left out


def test_the_espn_reader_adds_habits(models_dir: Path, tmp_path: Path) -> None:
    index = SleeperIndex.from_payload(sleeper_index_payload())
    drafts, _ = past_drafts(
        [EspnPastSeason.model_validate(espn_past_season("2026"))],
        index,
        league_id="1",
        current_season="2027",
    )
    league = EspnLeague.model_validate(espn_league(owner_keys=True))
    context, _ = build_context(league, draft_id="espn-feed", league_id="1", season="2027")
    settings = HistorySettings(exclusions_file=tmp_path / "ex", salt_file=tmp_path / "salt")
    source = EspnHistory(Feeds(drafts), ModelStore(models_dir, runs=200).loaded, settings)
    _, report = asyncio.run(source(context))
    # The test players are all wide receivers in the Sleeper list, so nobody took a QB.
    for manager in report.managers:
        assert manager.habits == (
            "Waits on QB: 1 of 1 past draft",
            "Starts WR-heavy: 1 of 1 past draft",
        )


def test_a_nine_round_draft_can_say_a_manager_waited_on_qb() -> None:
    """Round nine is the first a draft can show a late QB in, so a draft of exactly nine
    rounds with no QB counts."""
    nine = [RB, WR, WR, RB, TE, WR, RB, WR, RB]
    assert habits_of([draft(nine)]) == ("Waits on QB: 1 of 1 past draft",)


def test_five_opening_picks_are_enough_to_say_and_round_eight_is_the_last_reach() -> None:
    assert habits_of([draft([RB, RB, RB, WR, WR])]) == ("Starts RB-heavy: 1 of 1 past draft",)
    picks = draft(BALANCED).picks
    late = {p.player_id: p.pick_no + (15.0 if 6 <= p.round <= 8 else 0.0) for p in picks}
    assert habits_of([draft(BALANCED, adp=late)]) == ("Reaches for players: 1 of 1 past draft",)
    ninth = {p.player_id: p.pick_no + (15.0 if p.round in (1, 2, 9) else 0.0) for p in picks}
    assert habits_of([draft(BALANCED, adp=ninth)]) == ()  # round 9 is past the window
