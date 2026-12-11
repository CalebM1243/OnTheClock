"""Small, fast builders for the pick-prediction tests.

Everything here is tiny on purpose (8 teams, 10 rounds, a few dozen drafts) so that
fitting and simulating in tests takes well under the per-test timeout.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import cache

from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, spec_for, universe_for
from ontheclock.prediction.state import DraftSpec
from ontheclock.prediction.synthetic import LINEUP, SyntheticWorld, generate_drafts, make_world
from ontheclock.prediction.training import Examples, Prepared, build_examples
from ontheclock.prediction.universe import Universe

TEAMS = 8
ROUNDS = 10
SMALL_DATASET = DatasetConfig(min_adp_drafts=3)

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
    start_month: str | None = None,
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
        start_month=start_month,
        draft_type=draft_type,
        league_kind=league_kind,
        teams=teams,
        rounds=rounds,
        ppr=ppr,
        roster_slots=roster_slots or LINEUP,
        team_managers={slot: f"mgr{slot}" for slot in range(1, teams + 1)},
        picks=tuple(picks),
    )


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
