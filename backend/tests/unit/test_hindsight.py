"""The best team you could have drafted (#2149): made-up drafts small enough to try
every team, the draft's order, and the route."""

from __future__ import annotations

import itertools
import math
import time
import tracemalloc
from pathlib import Path

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.rewind import RewindRefusedError
from ontheclock.backtest.run import SeasonData
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.rewind.hindsight import Hindsight, best_team, refusal
from tests import backtest_helpers as h
from tests.conftest import FakeSleeperAPI
from tests.unit.test_backtest import _weekly, season
from tests.unit.test_rewind_api import (  # noqa: F401  (fixtures)
    ROUTE,
    _api,
    _inline,
    _no_seal,
    packed,
    sleeper_draft,
    stats_api,
)

SMALL = {RosterSlot.QB: 1, RosterSlot.RB: 1, RosterSlot.WR: 1}


@pytest.fixture(scope="module")
def data() -> SeasonData:
    made = season()
    made.weekly = _weekly(17)
    return made


def _check(out: Hindsight, draft: object) -> None:
    """The team could have been had in pick order, and beats or equals the real one."""
    picks = draft.picks  # type: ignore[attr-defined]
    chosen = [p.best.player_id for p in out.picks]
    assert len(chosen) == len(set(chosen))
    others = {p.player_id: (0 if p.is_keeper else p.pick_no) for p in picks if p.team != out.seat}
    for pick in out.picks:
        if pick.kept:
            assert pick.best.player_id == pick.real.player_id
        else:
            assert others.get(pick.best.player_id, 10_000) > pick.pick_no
    assert out.points >= out.real_points


@pytest.mark.parametrize("seat", [1, 2, 3, 4])
def test_the_answer_is_within_a_hundredth_of_every_team_tried(data: SeasonData, seat: int) -> None:
    draft = h.draft(rounds=3, roster=SMALL)
    out = best_team(draft, seat, data)
    _check(out, draft)
    weeks = data.actual(draft.ppr, draft.te_premium, draft.scoring_table)
    positions = {p: one.position for p, one in data.players().items()}
    # Every team of three that could be had: nobody someone else took before the pick.
    mine = [p for p in draft.picks if p.team == seat]
    gone = {p.player_id: p.pick_no for p in draft.picks}
    there = sorted(positions, key=lambda p: -sum(w.get(p, 0.0) for w in weeks))[:24]
    from ontheclock.backtest.scoring import team_points

    best = 0.0
    for team in itertools.permutations(there, len(mine)):
        if all(gone.get(p, 10_000) >= turn.pick_no for p, turn in zip(team, mine, strict=True)):
            best = max(best, team_points(draft.roster_slots, team, positions, weeks))
    # The exhaustive search ignores stand-ins, so it can only be higher than what was
    # really there.
    assert out.points >= 0.99 * best


@pytest.mark.parametrize(
    "roster",
    [
        {RosterSlot.QB: 1, RosterSlot.SUPER_FLEX: 1, RosterSlot.RB: 2, RosterSlot.WR: 2},
        {RosterSlot.QB: 1, RosterSlot.TE: 2, RosterSlot.RB: 1, RosterSlot.FLEX: 2},
        {RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.WR: 2, RosterSlot.BENCH: 2},
    ],
    ids=["superflex", "two tight ends", "no kicker"],
)
def test_lineups_of_every_shape(data: SeasonData, roster: dict[RosterSlot, int]) -> None:
    draft = h.draft(roster=roster)
    out = best_team(draft, 2, data)
    _check(out, draft)
    assert out.points > out.real_points
    assert (out.teams, out.rounds, len(out.picks)) == (h.TEAMS, h.ROUNDS, h.ROUNDS)


def test_kept_players_keep_their_pick(data: SeasonData) -> None:
    draft = h.draft(keepers=frozenset({1, 2}), league_kind=LeagueKind.KEEPER)
    out = best_team(draft, 2, data)
    _check(out, draft)
    assert next(p.kept for p in out.picks) is True
    kept = {p.player_id for p in draft.picks if p.is_keeper}
    assert not kept & {p.best.player_id for p in out.picks if not p.kept}


def test_traded_picks_are_whoever_made_them(data: SeasonData) -> None:
    # Team 2 has both of team 3's first two picks as well as its own.
    draft = h.draft(team_of={3: 2, 6: 2})
    out = best_team(draft, 2, data)
    _check(out, draft)
    assert len(out.picks) == h.ROUNDS + 2


def test_a_set_that_breaks_the_order_is_never_given(data: SeasonData) -> None:
    for seat in range(1, h.TEAMS + 1):
        draft = h.draft()
        _check(best_team(draft, seat, data, search_s=0.0), draft)


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"draft_type": DraftType.AUCTION}, "not auctions"),
        ({"league_kind": LeagueKind.DYNASTY}, "redraft and keeper"),
        ({"season": "2024"}, "2025 and 2026 drafts only"),
        ({"week": "2025-W40"}, "before the season"),
        ({"week": None}, "before the season"),
        ({"roster": {RosterSlot.QB: 1, RosterSlot.LB: 1}}, "defensive"),
    ],
)
def test_what_there_is_no_answer_for(change: dict[str, object], words: str) -> None:
    said = refusal(h.draft(**change), 1)  # type: ignore[arg-type]
    assert said is not None
    assert words in said


def test_a_season_still_running_waits(data: SeasonData) -> None:
    running = SeasonData(**{**data.__dict__, "weekly": _weekly(9)})
    with pytest.raises(RewindRefusedError, match="last week"):
        best_team(h.draft(), 1, running)


def big_league() -> tuple[CorpusDraft, SeasonData]:
    """Fourteen teams, sixteen rounds, 320 made-up players with good and bad weeks."""
    cycle = [Position.RB, Position.WR, Position.QB, Position.WR, Position.RB, Position.TE]
    cycle += [Position.WR, Position.RB, Position.K, Position.DEF]
    position = {f"b{n}": cycle[n % len(cycle)] for n in range(320)}
    points = {f"b{n}": 320.0 - n * 0.9 for n in range(320)}
    rows = STAT_ROWS.validate_python(
        [
            {
                "player_id": p,
                "player": {"first_name": "Big", "last_name": p, "position": position[p].value},
                "stats": {"pts_std": points[p], "rec": 0.0},
                "season": h.SEASON,
            }
            for p in position
        ]
    )
    weekly = [
        STAT_ROWS.validate_python(
            [
                {
                    "player_id": p,
                    "week": week,
                    "stats": {"pts_std": points[p] / 17 * (1 + 0.8 * math.sin(n * week))},
                }
                for n, p in enumerate(position)
            ]
        )
        for week in range(1, 18)
    ]
    teams, rounds = 14, 16
    picks = [
        CorpusPick(
            pick_no=k,
            round=position_of_pick(k, teams=teams, draft_type=DraftType.SNAKE).round,
            team=position_of_pick(k, teams=teams, draft_type=DraftType.SNAKE).slot,
            player_id=f"b{k - 1}",
            position=position[f"b{k - 1}"],
        )
        for k in range(1, teams * rounds + 1)
    ]
    roster = {
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.WR: 2,
        RosterSlot.TE: 1,
        RosterSlot.FLEX: 2,
        RosterSlot.K: 1,
        RosterSlot.DEF: 1,
        RosterSlot.BENCH: 6,
    }
    draft = h.draft(teams=teams, rounds=rounds, roster=roster, order=list(range(1, 61))).model_copy(
        update={"picks": tuple(picks)}
    )
    earlier = [
        draft.model_copy(update={"draft_hash": f"e{i}", "start_week": "2025-W33"})
        for i in range(32)
    ]
    book = AdpBook.build(earlier, DatasetConfig(min_adp_drafts=30))
    made = SeasonData(
        season=h.SEASON, projections=rows, stats=rows, book=book, team_range=(2, 20), weekly=weekly
    )
    return draft, made


@pytest.mark.timeout(90)  # two whole searches, one with memory traced: past 30 s on a busy runner
def test_fourteen_teams_and_sixteen_rounds_in_the_time_and_memory_it_has() -> None:
    draft, made = big_league()
    made.players()
    tracemalloc.start()
    out = best_team(draft, 3, made)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 50 * 1024 * 1024
    assert len(out.picks) == 16
    _check(out, draft)
    # Timed without tracing, which makes the search several times slower: the worker's
    # limit is 40 s and the server traces nothing.
    started = time.monotonic()
    best_team(draft, 3, made)
    took = time.monotonic() - started
    assert took < 25
    print(f"untraced: {took:.1f}s", out.points, out.real_points)


def test_the_route(
    fake_sleeper: FakeSleeperAPI,
    stats_api: dict[str, int],  # noqa: F811
    tmp_path: Path,
) -> None:
    sleeper_draft(fake_sleeper)
    packed(tmp_path)
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        answer = api.get(f"{ROUTE}/hindsight", params={"user": "caleb_test"})
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["seat"] == 2
        assert body["points"] >= body["realPoints"]
        assert len(body["picks"]) == h.ROUNDS
        assert api.get(f"{ROUTE}/hindsight", params={"user": "caleb_test"}).json() == body
        assert api.get(f"{ROUTE}/hindsight").status_code == 422
        # The season still being played: after its last week only.
        fake_sleeper.responses["/state/nfl"] = {
            "season": "2025", "season_type": "regular", "week": 9
        }  # fmt: skip
        early = api.get(f"{ROUTE}/hindsight", params={"user": "caleb_test"})
        assert early.status_code == 422
        assert "last week" in early.json()["detail"]
