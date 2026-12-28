"""Small, fast builders for the pick-prediction tests.

Everything here is tiny on purpose (8 teams, 10 rounds, a few dozen drafts) so that
fitting and simulating in tests takes well under the per-test timeout.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from functools import cache, partial
from pathlib import Path

import numpy as np
import pytest

from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction import cli as prediction_cli
from ontheclock.prediction import history_check as history_check_module
from ontheclock.prediction import pipeline as pipeline_module
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, spec_for, universe_for
from ontheclock.prediction.evaluate import EvalConfig
from ontheclock.prediction.features import FEATURE_NAMES, N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, save_model
from ontheclock.prediction.pipeline import PipelineConfig, PipelineResult, run_pipeline
from ontheclock.prediction.state import DraftSpec
from ontheclock.prediction.synthetic import LINEUP, SyntheticWorld, generate_drafts, make_world
from ontheclock.prediction.training import Examples, Prepared, build_examples
from ontheclock.prediction.universe import Universe

TEAMS = 8
ROUNDS = 10
SMALL_DATASET = DatasetConfig(min_adp_drafts=3)
FAST_PIPELINE = PipelineConfig(
    dataset=SMALL_DATASET,
    choice_set=40,
    archetype_ks=(2,),
    em_max_iter=3,
    baseline_picks=80,
    eval=EvalConfig(sim_runs=60),
    # Scoring held-out drafts was two thirds of a run. A test that counts the scored drafts
    # asks for :data:`EVERY_DRAFT`.
    max_eval_drafts=6,
    # One style per manager for the whole draft: the tests of switching autopick fit
    # their own drafts, where managers do walk away.
    switching=False,
)

EVERY_DRAFT = PipelineConfig().max_eval_drafts
POSITION_CYCLE = (Position.RB, Position.WR, Position.QB, Position.TE, Position.K, Position.DEF)


def make_universe(size: int = 60, *, spacing: float = 1.0, sd: float = 3.0) -> Universe:
    """Players ``p000..`` with ADP 1, 2, 3, ... (times ``spacing``) and positions cycling
    RB, WR, QB, TE, K, DEF."""
    return Universe.build(
        [f"p{i:03d}" for i in range(size)],
        [f"Player {i}" for i in range(size)],
        [POSITION_CYCLE[i % len(POSITION_CYCLE)] for i in range(size)],
        [(i + 1) * spacing for i in range(size)],
        [sd] * size,
    )


def make_spec(teams: int = 4, rounds: int = 6, **kwargs: object) -> DraftSpec:
    return DraftSpec.build(teams=teams, rounds=rounds, roster_slots=LINEUP, **kwargs)  # type: ignore[arg-type]


def make_draft(
    players: Sequence[tuple[str, Position | None]],
    *,
    teams: int = 4,
    rounds: int = 2,
    draft_hash: str = "d0",
    season: str = "2026",
    draft_type: DraftType = DraftType.SNAKE,
    league_kind: LeagueKind = LeagueKind.REDRAFT,
    keepers: frozenset[int] = frozenset(),
    roster_slots: dict[RosterSlot, int] | None = None,
    ppr: float = 1.0,
    start_week: str | None = None,
    position_limits: dict[Position, int] | None = None,
) -> CorpusDraft:
    """A draft whose pick ``n`` takes ``players[n - 1]`` (snake order by default)."""
    picks = []
    for n, (player_id, position) in enumerate(players, start=1):
        # Auctions have no pick order; any valid team per pick will do for tests.
        order_type = DraftType.LINEAR if draft_type is DraftType.AUCTION else draft_type
        place = position_of_pick(n, teams=teams, draft_type=order_type)
        picks.append(
            CorpusPick(
                pick_no=n,
                round=place.round,
                team=place.slot,
                player_id=player_id,
                name=player_id,
                position=position,
                is_keeper=n in keepers,
            )
        )
    return CorpusDraft(
        platform="test",
        draft_hash=draft_hash,
        league_hash=None if league_kind is LeagueKind.MOCK else f"league-{draft_hash}",
        season=season,
        start_week=start_week,
        draft_type=draft_type,
        league_kind=league_kind,
        teams=teams,
        rounds=rounds,
        ppr=ppr,
        roster_slots=roster_slots or LINEUP,
        position_limits=position_limits,
        team_managers={slot: f"mgr{slot}" for slot in range(1, teams + 1)},
        picks=tuple(picks),
    )


@contextmanager
def quick_command_fits() -> Iterator[None]:
    """Inside, ``predict train`` fits its baseline on as few picks as :data:`FAST_PIPELINE`
    does (these settings have no flag, and at their full size they were a third of a run)."""
    quick = partial(
        PipelineConfig,
        baseline_picks=FAST_PIPELINE.baseline_picks,
        baseline_sim_drafts=4,
        choice_set=FAST_PIPELINE.choice_set,
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(prediction_cli, "PipelineConfig", quick)
        yield


@cache
def small_world() -> SyntheticWorld:
    return make_world(managers=80, seed=3)


@cache
def small_drafts(count: int = 36, seed: int = 5) -> tuple[CorpusDraft, ...]:
    """Synthetic 8-team, 10-round drafts over the 2025 and 2026 seasons."""
    return tuple(
        generate_drafts(
            small_world(),
            drafts=count,
            seasons=(2025, 2026),
            teams=TEAMS,
            rounds=ROUNDS,
            seed=seed,
        )
    )


@cache
def small_prepared(count: int = 36, seed: int = 5) -> tuple[Prepared, ...]:
    """The second half of :func:`small_drafts`, with ADP from the first half."""
    drafts = small_drafts(count, seed)
    half = count // 2
    book = AdpBook.build(drafts[:half], SMALL_DATASET)
    out = []
    for draft in drafts[half:]:
        table = book.table_for(draft)
        assert table is not None
        out.append((draft, universe_for(draft, table), spec_for(draft)))
    return tuple(out)


@cache
def small_examples(count: int = 36, seed: int = 5, choice_set: int = 40) -> Examples:
    return build_examples(small_prepared(count, seed), choice_set=choice_set)


@contextmanager
def nothing_sealed() -> Iterator[None]:
    """Inside, training and the history check take no draft for sealed. For tests that
    count their made-up drafts one by one or compare runs with the shared models; what
    the seal does has tests of its own, which run outside this."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pipeline_module, "is_sealed", lambda _draft: False)
        patch.setattr(history_check_module, "is_sealed", lambda _draft: False)
        yield


@cache
def fast_pipeline() -> PipelineResult:
    """The whole training pipeline on :func:`small_drafts`, with settings small enough
    for tests (a few seconds). Cached: every test module shares the one run.

    The seal takes none of these drafts: they are made up, there are only 36 of them,
    and the tests that share the models were written around all of them. What the seal
    does to a run has tests of its own (test_prediction_pipeline.py)."""
    with nothing_sealed():
        return run_pipeline(
            lambda: small_drafts(), replace(FAST_PIPELINE, max_eval_drafts=EVERY_DRAFT)
        )


# ---------------------------------------------------- hand-made tables and models


def make_table(size: int = 40, key: str = "2027/std") -> AdpTable:
    """Players ``p000..`` with ADP 1, 2, 3, ... and positions cycling RB WR QB TE K DEF."""
    return AdpTable(
        key=key,
        drafts=50,
        entries=tuple(
            AdpEntry(
                player_id=f"p{i:03d}",
                name=f"Player {i}",
                position=POSITION_CYCLE[i % len(POSITION_CYCLE)],
                adp=float(i + 1),
                sd=3.0,
                drafted_share=1.0,
            )
            for i in range(size)
        ),
    )


def position_of(player_id: str) -> Position | None:
    if not player_id.startswith("p"):
        return Position.WR
    return POSITION_CYCLE[int(player_id[1:]) % len(POSITION_CYCLE)]


def follower(strength: float) -> LogitMixture:
    """Takes the best player left (by ADP rank), more surely the higher ``strength``."""
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("log_rank")] = -strength
    return LogitMixture.single(Weights.from_vector(theta), name=f"follower{strength}")


def best_or_worst() -> LogitMixture:
    best, worst = follower(8.0).components[0], follower(-8.0).components[0]
    return LogitMixture(components=[best, worst], log_prior=np.log([0.5, 0.5]), name="two")


# ------------------------------------------ a models folder for the Sleeper fixtures


def write_sleeper_models(folder: Path) -> Path:
    """What ``predict train --out`` writes, small: a model with one style and an
    autopick style, and a 2027 ADP table that knows the Sleeper fixtures' players (ids
    4984, 5000, 5001, ...)."""
    ids = ["4984", *[str(5000 + i) for i in range(300)]]
    table = AdpTable(
        key="2027/ppr-sf",
        drafts=40,
        entries=tuple(
            AdpEntry(
                player_id=pid,
                name=f"Player {pid}",
                position=POSITION_CYCLE[i % len(POSITION_CYCLE)],
                adp=float(i + 1),
                sd=4.0,
                drafted_share=1.0,
            )
            for i, pid in enumerate(ids)
        ),
    )
    folder.mkdir(parents=True)
    (folder / "adp.json").write_text(json.dumps(AdpBook({table.key: table}).to_dict()))
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("log_rank")] = -2.0  # prefers the best player left
    style = Weights.from_vector(theta)
    sharp = Weights.from_vector(theta * 4)
    model = LogitMixture(
        components=[style], log_prior=np.log([0.6, 0.4]), autopick=sharp, name="archetypes"
    )
    save_model(model, folder / "archetypes.json")
    return folder


def add_adp_season(models_dir: Path, key: str) -> None:
    """Give the saved ADP book a table for another season (same players)."""
    book = AdpBook.from_dict(json.loads((models_dir / "adp.json").read_text()))
    (table,) = [t for k, t in book.tables.items() if k == "2027/ppr-sf"]
    book.tables[key] = table.model_copy(update={"key": key})
    (models_dir / "adp.json").write_text(json.dumps(book.to_dict()))
