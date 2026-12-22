"""The draft sanity checker: leagues, the made-up board, the simulated drafts, the
roster checks and the command."""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from ontheclock.cli import main
from ontheclock.domain.enums import LeagueKind, Platform, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftPick, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.features import Weights, group_feature_index
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.models import LogitMixture, autopick_init, save_model
from ontheclock.recommend.live import LIVE_ADVICE
from ontheclock.sanity import cli as sanity_cli
from ontheclock.sanity.checks import Limits, Verdict, judge
from ontheclock.sanity.leagues import League, full_grid, quick_grid
from ontheclock.sanity.run import SanityConfig, _grid_odd, _league_report, render, run_sanity
from ontheclock.sanity.simulate import (
    Board,
    DraftResult,
    ModelDrafter,
    SeatResult,
    World,
    _free_round,
    autopick_model,
    keepers_for,
    run_draft,
)
from ontheclock.sanity.synthetic import synthetic_payload, synthetic_rows

SMALL = League(teams=4, lineup="1qb", scoring="ppr", bench=2)
LIGHT = replace(LIVE_ADVICE, consider=6, look_at=10)
"""The live advice with a narrow look ahead: these tests are about the checker's own
workings (the CI sanity job drafts with the live settings), and the live look ahead
makes a simulated draft several times the work."""


@pytest.fixture(scope="module")
def board() -> Board:
    return Board.from_rows(synthetic_rows())


def world(board: Board, league: League = SMALL, **kwargs: object) -> World:
    kwargs.setdefault("settings", LIGHT)
    return World(
        league=league,
        baselines=board.baselines(league),
        players=board.players,
        adp=board.adp_table(league),
        model=autopick_model(),
        runs=40,
        **kwargs,  # type: ignore[arg-type]
    )


def player(position: Position, n: int = 1) -> PlayerRef:
    pid = f"{position.value.lower()}{n}"
    return PlayerRef(
        platform_id=pid, player_key=f"sleeper:{pid}", name=pid, position=position, nfl_team=None
    )


def seat(*picks: tuple[int, Position]) -> SeatResult:
    result = SeatResult(seat=1)
    for n, (round_no, position) in enumerate(picks):
        result.picks.append((round_no, player(position, n)))
    return result


# Twelve-team usual lineup (16 rounds): a sensible team, in rounds.
GOOD = (
    (1, Position.RB), (2, Position.WR), (3, Position.RB), (4, Position.WR),
    (5, Position.QB), (6, Position.TE), (7, Position.RB), (8, Position.WR),
    (9, Position.RB), (10, Position.WR), (11, Position.QB), (12, Position.RB),
    (13, Position.WR), (14, Position.TE), (15, Position.DEF), (16, Position.K),
)  # fmt: skip
TWELVE = League(12, "1qb", "ppr", bench=7)


# ----------------------------------------------------------------------- leagues


def test_a_league_builds_its_lineup_rounds_and_scoring() -> None:
    league = League(12, "sf", "half", bench=6, te_premium=0.5, kicker=False)
    slots = league.roster.slots
    assert slots[RosterSlot.SUPER_FLEX] == 1
    assert RosterSlot.K not in slots
    assert league.rounds == 1 + 2 + 2 + 1 + 1 + 1 + 1 + 6
    assert league.scoring_settings.points_per_reception == 0.5
    assert league.scoring_settings.te_reception_bonus == 0.5
    assert league.adp_key == "adp_2qb"
    assert League(10, "1qb", "std").adp_key == "adp_std"
    assert League(10, "2qb").roster.slots[RosterSlot.QB] == 2
    assert league.name == "12t-sf-half-bn6-tep0.5-noK"


@pytest.mark.parametrize(
    "bad",
    [
        {"teams": 1},
        {"teams": 21},
        {"bench": -1},
        {"keepers": 5},
        {"flex": 4},
        {"te_premium": 3.0},
        {"lineup": "3qb"},
        {"as_mock": True, "keepers": 1},
        {"as_mock": True, "te_premium": 0.5},
        {"as_espn": True, "as_mock": True},
    ],
)
def test_a_league_refuses_settings_out_of_range(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"must be|unknown|a mock draft|an ESPN league"):
        League(**bad)  # type: ignore[arg-type]


def test_the_grids_have_distinct_leagues_and_cover_every_setting() -> None:
    for grid in (quick_grid(), full_grid()):
        names = [league.name for league in grid.leagues]
        assert len(names) == len(set(names))
    quick = quick_grid("2026").leagues
    assert {league.teams for league in quick} == {10, 12, 14}
    assert {league.lineup for league in quick} == {"1qb", "sf", "2qb"}
    assert {league.scoring for league in quick} == {"ppr", "half", "std"}
    assert any(league.keepers for league in quick)
    assert any(league.te_premium for league in quick)
    assert any(not league.kicker for league in quick)
    assert all(league.season == "2026" for league in quick)
    assert any(league.as_mock for league in quick)
    assert any(league.as_espn for league in quick)
    assert len(full_grid().leagues) > 80


def test_a_mock_league_reaches_the_advice_as_sleeper_serves_a_mock() -> None:
    """The settings of a real mock: starting slots, no bench count, no league. The
    lineup the advice gets is read from them by the Sleeper adapter."""
    league = League(10, "1qb", "std", bench=5, flex=2, as_mock=True)
    assert league.name.endswith("-mock")
    settings = league.mock_draft("d").settings.model_dump(exclude_none=True)
    assert settings == {
        "teams": 10, "rounds": 15, "slots_qb": 1, "slots_rb": 2, "slots_wr": 2,
        "slots_te": 1, "slots_flex": 2, "slots_def": 1, "slots_k": 1,
    }  # fmt: skip
    context = league.context("d")
    assert context.league_id is None
    assert context.roster == league.roster  # the five bench spots are the rounds left over
    assert context.scoring.points_per_reception == 0.0
    assert League(12, "sf", as_mock=True).context("d").roster.is_superflex
    assert League(12, "sf", as_mock=True).context("d").scoring.platform_label == "2qb"


def test_an_espn_league_reaches_the_advice_as_the_extension_sends_one() -> None:
    """ESPN's default lineup and standard scoring, read by the ESPN adapter: the
    lineup comes back as it went in, and the scoring is ESPN's whole table in Sleeper's
    stat keys (a D/ST's points from its own column)."""
    league = League(12, "1qb", "ppr", bench=7, as_espn=True)
    assert league.name.endswith("-espn")
    assert league.rounds == 16
    sent = league.espn_league().settings.roster_settings.lineup_slot_counts
    assert sent == {0: 1, 2: 2, 4: 2, 6: 1, 23: 1, 16: 1, 17: 1, 20: 7}
    context = league.context("d")
    assert context.platform is Platform.ESPN
    assert context.roster == league.roster
    raw = context.scoring.raw
    assert (raw["rec"], raw["pass_td"]) == (1.0, 4.0)
    assert (raw["sack"], raw["int"], raw["pts_allow_0"]) == (1.0, 2.0, 5.0)
    assert league.scoring_settings == context.scoring  # the board scores the same way
    superflex = League(10, "sf", "ppr", bench=6, kicker=False, as_espn=True).context("d")
    assert superflex.roster.is_superflex
    assert RosterSlot.K not in superflex.roster.slots


def test_an_espn_league_pays_receptions_and_a_te_premium_as_espn_files_them() -> None:
    """Half PPR is ESPN's reception item at 0.5; a TE premium is the same item's
    tight-end column (``pointsOverrides["6"]``), read back as Sleeper's TE bonus."""
    league = League(10, "sf", "half", bench=6, te_premium=1.0, keepers=1, as_espn=True)
    assert league.name == "10t-sf-half-bn6-tep1-keep1-espn"
    sent = league.espn_league()
    reception = next(i for i in sent.settings.scoring_settings.scoring_items if i.stat_id == 53)
    assert (reception.points, reception.points_overrides) == (0.5, {"6": 1.5})
    assert sent.settings.draft_settings.keeper_count == 1
    assert sent.settings.roster_settings.lineup_slot_counts[7] == 1  # OP
    context = league.context("d")
    assert context.league_kind is LeagueKind.KEEPER
    assert context.roster.is_superflex
    raw = context.scoring.raw
    assert (raw["rec"], raw["bonus_rec_te"]) == (0.5, 1.0)
    assert (context.scoring.points_per_reception, context.scoring.te_reception_bonus) == (0.5, 1.0)
    standard = League(12, "1qb", "std", bench=7, as_espn=True).context("d").scoring
    assert "bonus_rec_te" not in standard.raw
    assert standard.raw.get("rec", 0.0) == 0.0
    assert standard.raw["pass_td"] == 4.0  # the rest of the table is as before


@pytest.mark.timeout(60)
@pytest.mark.parametrize(
    "league",
    [
        League(4, "1qb", "ppr", bench=7, as_espn=True),
        League(4, "sf", "half", bench=6, te_premium=1.0, keepers=1, as_espn=True),
    ],
    ids=lambda league: league.name,
)
def test_an_espn_draft_ends_with_a_sane_team_the_one_its_sleeper_twin_drafts(
    board: Board, league: League
) -> None:
    """Read through the ESPN adapter, the league scores this board as the same league
    on Sleeper does, so the same seed drafts the same team (a 14-team ESPN league once
    looked twice as quick to a kicker: its seeds differ, the teams did not)."""
    mine = run_draft(world(board, league), seed=3, advice_seats=[2]).seats[2]
    assert mine.error is None
    assert mine.keepers == league.keepers
    assert len(mine.picks) == 16
    assert judge(league, mine).absurd == []
    twin = run_draft(world(board, replace(league, as_espn=False)), seed=3, advice_seats=[2])
    assert [p.player_key for _, p in twin.seats[2].picks] == [p.player_key for _, p in mine.picks]


@pytest.mark.timeout(60)
def test_a_mock_draft_ends_with_a_bench_not_a_pile_of_quarterbacks(board: Board) -> None:
    """A live mock once ended with six quarterbacks: no bench was listed, so every pick
    past the starters was worth nothing and the list fell back to raw points."""
    league = League(4, "1qb", "std", bench=5, flex=2, as_mock=True)
    result = run_draft(world(board, league), seed=3, advice_seats=[2])
    mine = result.seats[2]
    assert mine.error is None
    positions = [player.position for _, player in mine.picks]
    assert len(positions) == 15
    assert positions.count(Position.QB) <= 2
    assert positions.count(Position.K) == 1
    assert positions.count(Position.DEF) == 1


# ------------------------------------------------------------------ the board


def test_the_made_up_board_looks_like_sleepers() -> None:
    rows = synthetic_payload()
    assert synthetic_payload() == rows  # deterministic
    positions = Counter(row["player"]["position"] for row in rows)
    assert positions["QB"] >= 40
    assert positions["K"] >= 32
    assert positions["DEF"] == 32
    first_spare = min(
        row["stats"]["adp_ppr"] for row in rows if row["player"]["position"] in ("K", "DEF")
    )
    assert 75 <= first_spare <= 125
    by_adp = sorted(rows, key=lambda row: row["stats"]["adp_ppr"])
    assert all(row["player"]["position"] not in ("K", "DEF") for row in by_adp[:70])
    # The 2QB list takes quarterbacks earlier.
    qb_ppr = sorted(r["stats"]["adp_ppr"] for r in rows if r["player"]["position"] == "QB")
    qb_2qb = sorted(r["stats"]["adp_2qb"] for r in rows if r["player"]["position"] == "QB")
    assert qb_2qb[11] < qb_ppr[11]


def test_the_board_gives_baselines_and_an_adp_list_per_league(board: Board) -> None:
    ppr = board.baselines(League(12, "1qb", "ppr"))
    std = board.baselines(League(12, "1qb", "std"))
    best_wr = {b.player_id: b.points for b in ppr if b.position is Position.WR}
    best_wr_std = {b.player_id: b.points for b in std if b.position is Position.WR}
    assert all(best_wr[k] > best_wr_std[k] for k in best_wr)
    kickers = [b for b in ppr if b.position is Position.K]
    assert kickers
    assert kickers[0].points > 100
    table = board.adp_table(League(12, "sf", "ppr"))
    adp = [entry.adp for entry in table.entries]
    assert adp == sorted(adp)
    assert all(entry.sd >= 1.0 for entry in table.entries)
    assert table.key.endswith("adp_2qb")


def test_a_board_needs_players() -> None:
    with pytest.raises(ValueError, match="no players"):
        Board.from_rows([])


# ------------------------------------------------------------------- drafting


@pytest.mark.timeout(60)
def test_advancing_the_prediction_state_matches_rebuilding_it(board: Board) -> None:
    one = world(board)
    predictor = one.predictor()
    engine = DraftEngine(SMALL.context("advance"), player_pool=board.players.values())
    drafter = ModelDrafter(
        LivePredictor(one.model, one.adp, runs=1, max_rounds=None, team_range=None),
        board.players,
        np.random.default_rng(3),
    )
    from datetime import UTC, datetime

    from ontheclock.domain.enums import Platform
    from ontheclock.domain.events import PickMade
    from ontheclock.domain.models import DraftPick

    live = predictor.rebuild(engine)
    for _ in range(10):
        clock = engine.on_the_clock()
        assert clock is not None
        chosen = drafter.choose(engine, clock.manager_id)
        engine.apply(
            PickMade(
                pick=DraftPick(
                    platform=Platform.SLEEPER,
                    draft_id="advance",
                    pick_no=clock.pick_no,
                    round=clock.round,
                    round_pick=clock.round_pick,
                    draft_slot=clock.slot,
                    manager=engine.context.manager(clock.manager_id),
                    player=chosen,
                    observed_at=datetime(2000, 1, 1, tzinfo=UTC),
                )
            )
        )
    advanced = predictor.advance(live, engine.picks)
    rebuilt = predictor.rebuild(engine)
    assert np.array_equal(advanced.state.available, rebuilt.state.available)
    assert np.array_equal(advanced.state.counts, rebuilt.state.counts)
    for team, posterior in rebuilt.log_posteriors.items():
        assert np.allclose(advanced.log_posteriors[team], posterior)
    assert not np.array_equal(live.state.available, advanced.state.available)  # not changed


@pytest.mark.timeout(60)
@pytest.mark.parametrize("opponents", ["model", "adp"])
def test_a_simulated_draft_fills_every_advised_roster(board: Board, opponents: str) -> None:
    result = run_draft(world(board), seed=5, advice_seats=[1, 3], opponents=opponents)  # type: ignore[arg-type]
    assert set(result.seats) == {1, 3}
    assert result.odds_used
    for one in result.seats.values():
        assert one.error is None
        assert one.fell_back == 0
        assert len(one.picks) == SMALL.rounds
        assert [r for r, _ in one.picks] == list(range(1, SMALL.rounds + 1))
        # How far ahead of his ADP each was taken: the first pick of seat 1 is pick 1.
        assert set(one.ahead_of_market) == {p.platform_id for _, p in one.picks}
        # ... and the chance each had of lasting a turn more, where the advice had
        # one (never at the last pick: nothing comes after it).
        last = one.picks[-1][1].platform_id
        assert set(one.would_last) <= set(one.ahead_of_market) - {last}
        assert len(one.would_last) >= SMALL.rounds // 2
        assert all(0.0 <= chance <= 1.0 for chance in one.would_last.values())
    table = {e.player_id: e.adp for e in world(board).adp.entries}
    first = result.seats[1].picks[0][1].platform_id
    assert result.seats[1].ahead_of_market[first] == pytest.approx(
        table[first] * SMALL.teams / 12 - 1
    )
    again = run_draft(world(board), seed=5, advice_seats=[1, 3], opponents=opponents)  # type: ignore[arg-type]
    assert [p.platform_id for _, p in again.seats[1].picks] == [
        p.platform_id for _, p in result.seats[1].picks
    ]


@pytest.mark.timeout(60)
def test_kept_players_sit_on_the_roster_and_take_their_round(board: Board) -> None:
    league = League(teams=4, bench=3, keepers=2)
    result = run_draft(world(board, league), seed=9, advice_seats=[2])
    mine = result.seats[2]
    assert mine.keepers == 2
    assert mine.error is None
    assert len(mine.picks) == league.rounds
    rounds = sorted(r for r, _ in mine.picks)
    assert rounds == list(range(1, league.rounds + 1))


@pytest.mark.timeout(60)
def test_without_odds_the_advice_still_drafts(board: Board) -> None:
    result = run_draft(world(board, odds=False), seed=1, advice_seats=[4])
    assert not result.odds_used
    assert len(result.seats[4].picks) == SMALL.rounds


@pytest.mark.timeout(60)
def test_a_board_the_model_was_not_trained_for_gets_no_odds_as_live(board: Board) -> None:
    result = run_draft(world(board, max_rounds=5), seed=1, advice_seats=[4])
    assert not result.odds_used


@pytest.mark.timeout(60)
def test_a_draft_past_its_deadline_stops_and_says_so(board: Board) -> None:
    result = run_draft(world(board), seed=1, advice_seats=[2], deadline=0.0)
    assert result.seats[2].error == "timed out"


@pytest.mark.timeout(60)
def test_an_advice_failure_is_reported_and_the_draft_goes_on(
    board: Board, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("ontheclock.backtest.strategies.advise_draft", broken)
    result = run_draft(world(board), seed=1, advice_seats=[2])
    mine = result.seats[2]
    assert mine.error is not None
    assert "boom" in mine.error
    assert len(mine.picks) == SMALL.rounds
    assert any("failed" in text for text in judge(SMALL, mine).absurd)


@pytest.mark.timeout(60)
def test_advice_naming_a_player_already_taken_is_reported_and_replaced(
    board: Board, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.backtest.strategies import AdviceDrafter

    honest = AdviceDrafter.choose

    def first_drafted(
        self: AdviceDrafter, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        if engine.picks:
            return engine.picks[0].player
        return honest(self, engine, manager, gone)

    monkeypatch.setattr(AdviceDrafter, "choose", first_drafted)
    result = run_draft(world(board), seed=1, advice_seats=[2])
    mine = result.seats[2]
    assert mine.error is not None
    assert mine.error.endswith("was already taken")
    assert len(mine.picks) == SMALL.rounds
    every = [p.platform_id for seat in result.seats.values() for _, p in seat.picks]
    assert len(every) == len(set(every))


def test_run_draft_refuses_seats_off_the_board(board: Board) -> None:
    with pytest.raises(ValueError, match="board columns"):
        run_draft(world(board), seed=1, advice_seats=[5])
    with pytest.raises(ValueError, match="board columns"):
        run_draft(world(board), seed=1, advice_seats=[])


# --------------------------------------------------------------------- checks


def test_a_sensible_team_has_no_findings() -> None:
    verdict = judge(TWELVE, seat(*GOOD))
    assert verdict.absurd == []
    assert verdict.odd == []
    assert verdict.first_spare_round == {Position.K: 16, Position.DEF: 15}


def test_a_league_without_kickers_has_no_first_kicker_round() -> None:
    no_kicker = replace(TWELVE, kicker=False)
    verdict = judge(no_kicker, seat(*GOOD[:-1], (16, Position.WR)))
    assert (verdict.absurd, verdict.odd) == ([], [])
    assert verdict.first_spare_round == {Position.DEF: 15}


def replace_round(
    team: tuple[tuple[int, Position], ...], round_no: int, position: Position
) -> tuple[tuple[int, Position], ...]:
    return tuple((r, position if r == round_no else p) for r, p in team)


def test_a_second_kicker_is_odd_and_a_third_is_absurd() -> None:
    two = replace_round(GOOD, 14, Position.K)
    assert judge(TWELVE, seat(*two)).odd == ["second K"]
    three = replace_round(two, 13, Position.K)
    verdict = judge(TWELVE, seat(*three))
    assert verdict.absurd == ["3 K (1 starts)"]
    defenses = replace_round(replace_round(GOOD, 14, Position.DEF), 13, Position.DEF)
    assert judge(TWELVE, seat(*defenses)).absurd == ["3 DEF (1 starts)"]


def test_a_deep_bench_makes_a_pile_up_odd_not_absurd() -> None:
    deep = League(12, "1qb", "ppr", bench=14)
    team = (*GOOD, *((16 + n, Position.K) for n in range(1, 3)))
    verdict = judge(deep, seat(*team))
    assert verdict.absurd == []
    assert verdict.odd == ["deep-bench pile-up"]


def test_quarterbacks_count_the_superflex_as_a_starter() -> None:
    three = replace_round(GOOD, 12, Position.QB)
    assert judge(TWELVE, seat(*three)).odd == ["QB +2"]
    four = replace_round(three, 13, Position.QB)
    assert judge(TWELVE, seat(*four)).absurd == ["4 QB (1 can start)"]
    superflex = League(12, "sf", "ppr", bench=6)
    # Two starting: a third and fourth are cover, a fifth is odd, a sixth absurd.
    assert judge(superflex, seat(*four)).odd == []
    five = replace_round(four, 9, Position.QB)
    assert judge(superflex, seat(*five)).odd == ["QB +2"]
    six = replace_round(five, 10, Position.QB)
    assert judge(League(12, "2qb", "ppr", bench=7), seat(*six)).absurd == ["6 QB (2 can start)"]


def test_tight_ends_and_a_bench_without_backs_or_receivers() -> None:
    team = replace_round(replace_round(GOOD, 12, Position.TE), 13, Position.TE)
    verdict = judge(TWELVE, seat(*team))
    assert verdict.absurd == ["4 TE (1 start)"]
    bench_qbs = League(12, "1qb", "ppr", bench=3)
    team = (
        (1, Position.RB), (2, Position.WR), (3, Position.RB), (4, Position.WR),
        (5, Position.QB), (6, Position.TE), (7, Position.RB), (8, Position.QB),
        (9, Position.TE), (10, Position.QB), (11, Position.K), (12, Position.DEF),
    )  # fmt: skip
    verdict = judge(bench_qbs, seat(*team))
    assert "bench without RB/WR" in verdict.odd
    assert "QB +2" in verdict.odd


def test_a_tight_end_premium_counts_the_flex_as_a_tight_end_start() -> None:
    three = replace_round(GOOD, 12, Position.TE)
    assert judge(TWELVE, seat(*three)).odd == ["TE +2"]
    premium = League(12, "1qb", "ppr", bench=7, te_premium=0.5)
    assert judge(premium, seat(*three)).odd == []
    four = replace_round(three, 13, Position.TE)
    assert judge(premium, seat(*four)).odd == ["TE +2"]
    no_flex = League(12, "1qb", "ppr", bench=8, te_premium=0.5, flex=0)
    assert judge(no_flex, seat(*three)).odd == ["TE +2"]
    # A superflex goes to a second quarterback, not a tight end.
    superflex_only = League(12, "sf", "ppr", bench=8, te_premium=0.5, flex=0)
    assert "TE +2" in judge(superflex_only, seat(*three)).odd


def test_kickers_and_defenses_early_are_odd_then_absurd() -> None:
    early = replace_round(replace_round(GOOD, 16, Position.RB), 8, Position.K)
    assert judge(TWELVE, seat(*early)).odd == ["early K"]
    absurd = replace_round(replace_round(GOOD, 15, Position.RB), 4, Position.DEF)
    assert judge(TWELVE, seat(*absurd)).absurd[0] == "a DEF in round 4 of 16"


def test_a_kicker_the_room_was_about_to_take_is_not_early() -> None:
    """Well ahead of his ADP, but by the odds the advice had he would probably not
    have been there a turn later: a room of autopicking seats takes the top kicker a
    round sooner in a fourteen-team league than rooms of people do."""
    early = replace_round(replace_round(GOOD, 16, Position.RB), 8, Position.K)
    absurd = replace_round(replace_round(GOOD, 16, Position.RB), 5, Position.K)

    def judged(
        lasting: float | None, team: tuple[tuple[int, Position], ...], ahead: float = 20.0
    ) -> Verdict:
        result = seat(*team)
        (kicker,) = [p for _, p in result.picks if p.position is Position.K]
        result.ahead_of_market[kicker.platform_id] = ahead
        if lasting is not None:
            result.would_last[kicker.platform_id] = lasting
        return judge(TWELVE, result)

    assert judged(None, early).odd == ["early K"]  # an advice without odds
    assert judged(1.0, early).odd == ["early K"]
    assert judged(0.5, early).odd == ["early K"]
    assert judged(0.49, early).odd == []
    assert judged(0.9, absurd).absurd == ["a K in round 5 of 16"]
    assert judged(0.2, absurd).absurd == []
    assert judged(0.2, absurd).odd == []
    # The odds are the advice's own: they excuse two rounds of picks, no more.
    assert judged(0.2, early, ahead=24.0).odd == []
    assert judged(0.2, early, ahead=24.5).odd == ["early K"]
    assert judged(0.0, absurd, ahead=40.0).absurd == ["a K in round 5 of 16"]


def test_a_kicker_taken_where_the_market_takes_him_is_not_early() -> None:
    early = replace_round(replace_round(GOOD, 16, Position.RB), 8, Position.K)

    def judged(ahead: float | None, team: tuple[tuple[int, Position], ...] = early) -> Verdict:
        result = seat(*team)
        (kicker,) = [p for _, p in result.picks if p.position is Position.K]
        if ahead is not None:
            result.ahead_of_market[kicker.platform_id] = ahead
        return judge(TWELVE, result)

    assert judged(None).odd == ["early K"]  # the market does not list him
    assert judged(-4.0).odd == []  # four picks past his ADP
    assert judged(12.0).odd == []  # a round before it at most
    assert judged(12.5).odd == ["early K"]
    assert judged(40.0).odd == ["early K"]
    # The first third of the draft is absurd, unless the market takes him there too.
    absurd = replace_round(replace_round(GOOD, 16, Position.RB), 5, Position.K)
    assert judged(40.0, absurd).absurd == ["a K in round 5 of 16"]
    assert judged(None, absurd).absurd == ["a K in round 5 of 16"]
    assert judged(-4.0, absurd).absurd == []
    # Only the first one taken is asked about.
    both = replace_round(early, 14, Position.K)
    result = seat(*both)
    first, second = [p for _, p in result.picks if p.position is Position.K]
    result.ahead_of_market.update({first.platform_id: 0.0, second.platform_id: 90.0})
    assert "early K" not in judge(TWELVE, result).odd


def test_a_deep_draft_calls_a_kicker_early_only_up_to_round_eight() -> None:
    deep = League(12, "1qb", "half", bench=10, flex=2)  # 20 rounds
    team = (*GOOD, (17, Position.RB), (18, Position.WR), (19, Position.RB), (20, Position.WR))
    tenth = replace_round(replace_round(team, 16, Position.RB), 10, Position.K)
    assert judge(deep, seat(*tenth)).odd == []
    eighth = replace_round(replace_round(team, 16, Position.RB), 8, Position.K)
    assert judge(deep, seat(*eighth)).odd == ["early K"]


def test_a_roomy_bench_takes_one_more_quarterback_or_tight_end() -> None:
    roomy = League(12, "1qb", "half", bench=10, flex=2)
    team = (*GOOD, (17, Position.RB), (18, Position.WR), (19, Position.RB), (20, Position.WR))
    three_qb = replace_round(team, 19, Position.QB)
    assert judge(roomy, seat(*three_qb)).odd == []
    four_qb = replace_round(three_qb, 20, Position.QB)
    assert judge(roomy, seat(*four_qb)).odd == ["QB +2"]
    five_qb = replace_round(four_qb, 18, Position.QB)
    assert judge(roomy, seat(*five_qb)).absurd == ["5 QB (1 can start)"]
    three_te = replace_round(team, 19, Position.TE)
    assert judge(roomy, seat(*three_te)).odd == []
    four_te = replace_round(three_te, 20, Position.TE)
    assert judge(roomy, seat(*four_te)).odd == ["TE +2"]
    # Eight bench spots: the usual line.
    eight = replace_round((*GOOD, (17, Position.RB)), 12, Position.QB)
    assert judge(League(12, "1qb", "ppr", bench=8), seat(*eight)).odd == ["QB +2"]


def test_an_empty_starting_slot_and_a_kicker_nobody_starts_are_absurd() -> None:
    no_te = replace_round(replace_round(GOOD, 6, Position.WR), 14, Position.WR)
    assert judge(TWELVE, seat(*no_te)).absurd == ["1 starting slot(s) left empty"]
    no_kicker = League(12, "1qb", "ppr", bench=7, kicker=False)
    verdict = judge(no_kicker, seat(*GOOD))
    assert "1 K in a league that starts none" in verdict.absurd


def test_advice_with_no_option_is_absurd() -> None:
    team = seat(*GOOD)
    team.fell_back = 2
    assert judge(TWELVE, team).absurd == ["the advice gave no option at 2 pick(s)"]


def test_the_limits_name_every_odd_kind() -> None:
    limits = Limits()
    from ontheclock.sanity.checks import ODD_KINDS

    assert all(0 < limits.limit(kind) < 1 for kind in ODD_KINDS)


# ------------------------------------------------------------------- the run


@pytest.mark.timeout(120)
def test_a_run_reports_every_league_and_fails_on_findings(board: Board) -> None:
    from ontheclock.sanity.leagues import Grid

    grid = Grid("tiny", (SMALL, League(teams=4, lineup="sf", bench=2)))
    config = SanityConfig(drafts=2, runs=30)
    report = run_sanity(
        board, grid, config, model=autopick_model(), projections="synthetic", settings=LIGHT
    )
    assert [one.league for one in report.leagues] == [SMALL.name, "4t-sf-ppr-bn2"]
    for one in report.leagues:
        assert one.drafts == 2
        assert one.teams_judged == 2
        assert sum(one.count_spread["K"].values()) == 2
        assert one.passed == (not one.absurd and not any(o.over for o in one.odd.values()))
    assert report.passed == (
        all(one.passed for one in report.leagues)
        and not any(one.over for one in report.grid_odd.values())
    )
    text = render(report)
    assert SMALL.name in text
    assert "PASSED" in text or "FAILED" in text
    assert report.model == "autopick"
    assert not report.stopped_early
    # Same seed, same drafts.
    again = run_sanity(
        board, grid, config, model=autopick_model(), projections="synthetic", settings=LIGHT
    )
    assert again.leagues[0].count_spread == report.leagues[0].count_spread


@pytest.mark.timeout(120)
def test_a_run_in_worker_processes_gives_the_same_report(board: Board) -> None:
    from ontheclock.sanity.leagues import Grid

    grid = Grid("tiny", (SMALL,))
    config = SanityConfig(drafts=2, runs=30)
    here = run_sanity(board, grid, config, model=autopick_model(), settings=LIGHT)
    there = run_sanity(board, grid, config, model=autopick_model(), settings=LIGHT, workers=2)
    assert there.leagues[0].count_spread == here.leagues[0].count_spread


def test_a_spent_time_budget_starts_nothing_and_says_so(board: Board) -> None:
    from ontheclock.sanity.leagues import Grid

    config = SanityConfig(drafts=1, time_budget_s=1e-9)
    report = run_sanity(board, Grid("tiny", (SMALL,)), config, model=autopick_model())
    assert report.stopped_early
    assert not report.passed
    assert report.leagues == ()


def test_an_odd_roster_fails_only_when_clearly_over_its_limit() -> None:
    from ontheclock.sanity.run import _league_report
    from ontheclock.sanity.simulate import DraftResult

    def draft(n: int, teams: list[SeatResult]) -> DraftResult:
        return DraftResult(
            league=TWELVE, seed=n, seats=dict(enumerate(teams, 1)), seconds=0.0, odds_used=True
        )

    second_k = replace_round(GOOD, 14, Position.K)
    one_in_four = [draft(0, [seat(*second_k), seat(*GOOD), seat(*GOOD), seat(*GOOD)])]
    report = _league_report(TWELVE, one_in_four, Limits())
    assert report.odd["second K"].teams == 1
    assert not report.odd["second K"].over
    assert report.passed
    three_in_four = [draft(0, [seat(*second_k), seat(*second_k), seat(*second_k), seat(*GOOD)])]
    report = _league_report(TWELVE, three_in_four, Limits())
    assert report.odd["second K"].over
    assert not report.passed
    # Each odd team is listed, so it can be drafted again.
    assert [t.finding for t in report.odd_teams] == ["second K"] * 3
    assert report.odd_teams[0].seed == 0
    from ontheclock.sanity.run import SanityReport

    text = render(
        SanityReport(
            grid="g", projections="p", opponents="model", model="m", seats="one",
            drafts_per_league=1, runs=1, seed=0, seconds=0.0, stopped_early=False,
            leagues=(report,), passed=False,
        )
    )  # fmt: skip
    assert "odd seed 0 seat 1: second K" in text


def test_the_config_refuses_bad_values() -> None:
    for bad in ({"drafts": 0}, {"runs": 0}, {"seats": "two"}, {"time_budget_s": 0.0}):
        with pytest.raises(ValueError, match=r"must be|unknown"):
            SanityConfig(**bad)


# ------------------------------------------------------------------- command


@pytest.mark.timeout(120)
def test_the_command_runs_a_league_and_writes_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"
    code = main(
        [
            "sanity", "run", "--synthetic", "--league", "10t-1qb-half", "--drafts", "1",
            "--runs", "30", "--out", str(out),
        ]
    )  # fmt: skip
    report = json.loads(out.read_text())
    assert code == (0 if report["passed"] else 1)
    assert [one["league"] for one in report["leagues"]] == ["10t-1qb-half-bn6"]
    assert "10t-1qb-half-bn6" in capsys.readouterr().out


@pytest.mark.timeout(120)
def test_the_command_reads_a_payload_and_trained_models(tmp_path: Path) -> None:
    from ontheclock.prediction.adp import AdpTable

    payload = tmp_path / "projections.json"
    payload.write_text(json.dumps(synthetic_payload(season="2026")))
    models = tmp_path / "models"
    models.mkdir()
    save_model(autopick_model(), models / "archetypes.json")
    board = Board.from_rows(synthetic_rows(season="2026"))
    table = board.adp_table(League(10, "1qb", "ppr"))
    book = AdpBook(tables={"2026/ppr": AdpTable(key="2026/ppr", drafts=1, entries=table.entries)})
    (models / "adp.json").write_text(json.dumps(book.to_dict()))
    code = main(
        [
            "sanity", "run", "--projections", str(payload), "--models", str(models),
            "--league", "10t-1qb-ppr", "--drafts", "1", "--runs", "30",
        ]
    )  # fmt: skip
    assert code in (0, 1)


def test_the_command_simulates_with_the_live_round_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder trained on up to 22 rounds is checked as the server would serve it."""
    save_model(autopick_model(), tmp_path / "archetypes.json")
    (tmp_path / "adp.json").write_text(json.dumps(AdpBook(tables={}).to_dict()))
    (tmp_path / "report.json").write_text(
        json.dumps({"info": {"max_rounds": 22, "min_teams": 8, "max_teams": 16}})
    )
    given: list[object] = []

    class StopHere(Exception):  # noqa: N818
        pass

    def stop(*_args: object, **kwargs: object) -> None:
        given.append(kwargs["prediction_limits"])
        raise StopHere

    monkeypatch.setattr(sanity_cli, "run_sanity", stop)
    with pytest.raises(StopHere):
        main(["sanity", "run", "--synthetic", "--models", str(tmp_path)])
    assert given == [(30, (8, 16))]


def test_the_command_says_when_no_league_matches(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no league"):
        main(["sanity", "run", "--synthetic", "--league", "nothing-like-this"])
    with pytest.raises(SystemExit, match="missing"):
        main(["sanity", "run", "--synthetic", "--models", str(tmp_path)])


def three_styles() -> LogitMixture:
    """Three draft styles that disagree about positions, so a team's picks move its
    style probabilities."""
    styles = []
    for favoured in (1, 2, 3):  # RB, WR, TE groups
        weights = autopick_init()
        group = weights.group.copy()
        group[group_feature_index("intercept", favoured)] += 1.5
        styles.append(Weights(alt=weights.alt.copy(), group=group, rank=weights.rank.copy()))
    return LogitMixture(components=styles, log_prior=np.zeros(3), name="three")


@pytest.mark.timeout(60)
def test_advancing_pick_by_pick_with_styles_and_keepers_matches_rebuilding(
    board: Board,
) -> None:
    league = League(teams=4, bench=3, keepers=2)
    model = three_styles()
    one = World(
        league=league,
        baselines=board.baselines(league),
        players=board.players,
        adp=board.adp_table(league),
        model=model,
        runs=10,
    )
    keepers = keepers_for(one, np.random.default_rng(2))
    engine = DraftEngine(league.context("styles", keepers), player_pool=board.players.values())
    predictor = LivePredictor(model, one.adp, runs=1, max_rounds=None, team_range=None)
    drafter = ModelDrafter(predictor, board.players, np.random.default_rng(4))
    live = predictor.rebuild(engine)
    moved = 0
    for _ in range(20):
        clock = engine.on_the_clock()
        assert clock is not None
        chosen = drafter.choose(engine, clock.manager_id)
        engine.apply(
            PickMade(
                pick=DraftPick(
                    platform=Platform.SLEEPER,
                    draft_id="styles",
                    pick_no=clock.pick_no,
                    round=clock.round,
                    round_pick=clock.round_pick,
                    draft_slot=clock.slot,
                    manager=engine.context.manager(clock.manager_id),
                    player=chosen,
                    observed_at=datetime(2000, 1, 1, tzinfo=UTC),
                )
            )
        )
        before = {team: p.copy() for team, p in live.log_posteriors.items()}
        live = predictor.advance(live, engine.picks[-1:])
        rebuilt = predictor.rebuild(engine)
        assert np.array_equal(live.state.available, rebuilt.state.available)
        assert np.array_equal(live.state.counts, rebuilt.state.counts)
        for team, posterior in rebuilt.log_posteriors.items():
            assert np.allclose(live.log_posteriors[team], posterior)
            moved += int(not np.allclose(before[team], posterior))
    assert moved >= 10  # the styles really were being told apart
    assert int(live.state.counts.sum()) == 20 + len(keepers)


def test_a_keeper_takes_the_nearest_free_round() -> None:
    assert _free_round(5, set(), 16) == 5
    assert _free_round(5, {5, 6}, 16) == 7
    assert _free_round(16, {16}, 16) == 15  # never wraps round to the first
    with pytest.raises(ValueError, match="more keepers"):
        _free_round(1, {1, 2}, 2)


def test_keepers_go_a_little_after_their_round_in_any_league_size(board: Board) -> None:
    for teams in (10, 12, 14):
        league = League(teams, bench=7, keepers=2)
        one = world(board, league)
        adp = {entry.player_id: entry.adp for entry in one.adp.entries}
        for keeper in keepers_for(one, np.random.default_rng(1)):
            goes = math.ceil(adp[keeper.player_platform_id] / 12)  # 12-team picks
            assert keeper.round is not None
            assert goes < keeper.round <= goes + 4


def test_the_whole_grid_fails_an_odd_roster_no_single_league_can_show() -> None:
    second_k = replace_round(GOOD, 14, Position.K)

    def draft(n: int, teams: list[SeatResult]) -> DraftResult:
        return DraftResult(
            league=TWELVE, seed=n, seats=dict(enumerate(teams, 1)), seconds=0.0, odds_used=True
        )

    # Two of six teams in each of eight leagues: 33%, never clear in one league.
    league = _league_report(
        TWELVE,
        [draft(0, [seat(*second_k), seat(*second_k), *(seat(*GOOD) for _ in range(4))])],
        Limits(),
    )
    assert league.passed
    grid = _grid_odd([league] * 8, Limits())
    assert grid["second K"].teams == 16
    assert grid["second K"].over
    fine = _grid_odd(
        [_league_report(TWELVE, [draft(0, [seat(*GOOD)] * 6)], Limits())] * 8, Limits()
    )
    assert not any(one.over for one in fine.values())
