"""The backtest: replaying drafts, scoring teams on actual points, the strategies, the
run and its report, the projections ADP check and the command line."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ontheclock import cli, sealed
from ontheclock.adapters.sleeper.projections import STANDARD, STAT_ROWS, SleeperStatRow
from ontheclock.backtest import cli as backtest_cli
from ontheclock.backtest import run as run_module
from ontheclock.backtest.adp_check import adp_agreement, payload_adp
from ontheclock.backtest.pooled import pool
from ontheclock.backtest.replay import (
    ROOMS,
    Ranking,
    ReplayError,
    Room,
    TakenPlayerError,
    context_for,
    left_out,
    manager_id,
    ranking_from,
    replay,
)
from ontheclock.backtest.rewind import odds_problem
from ontheclock.backtest.run import (
    ACTUAL,
    ADP,
    ADVICE,
    ADVICE_NO_ODDS,
    BacktestConfig,
    DraftTimeoutError,
    SeasonData,
    run_backtest,
)
from ontheclock.backtest.scoring import (
    WireWeeks,
    league_scoring,
    lineup_points,
    points_by_player,
    ranks,
    team_points,
    week_points,
)
from ontheclock.backtest.strategies import AdpDrafter, AdviceDrafter, position_caps
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.models import PlayerRef, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.pipeline import Split
from ontheclock.recommend.live import LIVE_ADVICE
from ontheclock.recommend.picks import AdviceSettings
from tests import backtest_helpers as h
from tests.prediction_helpers import follower

LIGHT = replace(LIVE_ADVICE, consider=6, look_at=10)
"""The live advice with a narrow look ahead: a replayed draft asks for advice at every
pick of the seat, and the live width would bring these tests near their time limit."""

LIVE_SEAL_SHARE = sealed.SEAL_SHARE


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every made-up draft open: the seal is a hash draw, so it would quietly leave
    some helper drafts out of tests about other things. The seal's own tests set it."""
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


RB, WR, QB, TE, K, DEF = (
    Position.RB,
    Position.WR,
    Position.QB,
    Position.TE,
    Position.K,
    Position.DEF,
)


def players() -> dict[str, PlayerRef]:
    return {
        f"p{n}": PlayerRef(
            platform_id=f"p{n}",
            player_key=f"sleeper:p{n}",
            name=f"Player {n}",
            position=h.position(n),
            nfl_team="KC",
        )
        for n in range(1, h.PLAYERS + 1)
    }


def by_adp() -> Ranking:
    return ranking_from([f"p{n}" for n in range(1, h.PLAYERS + 1)], players())


def season(model: bool = False) -> SeasonData:
    book = AdpBook.build(h.adp_drafts(), DatasetConfig(min_adp_drafts=30))
    return SeasonData(
        season=h.SEASON,
        projections=h.projection_rows(),
        stats=h.stat_rows(),
        book=book,
        model=follower(2.0) if model else None,
        max_rounds=None,
        team_range=(2, 20),
        split=Split(test_season=h.SEASON, by_hash=False, test_share=0.2) if model else None,
    )


class Takes:
    """A drafter that takes the given players in turn."""

    def __init__(self, *ids: str) -> None:
        self.ids = list(ids)

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        return players()[self.ids.pop(0)]


# ----------------------------------------------------------------------- left out


def test_a_plain_redraft_board_is_used() -> None:
    assert left_out(h.draft()) is None


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"draft_type": DraftType.AUCTION}, "not a snake or linear draft"),
        ({"league_kind": LeagueKind.MOCK}, "mock draft"),
        ({"league_kind": LeagueKind.KEEPER}, "keeper or dynasty league"),
        ({"keepers": frozenset({3})}, "kept players"),
        ({"team_of": {1: 2, 8: 1}}, "traded picks"),
        ({"teams": 21, "rounds": 1, "order": list(range(1, 22))}, "board too large"),
        ({"roster": {RosterSlot.DL: 1, RosterSlot.BENCH: 7}}, "defensive-player slots"),
        ({"scoring_type": "dynasty_ppr"}, "defensive-player or dynasty rankings"),
        ({"roster": {RosterSlot.QB: 9}}, "fewer rounds than starting slots"),
    ],
)
def test_boards_that_cannot_be_replayed_faithfully_say_why(
    changes: dict[str, object], reason: str
) -> None:
    assert left_out(h.draft(**changes)) == reason  # type: ignore[arg-type]


def test_a_short_board_or_a_player_taken_twice_is_left_out() -> None:
    short = h.draft()
    short = short.model_copy(update={"picks": short.picks[:-1]})
    assert left_out(short) == "incomplete board"
    order = h.sensible_order()
    order[5] = order[4]
    assert left_out(h.draft(order)) == "a player taken twice"


def test_mocks_and_weeks_are_chosen_by_the_caller() -> None:
    mock = h.draft(league_kind=LeagueKind.MOCK)
    assert left_out(mock, include_mocks=True) is None
    weeks = ("2025-W34", "2025-W36")
    assert left_out(h.draft(week="2025-W35"), weeks=weeks) is None
    assert left_out(h.draft(week="2025-W37"), weeks=weeks) == "outside the weeks asked for"
    assert left_out(h.draft(week=None), weeks=weeks) == "start week unknown"


def test_the_context_has_one_manager_per_column_in_the_board_order() -> None:
    context = context_for(h.draft())
    assert context.slot_to_manager_id == {s: manager_id(s) for s in range(1, h.TEAMS + 1)}
    assert context.owner_of_pick(1) == "m1"
    assert context.owner_of_pick(h.TEAMS + 1) == f"m{h.TEAMS}"  # the snake turns
    assert context.scoring.points_per_reception == 1.0
    assert context.roster.slots == h.LINEUP


# ------------------------------------------------------------------------- replay


def test_replaying_without_a_drafter_gives_the_real_draft() -> None:
    board = h.draft()
    result = replay(board, 2, None, players=players(), ranking=by_adp())
    assert result.substitutions == 0
    for slot, roster in result.rosters.items():
        assert roster == [p.player_id for p in board.picks if p.team == slot]


class FirstThenBest:
    """Takes ``first`` with its first pick, then the best player left by ADP."""

    def __init__(self, first: str) -> None:
        self.first: str | None = first

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        if self.first is not None:
            pid, self.first = self.first, None
            return players()[pid]
        taken = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()} | gone
        best = by_adp().best(taken, allow=lambda _: True)
        assert best is not None
        return players()[best]


def test_a_player_the_seat_took_is_replaced_by_the_same_position_best_left() -> None:
    board = h.draft()
    # Seat 1 takes, at pick 1, the player team 2 really took with its second pick;
    # team 2 must take the best player of his position still there instead.
    real_two = [p.player_id for p in board.picks if p.team == 2]
    back = real_two[1]
    wanted = h.position(int(back[1:]))
    result = replay(board, 1, FirstThenBest(back), players=players(), ranking=by_adp())
    assert result.seat_picks[0] == back
    stand_in = result.rosters[2][real_two.index(back)]
    assert stand_in != back
    assert h.position(int(stand_in[1:])) is wanted
    assert result.substitutions >= 1


def test_with_none_of_his_position_left_the_stand_in_is_the_best_of_any() -> None:
    only = Ranking(order=("p2", "p3"), positions={"p2": WR, "p3": QB})
    assert only.best({"p2"}, RB, allow=lambda _: True) is None
    assert only.best(set(), allow=lambda _: True) == "p2"
    assert only.best(set(), allow=lambda pid: pid != "p2") == "p3"


def real_rosters(board: CorpusDraft) -> dict[int, list[str]]:
    return {
        team: [p.player_id for p in board.picks if p.team == team]
        for team in range(1, board.teams + 1)
    }


class Script:
    """Takes the players listed, one a pick."""

    def __init__(self, *player_ids: str) -> None:
        self._ids = list(player_ids)

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        return players()[self._ids.pop(0)]


class Random:
    """Takes any player still on the board, and counts the board each time."""

    def __init__(self, seed: int) -> None:
        self._rng = np.random.default_rng(seed)
        self.seen: list[tuple[int, int]] = []

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        taken = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()} | gone
        clock = engine.on_the_clock()
        assert clock is not None
        self.seen.append((clock.pick_no, len(taken)))
        left = sorted(set(players()) - taken)
        return players()[left[int(self._rng.integers(len(left)))]]


@pytest.mark.parametrize("room", ROOMS)
def test_picking_as_in_the_real_draft_gives_the_real_rosters(room: Room) -> None:
    board = h.draft()
    for seat, own in real_rosters(board).items():
        result = replay(board, seat, Script(*own), players=players(), ranking=by_adp(), room=room)
        assert result.rosters == real_rosters(board)
        assert result.substitutions == 0
        assert result.gone == []


def test_in_the_line_room_the_next_team_of_his_position_gets_a_passed_player() -> None:
    board = h.draft()
    real = real_rosters(board)
    passed = real[1][0]  # p1, our manager's first pick, a running back
    next_back = next(p for p in board.picks if p.pick_no > 1 and p.position is RB and p.team != 1)
    real_round = [p.player_id for p in board.picks if p.team == next_back.team].index(
        next_back.player_id
    )
    other = "p60"
    result = replay(
        board, 1, Script(other, *real[1][1:]), players=players(), ranking=by_adp(), room="line"
    )
    assert result.rosters[next_back.team][real_round] == passed
    assert result.gone == []
    # Under the usual rule he just leaves the board.
    usual = replay(board, 1, Script(other, *real[1][1:]), players=players(), ranking=by_adp())
    assert usual.gone == [passed]
    assert all(passed not in roster for roster in usual.rosters.values())


@pytest.mark.parametrize("seed", range(12))
def test_in_the_line_room_one_player_leaves_at_each_pick(seed: int) -> None:
    board = h.draft(draft_hash=f"random{seed}")
    drafter = Random(seed)
    seat = seed % h.TEAMS + 1
    result = replay(board, seat, drafter, players=players(), ranking=by_adp(), room="line")
    assert all(taken == pick_no - 1 for pick_no, taken in drafter.seen)
    every = [player for roster in result.rosters.values() for player in roster]
    assert len(every) == len(set(every)) == len(board.picks)


def test_an_unknown_room_rule_is_refused() -> None:
    with pytest.raises(ValueError, match="room must be"):
        replay(h.draft(), 1, None, players=players(), ranking=by_adp(), room="queue")  # type: ignore[arg-type]


def test_a_run_takes_the_room_rule_and_the_report_names_it() -> None:
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1")]
    config = BacktestConfig(
        weeks=("2025-W34", "2025-W36"), strategies=(ADP, ACTUAL), runs=1, bootstrap=10
    )
    usual = run_backtest(drafts, season(), config)
    line = run_backtest(drafts, season(), replace(config, room="line"))
    assert usual.room == "gone"
    assert "room" not in usual.model_dump()
    assert "Room rule" not in backtest_cli.format_report(usual)
    assert line.model_dump()["room"] == "line"
    assert "Room rule: line" in backtest_cli.format_report(line)
    with pytest.raises(ValueError, match="different room rules"):
        pool([usual, line], ADP, ACTUAL)


def test_a_drafter_that_takes_a_taken_player_is_an_error() -> None:
    board = h.draft()
    second_pick_of_seat_1 = 2 * h.TEAMS  # snake: picks 1 and 8
    taken = board.picks[1].player_id  # gone at pick 2
    with pytest.raises(TakenPlayerError, match="already taken") as raised:
        replay(board, 1, Takes("p1", taken), players=players(), ranking=by_adp())
    assert isinstance(raised.value, ReplayError)
    assert second_pick_of_seat_1 == 8


def test_a_seat_outside_the_board_is_refused() -> None:
    with pytest.raises(ValueError, match="seat 9"):
        replay(h.draft(), 9, None, players=players(), ranking=by_adp())


def test_a_ranking_lists_each_player_once_and_knows_positions() -> None:
    ranking = ranking_from(["p1", "p2"], players(), extra=["p2", "p3", "zz"])
    assert ranking.order == ("p1", "p2", "p3", "zz")
    assert ranking.positions["p3"] is QB
    assert ranking.positions["zz"] is None


# ------------------------------------------------------------------------ scoring


def test_the_best_lineup_is_found_exactly_with_flex() -> None:
    slots = {RosterSlot.RB: 1, RosterSlot.WR: 1, RosterSlot.FLEX: 1, RosterSlot.BENCH: 3}
    # Greedy (best player to the narrowest slot first) would put the 100-point RB in RB,
    # then has only the 10-point WR for WR: the exact answer is the same here, but
    # with two RBs and one WR, flex must take the second RB.
    team = [(RB, 100.0), (RB, 90.0), (WR, 10.0), (TE, 80.0)]
    assert lineup_points(slots, team) == pytest.approx(200.0)


def test_a_negative_season_sits_and_unknown_positions_cannot_start() -> None:
    slots = {RosterSlot.DEF: 1, RosterSlot.QB: 1}
    assert lineup_points(slots, [(DEF, -5.0), (None, 300.0), (QB, 50.0)]) == 50.0
    assert lineup_points(slots, []) == 0.0
    assert lineup_points({RosterSlot.BENCH: 2}, [(QB, 9.0)]) == 0.0


def test_places_share_ties() -> None:
    assert ranks({1: 10.0, 2: 30.0, 3: 10.0, 4: 5.0}) == {1: 2.5, 2: 1.0, 3: 2.5, 4: 4.0}


def test_actual_points_use_the_leagues_reception_scoring() -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS

    rows = STAT_ROWS.validate_python(
        [
            {
                "player_id": "a",
                "stats": {"pts_std": 100.0, "rec": 50.0, "bonus_rec_te": 50.0},
                "player": {"position": "TE"},
            },
            {"player_id": "b", "stats": {"rec": 9.0}, "player": {"position": "WR"}},
        ]
    )
    assert points_by_player(rows, ppr=0.0) == {"a": 100.0}
    assert points_by_player(rows, ppr=1.0, te_premium=0.5) == {"a": pytest.approx(175.0)}


# --------------------------------------------------------------------- strategies


def engine_at(board_picks: int, order: list[int] | None = None) -> DraftEngine:
    """An engine after the first ``board_picks`` picks of the sensible board."""
    from ontheclock.domain.events import PickMade
    from ontheclock.domain.models import DraftPick

    board = h.draft(order)
    context = context_for(board)
    engine = DraftEngine(context)
    known = players()
    for pick in board.picks[:board_picks]:
        place = context.position_of(pick.pick_no)
        engine.apply(
            PickMade(
                pick=DraftPick(
                    platform=context.platform,
                    draft_id=context.draft_id,
                    pick_no=pick.pick_no,
                    round=place.round,
                    round_pick=place.round_pick,
                    draft_slot=place.slot,
                    manager=context.manager(manager_id(pick.team)),
                    player=known[pick.player_id],
                    observed_at="2025-08-20T00:00:00Z",  # type: ignore[arg-type]
                )
            )
        )
    return engine


def test_adp_drafter_takes_the_best_by_adp_early() -> None:
    engine = engine_at(0)
    assert AdpDrafter(by_adp(), players()).choose(engine, "m1").platform_id == "p1"


def test_adp_drafter_waits_on_kickers_and_fills_open_slots_at_the_end() -> None:
    caps = position_caps(RosterRequirements(slots=h.LINEUP))
    assert caps[K] == 1
    assert caps[DEF] == 1
    assert caps[QB] == 2
    assert caps[TE] == 2
    # Only K and DEF left on the board but the team has picks to spare: the rails
    # can't be met, so it falls back to the best of anyone left.
    ranking = Ranking(order=("p9", "p10"), positions={"p9": K, "p10": DEF})
    pick = AdpDrafter(ranking, players()).choose(engine_at(0), "m1")
    assert pick.platform_id == "p9"
    # Late: after 24 picks every team has 2 picks left and K, DEF still open.
    engine = engine_at(24)
    choice = AdpDrafter(by_adp(), players()).choose(engine, "m1")
    assert choice.position in (K, DEF)


def test_adp_drafter_respects_a_league_position_limit() -> None:
    caps = position_caps(RosterRequirements(slots=h.LINEUP, position_limits={QB: 1, RB: 3}))
    assert caps[QB] == 1
    assert caps[RB] == 3


def test_adp_drafter_with_nobody_left_says_so() -> None:
    empty = Ranking(order=(), positions={})
    with pytest.raises(LookupError):
        AdpDrafter(empty, players()).choose(engine_at(0), "m1")


def test_advice_drafter_takes_the_first_option_and_falls_back_without_one() -> None:
    data = season()
    baselines = data.baselines(1.0, 0.0)
    fallback = AdpDrafter(by_adp(), players())
    advice = AdviceDrafter(baselines, players(), fallback)
    first = advice.choose(engine_at(0), "m1")
    assert first.position is not None
    assert first.position not in (K, DEF)
    assert advice.fell_back == 0
    assert advice.would_last == {}  # no odds, so nothing known about who lasts
    empty = AdviceDrafter((), players(), fallback)
    assert empty.choose(engine_at(0), "m1").platform_id == "p1"
    assert empty.fell_back == 1


# ---------------------------------------------------------------------------- run


def test_a_run_compares_every_strategy_seat_by_seat() -> None:
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1"), h.draft(draft_hash="t2")]
    config = BacktestConfig(
        weeks=("2025-W34", "2025-W36"), seats_per_draft=2, runs=40, bootstrap=200, advice=LIGHT
    )
    report = run_backtest(drafts, season(model=True), config)
    assert report.strategies == (ADVICE, ADVICE_NO_ODDS, ADP, ACTUAL)
    assert report.drafts_used == 2
    assert len(report.seats) == 4
    assert report.left_out == {"outside the weeks asked for": 32}
    assert not report.stopped_early
    for row in report.seats:
        assert set(row.points) == set(report.strategies)
        assert row.substitutions[ACTUAL] == 0
        assert all(1 <= place <= h.TEAMS for place in row.rank.values())
        # Each real team of the made-up board drafted one kicker and one defense.
        assert row.kickers_defenses[ACTUAL] == 2
    assert report.overall is not None
    names = {(c.first, c.second) for c in report.overall.comparisons}
    assert (ADVICE, ADP) in names
    assert (ADVICE, ACTUAL) in names
    for c in report.overall.comparisons:
        assert c.low is not None
        assert c.high is not None
        assert c.low <= c.high
    assert set(report.by_bucket) == {"ppr"}
    assert report.overall.strategies[ACTUAL].mean_kickers_defenses == 2.0
    # The same input gives the same report.
    again = run_backtest(drafts, season(model=True), config)
    assert again.seats == report.seats


def test_without_a_model_the_advice_with_odds_is_left_out() -> None:
    report = run_backtest(
        [*h.adp_drafts(), h.draft()], season(), BacktestConfig(bootstrap=0, advice=LIGHT)
    )
    assert ADVICE not in report.strategies
    assert report.overall is not None
    assert all(c.low is None for c in report.overall.comparisons)
    with pytest.raises(ValueError, match="no strategy left"):
        run_backtest([], season(), BacktestConfig(strategies=(ADVICE,)))


def test_drafts_of_another_season_or_without_earlier_adp_are_not_replayed() -> None:
    drafts = [h.draft(draft_hash="early", week="2025-W30"), h.draft(season="2024")]
    report = run_backtest(
        [*h.adp_drafts(), *drafts],
        season(),
        BacktestConfig(weeks=("2025-W30", "2025-W30"), advice=LIGHT),
    )
    assert report.drafts_seen == 33
    assert report.left_out["no ADP from earlier weeks"] == 1
    assert report.overall is None


def test_a_time_budget_stops_new_drafts_and_says_so() -> None:
    ticks = iter(float(n) for n in range(1000))
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1"), h.draft(draft_hash="t2")]
    config = BacktestConfig(strategies=(ADP,), time_budget_s=0.5, max_drafts=None)
    report = run_backtest(drafts, season(), config, clock=lambda: next(ticks))
    assert report.stopped_early
    assert report.left_out["time budget ran out"] == 2


def test_max_drafts_and_unpredictable_boards_are_counted() -> None:
    big = h.draft(draft_hash="big", teams=4)
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1"), big]
    data = season(model=True)
    data.team_range = (6, 12)  # the model knows nothing of 4-team leagues
    report = run_backtest(
        drafts, data, BacktestConfig(max_drafts=1, weeks=("2025-W35", "2025-W35"), advice=LIGHT)
    )
    assert report.left_out["outside what the pick model was fitted on"] == 2
    report = run_backtest(
        drafts,
        season(),
        BacktestConfig(max_drafts=1, weeks=("2025-W35", "2025-W35"), strategies=(ADP,)),
    )
    assert report.left_out["past --max-drafts"] == 1
    assert report.drafts_used == 1


def deep_board(rounds: int) -> CorpusDraft:
    return h.draft(list(range(1, 2 * rounds + 1)), draft_hash=f"deep{rounds}", teams=2,
                   rounds=rounds)  # fmt: skip


@pytest.mark.parametrize(("rounds", "usable"), [(23, True), (30, True), (31, False)])
def test_the_replay_and_rewind_predict_the_boards_the_live_server_does(
    rounds: int, usable: bool
) -> None:
    """Models trained on up to 22 rounds are replayed with odds up to the live limit."""
    data = season(model=True)
    data.max_rounds = 22
    draft = deep_board(rounds)
    config = BacktestConfig(advice=LIGHT)

    assert (odds_problem(draft, data, config) is None) is usable
    drafts, _, reasons = run_module._usable([draft], data, config)
    # Over 30 rounds the replay itself stops first.
    assert (drafts, dict(reasons)) == (([draft], {}) if usable else ([], {"board too large": 1}))


def test_the_replayed_advice_gets_a_predictor_with_the_live_limit() -> None:
    data = season(model=True)
    data.max_rounds = 22
    draft = deep_board(30)
    table = data.book.table_for(draft)
    assert table is not None
    _, advice = run_module._drafter(
        ADVICE, draft, 1, data, BacktestConfig(advice=LIGHT), by_adp(), table
    )
    assert advice is not None
    assert advice.predictor is not None
    assert advice.predictor.max_rounds == 30


@pytest.mark.timeout(120)
def test_worker_processes_give_the_same_report() -> None:
    drafts = [*h.adp_drafts(), *(h.draft(draft_hash=f"t{i}") for i in range(3))]
    config = BacktestConfig(strategies=(ADVICE_NO_ODDS, ADP), bootstrap=50, advice=LIGHT)
    one = run_backtest(drafts, season(), config)
    many = run_backtest(drafts, season(), config, workers=2)
    assert many.seats == one.seats
    with pytest.raises(ValueError, match="workers"):
        run_backtest(drafts, season(), config, workers=-1)
    with pytest.raises(ValueError, match="draft_timeout_s"):
        run_backtest(drafts, season(), config, draft_timeout_s=0)


def _stuck(*args: object) -> object:
    time.sleep(120)
    return [], 0


@pytest.mark.timeout(60)
def test_a_stuck_draft_stops_the_run_instead_of_hanging_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The pool's workers are forked here, so they see the stuck replay.
    monkeypatch.setattr(run_module, "replay_draft", _stuck)
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1"), h.draft(draft_hash="t2")]
    began = time.monotonic()
    with pytest.raises(DraftTimeoutError, match="stuck"):
        run_backtest(
            drafts, season(), BacktestConfig(strategies=(ADP,)), workers=1, draft_timeout_s=1.0
        )
    assert time.monotonic() - began < 30


def _broken(draft: object, *args: object) -> object:
    raise KeyError("boom")


@pytest.mark.timeout(60)
@pytest.mark.parametrize("workers", [0, 1])
def test_a_draft_whose_replay_fails_is_left_out_and_counted(
    monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    monkeypatch.setattr(run_module, "replay_draft", _broken)
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1")]
    report = run_backtest(drafts, season(), BacktestConfig(strategies=(ADP,)), workers=workers)
    assert report.left_out["replay failed (KeyError)"] == 1
    assert report.drafts_used == 0
    assert report.overall is None


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"strategies": ("magic",)}, "unknown strategies"),
        ({"strategies": ()}, "unknown strategies"),
        ({"strategies": (ADP, ADP)}, "twice"),
        ({"seats_per_draft": 0}, "seats_per_draft"),
        ({"max_drafts": 0}, "max_drafts"),
        ({"room": "queue"}, "room must be"),
        ({"room": "line", "auction": "next", "strategies": (ADVICE, ACTUAL)}, "no room rule"),
        ({"runs": 0}, "runs"),
        ({"bootstrap": -1}, "bootstrap"),
        ({"schedules": -1}, "schedules"),
        ({"time_budget_s": 0.0}, "time_budget_s"),
        ({"weeks": ("2025-W36", "2025-W34")}, "after the last"),
    ],
)
def test_bad_settings_are_refused(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        BacktestConfig(**changes)  # type: ignore[arg-type]


# ---------------------------------------------------------------------- adp check


def test_the_payload_adp_agrees_best_with_the_week_it_was_taken() -> None:
    adp = payload_adp(h.projection_rows())
    assert adp["p1"] == 1.0
    assert len(adp) == h.PLAYERS
    rng = np.random.default_rng(1)
    drafts = []
    for week, noise in (("2025-W33", 0), ("2025-W40", 6)):
        for i in range(6):
            order = list(range(1, h.PLAYERS + 1))
            if noise:
                keys = np.arange(len(order)) + rng.normal(0, noise, len(order))
                order = [order[j] for j in np.argsort(keys)]
            drafts.append(h.draft(order, draft_hash=f"{week}-{i}", week=week))
    weeks = adp_agreement(drafts, adp, season=h.SEASON, top=30)
    assert [w.week for w in weeks] == ["2025-W33", "2025-W40"]
    assert weeks[0].spearman > weeks[1].spearman
    assert weeks[0].drafts == 6
    # Too few drafts in a week: left out.
    assert adp_agreement(drafts[:3], adp, season=h.SEASON) == []
    with pytest.raises(ValueError, match="top"):
        adp_agreement(drafts, adp, season=h.SEASON, top=3)


def test_players_nobody_drafts_have_no_payload_adp() -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS

    rows = STAT_ROWS.validate_python(
        [{"player_id": "a", "stats": {"adp_ppr": 999.0}}, {"player_id": "b", "stats": {}}]
    )
    assert payload_adp(rows) == {}


# --------------------------------------------------------------- command line


def write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    from ontheclock.prediction.corpus import write_drafts

    corpus = tmp_path / "corpus"
    write_drafts(corpus, [*h.adp_drafts(), h.draft(draft_hash="t1"), h.draft(draft_hash="t2")])
    projections = tmp_path / "proj.json"
    projections.write_text(json.dumps(h.payload()))
    stats = tmp_path / "stats.json"
    stats.write_text(json.dumps(h.payload(stats=True)))
    return corpus, projections, stats


def test_the_command_line_runs_a_backtest_and_writes_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus, projections, stats = write_inputs(tmp_path)
    out = tmp_path / "out" / "report.json"
    code = cli.main(
        [
            "backtest", "run", "--corpus", str(corpus), "--season", "2025",
            "--projections", str(projections), "--stats", str(stats),
            "--weeks", "2025-W34:2025-W36", "--out", str(out), "--seats", "1",
        ]
    )  # fmt: skip
    assert code == 0
    text = capsys.readouterr()
    assert "advice-no-odds vs adp" in text.out
    assert "2 drafts replayed" in text.out
    assert "without pick odds" in text.err
    saved = json.loads(out.read_text())
    assert saved["drafts_used"] == 2


def test_the_command_line_runs_with_models(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from ontheclock.prediction.models import save_model

    corpus, projections, stats = write_inputs(tmp_path)
    models = tmp_path / "models"
    save_model(follower(2.0), models / "archetypes.json")
    info = {"max_rounds": 20, "min_teams": 4, "max_teams": 12}
    (models / "report.json").write_text(json.dumps({"info": info}))
    base = [
        "backtest", "run", "--corpus", str(corpus), "--season", "2025",
        "--projections", str(projections), "--stats", str(stats), "--models", str(models),
    ]  # fmt: skip
    with pytest.raises(SystemExit, match="does not say which drafts"):
        cli.main(base)
    info["split_plan"] = {"test_season": "2025", "by_hash": False, "test_share": 0.2}  # type: ignore[assignment]
    (models / "report.json").write_text(json.dumps({"info": info}))
    code = cli.main(
        [
            "backtest", "run", "--corpus", str(corpus), "--season", "2025",
            "--projections", str(projections), "--stats", str(stats), "--models", str(models),
            "--runs", "30", "--max-drafts", "1", "--seats", "1", "--time-budget-min", "30",
        ]
    )  # fmt: skip
    assert code == 0
    out = capsys.readouterr().out
    assert "advice vs adp" in out
    assert "held out (season 2025 (trained on earlier seasons))" in out


def test_the_command_line_refuses_bad_input(tmp_path: Path) -> None:
    corpus, projections, stats = write_inputs(tmp_path)
    base = [
        "backtest",
        "run",
        "--season",
        "2025",
        "--projections",
        str(projections),
        "--stats",
        str(stats),
    ]
    with pytest.raises(SystemExit, match="no corpus"):
        cli.main([*base, "--corpus", str(tmp_path / "nothing")])
    with pytest.raises(SystemExit, match="unknown strategies"):
        cli.main([*base, "--corpus", str(corpus), "--strategies", "magic"])
    with pytest.raises(SystemExit, match="workers"):
        cli.main([*base, "--corpus", str(corpus), "--workers", "65"])
    with pytest.raises(SystemExit, match="schedules"):
        cli.main([*base, "--corpus", str(corpus), "--schedules", "-1"])
    with pytest.raises(SystemExit, match="season_worlds"):
        cli.main([*base, "--corpus", str(corpus), "--season-worlds", "501"])
    with pytest.raises(SystemExit):
        cli.main([*base, "--corpus", str(corpus), "--weeks", "August"])


def test_weeks_and_counts_are_parsed() -> None:
    import argparse

    assert backtest_cli._weeks("2025-W34:2025-W36") == ("2025-W34", "2025-W36")
    assert backtest_cli._weeks("2025-W34") == ("2025-W34", "2025-W34")
    with pytest.raises(argparse.ArgumentTypeError):
        backtest_cli._weeks("2025-W36:2025-W34")
    with pytest.raises(argparse.ArgumentTypeError):
        backtest_cli._positive("0")


def test_a_report_with_nothing_replayed_says_what_was_left_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus, projections, stats = write_inputs(tmp_path)
    code = cli.main(
        [
            "backtest", "run", "--corpus", str(corpus), "--season", "2025",
            "--projections", str(projections), "--stats", str(stats),
            "--weeks", "2025-W50:2025-W51", "--strategies", "adp",
        ]
    )  # fmt: skip
    assert code == 0
    assert "No draft could be replayed" in capsys.readouterr().out


def test_the_adp_check_marks_the_closest_week(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus, projections, _ = write_inputs(tmp_path)
    code = cli.main(
        [
            "backtest",
            "adp-check",
            "--corpus",
            str(corpus),
            "--season",
            "2025",
            "--projections",
            str(projections),
            "--top",
            "30",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "2025-W33" in out
    assert "<- closest" in out
    code = cli.main(
        [
            "backtest",
            "adp-check",
            "--corpus",
            str(corpus),
            "--season",
            "2019",
            "--projections",
            str(projections),
        ]
    )
    assert "No week had enough drafts" in capsys.readouterr().out
    empty = tmp_path / "empty.json"
    empty.write_text("[]")
    with pytest.raises(SystemExit, match="no adp_ppr"):
        cli.main(
            [
                "backtest",
                "adp-check",
                "--corpus",
                str(corpus),
                "--season",
                "2025",
                "--projections",
                str(empty),
            ]
        )


# ------------------------------------------------------------------- fairness


def test_the_real_managers_players_leave_the_board_at_their_real_pick() -> None:
    board = h.draft()
    real_one = [p.player_id for p in board.picks if p.team == 1]
    # The strategy passes on the seat's real first pick (p1) for p2 ...
    result = replay(board, 1, FirstThenBest("p2"), players=players(), ranking=by_adp())
    # ... so p1 is gone from pick 1 on: the strategy can't take him later at a
    # discount, and nobody else gets him either.
    assert "p1" in result.gone
    assert all("p1" not in roster for roster in result.rosters.values())
    # A real pick the strategy also made is not "gone".
    same = replay(board, 1, Takes(*real_one), players=players(), ranking=by_adp())
    assert same.gone == []
    assert same.rosters[1] == real_one


def test_the_advice_never_takes_a_gone_player() -> None:
    data = season()
    advice = AdviceDrafter(data.baselines(1.0, 0.0), players(), AdpDrafter(by_adp(), players()))
    gone = frozenset({f"p{n}" for n in range(1, 30)})
    choice = advice.choose(engine_at(0), "m1", gone)
    assert choice.platform_id not in gone
    adp_choice = AdpDrafter(by_adp(), players()).choose(engine_at(0), "m1", gone)
    assert adp_choice.platform_id == "p30" or adp_choice.platform_id not in gone


def test_the_seat_is_placed_against_the_real_other_teams() -> None:
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1")]
    report = run_backtest(
        drafts, season(), BacktestConfig(strategies=(ADP, ACTUAL), seats_per_draft=4)
    )
    data = season()
    real = replay(h.draft(draft_hash="t1"), 1, None, players=players(), ranking=by_adp()).rosters
    weeks = data.actual(1.0, 0.0)
    positions = {pid: p.position for pid, p in players().items()}
    real_scores = {t: team_points(h.LINEUP, r, positions, weeks) for t, r in real.items()}
    for row in report.seats:
        assert row.points[ACTUAL] == pytest.approx(real_scores[row.seat], abs=0.01)
        others = [v for t, v in real_scores.items() if t != row.seat]
        expected = (
            1
            + sum(1 for v in others if v > row.points[ADP])
            + 0.5 * sum(1 for v in others if v == row.points[ADP])
        )
        assert row.rank[ADP] == pytest.approx(expected)


def test_drafts_the_pick_model_was_trained_on_are_not_replayed() -> None:
    data = season(model=True)
    data.split = Split(test_season="2026", by_hash=False, test_share=0.2)  # 2025 = training
    report = run_backtest([*h.adp_drafts(), h.draft()], data, BacktestConfig(advice=LIGHT))
    assert report.left_out == {
        "the pick model was trained on it": 1,
        "no ADP from earlier weeks": 32,
    }
    # A season after the model's test season: never seen in training, so replayed.
    data.split = Split(test_season="2024", by_hash=False, test_share=0.2)
    report = run_backtest([*h.adp_drafts(), h.draft()], data, BacktestConfig(advice=LIGHT))
    assert "the pick model was trained on it" not in report.left_out
    assert report.drafts_used == 1
    # A model that fitted the latest season too (and 2025 whole): 2025 is training.
    data.split = Split(test_season="2026", by_hash=True, test_share=0.2, earlier_train=True)
    report = run_backtest([*h.adp_drafts(), h.draft()], data, BacktestConfig(advice=LIGHT))
    assert report.left_out["the pick model was trained on it"] == 1
    # Its own test season is refused outright: the held-out fifth is not a fair
    # replay for a model that was fitted on the rest of that season.
    data.split = Split(test_season=h.SEASON, by_hash=True, test_share=0.2, earlier_train=True)
    with pytest.raises(ValueError, match="can't replay that season"):
        run_backtest([*h.adp_drafts(), h.draft()], data, BacktestConfig(advice=LIGHT))
    # A later season than the model's own is still replayed: it never saw it.
    data.split = Split(test_season="2024", by_hash=True, test_share=0.2, earlier_train=True)
    report = run_backtest([*h.adp_drafts(), h.draft()], data, BacktestConfig(advice=LIGHT))
    assert report.drafts_used == 1
    # The same split without the earlier seasons never saw 2025.
    data.split = Split(test_season="2026", by_hash=True, test_share=0.2)
    report = run_backtest([*h.adp_drafts(), h.draft()], data, BacktestConfig(advice=LIGHT))
    assert "the pick model was trained on it" not in report.left_out
    data.split = None
    with pytest.raises(ValueError, match="split"):
        run_backtest([h.draft()], data, BacktestConfig())


def test_weekly_scoring_sums_each_weeks_best_lineup() -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS

    slots = {RosterSlot.RB: 1, RosterSlot.BENCH: 1}
    positions = {"a": RB, "b": RB}
    # a is hurt in week 2: the backup starts and his points count.
    weeks = ({"a": 20.0, "b": 5.0}, {"b": 7.0})
    assert team_points(slots, ["a", "b"], positions, weeks) == pytest.approx(27.0)
    rows = STAT_ROWS.validate_python(
        [
            {"player_id": "a", "week": 2, "stats": {"pts_std": 10.0, "rec": 4.0}},
            {"player_id": "a", "week": 2, "stats": {"pts_std": 99.0}},
            {"player_id": "c", "week": 2, "stats": {"rec": 4.0}},
        ]
    )
    assert week_points(rows, ppr=0.5) == {"a": 12.0}


def test_a_player_who_played_and_scored_nothing_still_played() -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS

    # Sleeper leaves pts_std out of a 0-point game. The star played (gp 1) and scored 0;
    # one catch for no yards pays half a point in half PPR. A player with gp 0 sat.
    rows = STAT_ROWS.validate_python(
        [
            {"player_id": "star", "week": 3, "stats": {"gp": 1.0}},
            {"player_id": "catch", "week": 3, "stats": {"gp": 1.0, "rec": 1.0}},
            {"player_id": "backup", "week": 3, "stats": {"gp": 1.0, "pts_std": 12.0}},
            {"player_id": "sat", "week": 3, "stats": {"gp": 0.0}},
        ]
    )
    week = week_points(rows, ppr=0.5)
    assert week == {"star": 0.0, "catch": 0.5, "backup": 12.0}
    slots = {RosterSlot.WR: 1, RosterSlot.BENCH: 1}
    positions = {"star": WR, "backup": WR}
    projected = {"star": 250.0, "backup": 80.0}
    # Without hindsight the star starts on his projection and his 0 counts.
    assert team_points(slots, ["star", "backup"], positions, (week,), projected) == 0.0
    # Best ball starts the backup, as before.
    assert team_points(slots, ["star", "backup"], positions, (week,)) == 12.0


def _weekly(weeks: int) -> list[list[SleeperStatRow]]:
    """Weekly stats whose players have good and bad weeks (the season adds to about
    their actual points)."""
    return [
        STAT_ROWS.validate_python(
            [
                {
                    "player_id": f"p{n}",
                    "week": w,
                    "stats": {"pts_std": h.actual(n) / 17 * (1 + 0.6 * np.sin(n * w))},
                }
                for n in range(1, h.PLAYERS + 1)
            ]
        )
        for w in range(1, weeks + 1)
    ]


def test_a_weekly_run_plays_head_to_head_seasons() -> None:
    drafts = [*h.adp_drafts(), h.draft(draft_hash="six", teams=6, rounds=8)]
    drafts.append(h.draft(draft_hash="six2", teams=6, rounds=8))  # intervals need two drafts
    data = season()
    data.weekly = _weekly(6)
    config = BacktestConfig(
        weeks=("2025-W34", "2025-W36"),
        strategies=(ADP, ACTUAL),
        seats_per_draft=3,
        bootstrap=200,
        lineups="wire",
        schedules=60,
    )
    report = run_backtest(drafts, data, config)
    assert report.drafts_used == 2
    assert len(report.seats) == 6
    for row in report.seats:
        for numbers in (row.win_rate, row.playoffs, row.titles):
            assert set(numbers) == {ADP, ACTUAL}
            assert all(0.0 <= x <= 1.0 for x in numbers.values())
    assert report.overall is not None
    summary = report.overall.strategies[ACTUAL]
    assert summary.win_rate is not None
    assert summary.playoff_share is not None
    assert summary.title_share is not None
    (compared,) = [c for c in report.overall.comparisons if (c.first, c.second) == (ADP, ACTUAL)]
    for gain in (compared.win_rate_gain, compared.playoff_gain, compared.title_gain):
        assert gain is not None
        assert gain.low is not None
        assert gain.high is not None
        assert gain.low <= gain.value <= gain.high
    # The real managers' seats, seen from any seat, share the league's titles: three of
    # six seats hold at most all of them.
    assert sum(row.titles[ACTUAL] for row in report.seats) <= 1.0 + 1e-9
    # The same input gives the same seasons; no schedules, no head-to-head numbers.
    assert run_backtest(drafts, data, config).seats == report.seats
    off = run_backtest(drafts, data, replace(config, schedules=0))
    assert all(not row.titles and not row.playoffs for row in off.seats)
    assert [r.points for r in off.seats] == [r.points for r in report.seats]
    assert off.overall is not None
    assert off.overall.strategies[ACTUAL].title_share is None
    text = backtest_cli.format_report(report)
    assert "Head to head:" in text
    assert "head to head: weekly wins" in text
    head_to_head = [line for line in text.splitlines() if "head to head:" in line]
    # a group with one draft has no range; every range there is says what it covers
    assert any("[these drafts " in line for line in head_to_head)
    assert all(line.count("[") == line.count("[these drafts ") for line in head_to_head)
    assert "head to head" not in backtest_cli.format_report(off).lower()


def test_a_league_too_small_for_playoffs_gets_no_head_to_head_numbers() -> None:
    drafts = [*h.adp_drafts(), h.draft(draft_hash="t1")]
    data = season()
    data.weekly = _weekly(6)
    config = BacktestConfig(
        weeks=("2025-W34", "2025-W36"), strategies=(ADP, ACTUAL), seats_per_draft=1
    )
    (row,) = run_backtest(drafts, data, config).seats
    assert h.TEAMS == 4
    assert row.points
    assert not row.win_rate


def test_weekly_season_data_scores_week_by_week() -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS

    data = season()
    assert data.scoring == "season totals"
    week = STAT_ROWS.validate_python([{"player_id": "p1", "week": 1, "stats": {"pts_std": 9.0}}])
    data.weekly = [week, week]
    assert data.scoring == "weekly best ball, 2 weeks"
    assert data.actual(1.0, 0.0) == ({"p1": 9.0}, {"p1": 9.0})


def test_the_command_line_reads_weekly_stats(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus, projections, stats = write_inputs(tmp_path)
    weekly = tmp_path / "weekly"
    weekly.mkdir()
    for week in (1, 2):
        rows = [
            {"player_id": f"p{n}", "week": week, "stats": {"pts_std": h.actual(n) / 17}}
            for n in range(1, h.PLAYERS + 1)
        ]
        (weekly / f"2025-w{week:02d}.json").write_text(json.dumps(rows))
    base = [
        "backtest", "run", "--corpus", str(corpus), "--season", "2025",
        "--projections", str(projections), "--stats", str(stats), "--strategies", "adp,actual",
        "--weekly-stats", str(weekly),
    ]  # fmt: skip
    assert cli.main([*base, "--last-week", "2"]) == 0
    assert "weekly best ball, 2 weeks" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="missing"):
        cli.main([*base, "--last-week", "3"])
    (weekly / "2025-w02.json").write_text(json.dumps([{"player_id": "p1", "week": 5, "stats": {}}]))
    with pytest.raises(SystemExit, match="another week"):
        cli.main([*base, "--last-week", "2"])


def _payload_rows(points_of: dict[int, float]) -> list[dict[str, object]]:
    return [
        {
            "player_id": f"p{n}",
            "stats": {"pts_std": 0.0, "pts_ppr": points_of[n], "adp_ppr": float(n)},
            "player": {"position": h.position(n).value},
        }
        for n in range(1, h.PLAYERS + 1)
    ]


def test_the_leak_check_spots_projections_that_know_the_season(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS
    from ontheclock.backtest.adp_check import leak_check

    rng = np.random.default_rng(3)
    season_points = {n: float(rng.uniform(0, 300)) for n in range(1, h.PLAYERS + 1)}
    actual = {f"p{n}": v for n, v in season_points.items()}
    small = {pos: 10 for pos in (QB, RB, WR, TE)}
    # Projections that are the season itself: they rank it perfectly, ADP does not.
    knowing = STAT_ROWS.validate_python(_payload_rows(season_points))
    result = leak_check(knowing, actual, tops=small)
    assert [one.position for one in result] == [RB, WR]  # 6 QBs and TEs: too few
    assert all(one.projections == 1.0 and one.adp < 0.9 for one in result)
    # Projections that follow ADP know nothing more than it does.
    blind = STAT_ROWS.validate_python(_payload_rows({n: 300.0 - n for n in season_points}))
    assert all(one.projections == one.adp for one in leak_check(blind, actual, tops=small))

    corpus, _, _ = write_inputs(tmp_path)
    stats = tmp_path / "season.json"
    stats.write_text(
        json.dumps([{"player_id": k, "stats": {"pts_std": v}} for k, v in actual.items()])
    )
    for name, rows, verdict in (
        ("knowing", _payload_rows(season_points), "LIKELY LEAK"),
        ("blind", _payload_rows({n: 300.0 - n for n in season_points}), "No sign"),
    ):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(rows))
        cli.main(
            [
                "backtest", "adp-check", "--corpus", str(corpus), "--season", "2025",
                "--projections", str(path), "--stats", str(stats), "--top", "30",
            ]
        )  # fmt: skip
        assert verdict in capsys.readouterr().out


def test_tune_and_test_parts_split_the_drafts_and_settings_reach_the_advice() -> None:
    drafts = [*h.adp_drafts(), *(h.draft(draft_hash=f"t{i}") for i in range(12))]
    config = BacktestConfig(strategies=(ADVICE_NO_ODDS,), bootstrap=0, seats_per_draft=1)
    tune = run_backtest(drafts, season(), replace(config, part="tune"))
    test = run_backtest(drafts, season(), replace(config, part="test"))
    tuned = {row.draft for row in tune.seats}
    tested = {row.draft for row in test.seats}
    assert tuned
    assert tested
    assert not tuned & tested
    assert len(tuned | tested) == 12
    assert tune.left_out["in the test part"] == len(tested)
    with pytest.raises(ValueError, match="part"):
        BacktestConfig(part="train")
    # A setting that leaves nothing to look at still drafts (the advice ranks by value).
    one = run_backtest(
        drafts, season(), replace(config, advice=AdviceSettings(consider=1, look_at=1, show=1))
    )
    assert one.drafts_used == 12
    assert one.advice_fell_back == 0


def test_sealed_drafts_are_left_out_unless_the_seal_is_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sealed, "SEAL_SHARE", LIVE_SEAL_SHARE)
    drafts = [*h.adp_drafts(), *(h.draft(draft_hash=f"s{i}") for i in range(40))]
    ours = {d.draft_hash for d in drafts[len(h.adp_drafts()) :]}
    shut = {d for d in ours if sealed.is_sealed(h.draft(draft_hash=d))}
    assert 0 < len(shut) < len(ours)
    config = BacktestConfig(strategies=(ADVICE_NO_ODDS,), bootstrap=0, seats_per_draft=1)
    every = run_backtest(drafts, season(), config)
    tune = run_backtest(drafts, season(), replace(config, part="tune"))
    test = run_backtest(drafts, season(), replace(config, part="test"))
    opened = run_backtest(drafts, season(), replace(config, open_seal=True))
    seen = {row.draft for row in every.seats}
    assert seen == ours - shut
    assert every.left_out["sealed for the final test"] == len(shut)
    assert not every.seal_opened
    assert {row.draft for row in opened.seats} == shut
    assert opened.seal_opened
    assert opened.left_out["not sealed"] == len(ours - shut)
    parts = [{row.draft for row in r.seats} for r in (tune, test, opened)]
    assert set().union(*parts) == ours
    assert sum(len(p) for p in parts) == len(ours)
    # No tune-part draft is ever sealed: tuning keeps its share whatever the seal takes.
    assert not parts[0] & shut
    with pytest.raises(ValueError, match="seal"):
        BacktestConfig(part="test", open_seal=True)


def test_the_seal_opens_only_with_a_model_that_never_saw_its_season(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sealed, "SEAL_SHARE", 1.0)
    monkeypatch.setattr(sealed, "TUNE_SHARE", 0.0)
    drafts = [*h.adp_drafts(), h.draft(draft_hash="s1")]
    config = BacktestConfig(
        strategies=(ADVICE,), runs=20, bootstrap=0, seats_per_draft=1, advice=LIGHT, open_seal=True
    )
    # Trained on earlier seasons only: the sealed draft is replayed with odds.
    assert run_backtest(drafts, season(model=True), config).drafts_used == 1
    for split in (
        Split(test_season=h.SEASON, by_hash=True, test_share=0.2),  # saw the same season
        Split(test_season="2026", by_hash=False, test_share=0.2),  # trained on 2025
        # fitted 2025 whole and most of 2026
        Split(test_season="2026", by_hash=True, test_share=0.2, earlier_train=True),
    ):
        data = replace(season(model=True), split=split)
        with pytest.raises(ValueError, match="never trained on their season"):
            run_backtest(drafts, data, config)
    # Routine runs keep their old rule: drafts the model trained on are left out.
    routine = replace(config, open_seal=False)
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)
    data = replace(
        season(model=True), split=Split(test_season="2026", by_hash=False, test_share=0.2)
    )
    report = run_backtest(drafts, data, routine)
    assert report.left_out["the pick model was trained on it"] == 1


def test_the_command_line_opens_the_seal_only_when_asked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus, projections, stats = write_inputs(tmp_path)
    base = [
        "backtest", "run", "--corpus", str(corpus), "--season", "2025",
        "--projections", str(projections), "--stats", str(stats),
        "--weeks", "2025-W34:2025-W36", "--seats", "1",
    ]  # fmt: skip
    assert cli.main(base) == 0
    assert "SEALED" not in capsys.readouterr().out
    # Every draft counts as sealed here, except the tune part's, which never is.
    monkeypatch.setattr(sealed, "SEAL_SHARE", 1.0)
    monkeypatch.setattr(sealed, "TUNE_SHARE", 0.0)
    assert cli.main([*base, "--open-seal"]) == 0
    out = capsys.readouterr().out
    assert "2 drafts replayed" in out
    assert "SEALED FINAL-TEST DRAFTS OPENED" in out
    with pytest.raises(SystemExit, match="seal"):
        cli.main([*base, "--open-seal", "--part", "test"])


def _passer_and_catcher() -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {"player_id": "qb", "stats": {"pts_std": 100.0, "pass_td": 10.0}},
            {"player_id": "wr", "stats": {"pts_std": 100.0, "rec": 50.0}},
        ]
    )


SIX_POINT_HALF_PPR = {**STANDARD, "pass_td": 6.0, "rec": 0.5}


def test_a_league_with_its_own_table_is_scored_by_it() -> None:
    rows = _passer_and_catcher()
    assert week_points(rows, ppr=1.0) == {"qb": 100.0, "wr": 150.0}
    own = league_scoring(1.0, 0.0, SIX_POINT_HALF_PPR)
    assert week_points(rows, ppr=1.0, scoring=own) == {"qb": 120.0, "wr": 125.0}
    assert points_by_player(rows, ppr=1.0, scoring=own) == {"qb": 120.0, "wr": 125.0}
    data = replace(season(), stats=rows, weekly=(rows,))
    assert data.actual(1.0, 0.0) == ({"qb": 100.0, "wr": 150.0},)
    assert data.actual(1.0, 0.0, SIX_POINT_HALF_PPR) == ({"qb": 120.0, "wr": 125.0},)
    # Without weekly stats, the season totals are scored the same way.
    totals = replace(season(), stats=rows)
    assert totals.actual(1.0, 0.0, SIX_POINT_HALF_PPR) == ({"qb": 120.0, "wr": 125.0},)


def test_a_replay_uses_the_league_table_for_advice_and_points() -> None:
    table = {**STANDARD, "rec": 1.0, "pass_td": 6.0}
    own = h.draft(draft_hash="own").model_copy(update={"scoring_table": table})
    plain = h.draft(draft_hash="plain")
    assert context_for(own).scoring.raw == table
    assert context_for(plain).scoring.raw == {}
    data = season()
    config = BacktestConfig(strategies=(ADVICE_NO_ODDS,), bootstrap=0, seats_per_draft=1)
    report = run_backtest([*h.adp_drafts(), own, plain], data, config)
    assert report.drafts_used == 2
    assert report.league_tables == 1
    assert run_module._scoring_key(1.0, 0.0, table) in data._baselines
    assert run_module._scoring_key(1.0, 0.0, table) in data._actual
    assert "1 of 2 drafts by their league's own points" in backtest_cli.format_report(report)
    alone = run_backtest([*h.adp_drafts(), plain], season(), config)
    assert alone.league_tables == 0
    assert "League scoring" not in backtest_cli.format_report(alone)


def test_only_a_few_league_scorings_are_kept_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_module, "MAX_SCORINGS", 2)
    data = season()
    tables = [{**STANDARD, "pass_td": float(n)} for n in (4, 5, 6)]
    first = data.baselines(1.0, 0.0, tables[0])
    assert data.baselines(1.0, 0.0, tables[0]) is first
    data.baselines(1.0, 0.0, tables[1])
    data.baselines(1.0, 0.0, tables[0])  # used again: now the newest
    data.baselines(1.0, 0.0, tables[2])
    kept = list(data._baselines)
    assert kept == [run_module._scoring_key(1.0, 0.0, t) for t in (tables[0], tables[2])]
    assert data.baselines(1.0, 0.0, tables[1]) == first  # rebuilt (no passing in these rows)


def test_projected_lineups_start_by_projection_and_count_what_happened() -> None:
    slots = {RosterSlot.QB: 1, RosterSlot.BENCH: 2}
    positions = {"a": QB, "b": QB, "c": QB}
    projected = {"a": 300.0, "b": 200.0, "c": 100.0}
    weeks = (
        {"a": 5.0, "b": 30.0, "c": 40.0},  # a starts (best projected), scores 5
        {"b": 12.0, "c": 50.0},  # a did not play: b starts
        {"c": -2.0},  # only c played: he starts, and his minus counts
    )
    assert team_points(slots, ["a", "b", "c"], positions, weeks, projected) == 15.0
    # Best ball would start the best each week instead.
    assert team_points(slots, ["a", "b", "c"], positions, weeks) == 90.0
    # A player with no projection still fills an open slot.
    assert team_points(slots, ["z"], {"z": QB}, ({"z": 7.0},), {}) == 7.0
    with pytest.raises(ValueError, match="lineups"):
        BacktestConfig(lineups="psychic")


def test_free_agents_fill_only_the_slots_nobody_on_the_roster_can() -> None:
    slots = {RosterSlot.K: 1, RosterSlot.DEF: 1, RosterSlot.BENCH: 1}
    positions = {"k1": K, "k2": K, "d1": DEF, "d2": DEF, "d3": DEF, "d4": DEF, "x": None}
    projected = {"k1": 100.0, "k2": 200.0, "d1": 150.0, "d2": 100.0, "d3": 120.0, "d4": 90.0}
    # d1 is on his bye. k2 is a better kicker on the wire, but k1 played, so k1 kicks.
    # d3 is held by another team; d2 is the best free defence by projection (d4 scored
    # more, which nobody knew).
    week = {"k1": 8.0, "k2": 20.0, "d2": 5.0, "d3": 2.0, "d4": 15.0, "x": 50.0}
    wire = WireWeeks.build((week,), positions, projected).with_taken(frozenset({"d3"}))
    assert wire.candidates(0, [RosterSlot.K, RosterSlot.DEF], {"k1", "d1"}) == ["k2", "d2"]
    roster = ["k1", "d1"]
    breakdown: dict[str, float] = {}
    assert team_points(slots, roster, positions, (week,), projected, wire, breakdown) == 13.0
    assert breakdown == {"K": 8.0, "DEF": 5.0, "wire:DEF": 1.0}
    breakdown = {}
    assert team_points(slots, roster, positions, (week,), projected, None, breakdown) == 8.0
    assert breakdown == {"K": 8.0, "empty:DEF": 1.0}
    # Best ball keeps its own lineup.
    breakdown = {}
    assert team_points(slots, roster, positions, (week,), None, None, breakdown) == 8.0
    assert breakdown == {"K": 8.0, "empty:DEF": 1.0}


def test_a_run_can_score_without_hindsight() -> None:
    from ontheclock.adapters.sleeper.projections import STAT_ROWS

    data = season()
    data.weekly = [
        STAT_ROWS.validate_python(
            [
                {"player_id": f"p{n}", "week": w, "stats": {"pts_std": h.actual(n) / 2}}
                for n in range(1, h.PLAYERS + 1)
            ]
        )
        for w in (1, 2)
    ]
    config = BacktestConfig(strategies=(ADP, ACTUAL), bootstrap=0)
    best = run_backtest([*h.adp_drafts(), h.draft()], data, config)
    plain = run_backtest([*h.adp_drafts(), h.draft()], data, replace(config, lineups="projected"))
    assert plain.scoring == "weekly, 2 weeks, lineups set by preseason projections"
    assert best.scoring == "weekly best ball, 2 weeks"
    for a, b in zip(best.seats, plain.seats, strict=True):
        assert b.points[ACTUAL] <= a.points[ACTUAL]
    # Free agents only fill what nobody on the roster could: never fewer points here,
    # where every player scores above 0.
    wire = run_backtest([*h.adp_drafts(), h.draft()], data, replace(config, lineups="wire"))
    assert wire.scoring.endswith("empty slots from free agents")
    for a, b in zip(plain.seats, wire.seats, strict=True):
        assert b.points[ACTUAL] >= a.points[ACTUAL]
