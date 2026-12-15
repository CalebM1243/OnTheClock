"""Turning real drafts into training examples, and fitting the models.

:func:`replay` walks a finished draft pick by pick with a single-run
:class:`~ontheclock.prediction.state.BatchState`, which is the same state the simulator
uses, so training sees exactly the features a live prediction will.

A training example is one real pick: the features of the top ``choice_set`` available
players by ADP and which one was taken. Picks of players outside that set (rare, deep
reaches) and keeper picks are not examples, but still update the rosters. Fitting on a
truncated choice set is the conditional likelihood given that the pick fell inside it,
which estimates the same weights as the full softmax does.

The multinomial logit is fitted by Newton's method on the exact log-likelihood, gradient
and Hessian, with a small L2 penalty: the loss is convex, so a handful of steps reach
the optimum. Several components (archetypes) are fitted in one pass over the data so the
features are only read once per step. Every fit has an iteration cap.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.linalg import LinAlgError
from numpy.typing import NDArray
from scipy.linalg import cho_factor, cho_solve
from scipy.sparse import csc_matrix
from threadpoolctl import threadpool_limits

from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.features import (
    ALT_BLOCK,
    FA,
    FG,
    FR,
    FT,
    FX,
    GROUP_BLOCK,
    N_FEATURES,
    RANK_BLOCK,
    SLOPE_BLOCK,
    STAGE_COLUMNS,
    Weights,
    alt_features_by_feature,
    alt_raw,
    alt_weights_by_group,
    cross_state,
    group_feature_index,
    group_features,
    rank_features,
)
from ontheclock.prediction.models import MAX_SURPRISE, AdpNoiseModel
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.universe import G, Universe, group_of

log = logging.getLogger(__name__)

Array = NDArray[np.float64]
F32 = NDArray[np.float32]
Prepared = tuple[CorpusDraft, Universe, DraftSpec]


@dataclass(frozen=True)
class ReplayStep:
    pick: CorpusPick
    team: int
    chosen: int
    """Universe index of the player taken, or -1 if outside the universe."""
    state: BatchState
    """State *before* the pick (do not modify; it is advanced after the step)."""

    def advance(self, state: BatchState) -> None:
        """Apply this pick to ``state``. A keeper is on the roster from the start (see
        :func:`replay`), so its slot changes nothing."""
        if not self.pick.is_keeper:
            state.apply(self.team, self.chosen, group_of(self.pick.position))

    def state_after(self) -> BatchState:
        """A copy of the state with this pick applied."""
        after = self.state.copy()
        self.advance(after)
        return after


def replay(draft: CorpusDraft, universe: Universe, spec: DraftSpec) -> Iterator[ReplayStep]:
    """Yield every pick of ``draft`` with the state before it, then apply it.

    Kept players are known before the first pick: nobody can draft them and their team
    plans around them. So every keeper is off the board and on its team's roster from
    the start, and the keeper's own slot is yielded (``chosen`` is -1) but changes
    nothing."""
    state = BatchState(spec, universe.size)
    picks = [pick for pick in draft.picks if pick.pick_no <= spec.total_picks]
    for pick in picks:
        if pick.is_keeper:
            state.seed_roster(
                pick.team - 1, universe.index.get(pick.player_id, -1), group_of(pick.position)
            )
    for pick in picks:
        team = pick.team - 1
        chosen = universe.index.get(pick.player_id, -1)
        if chosen >= 0 and not state.available[0, chosen]:
            chosen = -1  # kept, or drafted twice in the source data; treat as unknown
        step = ReplayStep(pick=pick, team=team, chosen=chosen, state=state)
        yield step
        step.advance(state)


@dataclass
class Examples:
    """Training picks. ``C`` is the choice-set size; alternatives are in ADP order, so
    alternative ``c`` has rank ``c + 1`` among the players the team may take."""

    value: F32
    """(N, C) see :class:`~ontheclock.prediction.features.AltRaw`."""
    rounds: F32
    rel_spread: F32
    group: NDArray[np.int8]
    """(N, C) position group of each alternative."""
    n_alts: NDArray[np.int64]
    """(N,) how many alternatives are real (the rest is padding)."""
    xg: F32
    """(N, G, FG) group features of the picking team."""
    y: NDArray[np.int64]
    """(N,) index of the chosen alternative within the choice set."""
    unit: NDArray[np.int64]
    """(N,) which (draft, team) the pick belongs to, for archetype fitting. A unit's
    picks are in pick order."""
    n_units: int
    account_known: NDArray[np.bool_] | None = None
    """(N,) False where the platform recorded no account for the pick (``None``: every
    pick has one, or the source doesn't say)."""
    unit_draft: NDArray[np.int64] | None = None
    """(n_units,) which draft each unit sat in (any numbering; ``None``: not known).
    Managers in one room are not independent, so intervals resample whole drafts."""
    unit_empty: NDArray[np.bool_] | None = None
    """(n_units,) True where no account held the unit's seat (``None``: not known)."""

    def __post_init__(self) -> None:
        n, c = self.value.shape
        shapes_ok = (
            self.rounds.shape == (n, c)
            and self.rel_spread.shape == (n, c)
            and self.group.shape == (n, c)
            and self.n_alts.shape == (n,)
            and self.xg.shape == (n, G, FG)
            and self.y.shape == (n,)
            and self.unit.shape == (n,)
        )
        if self.account_known is not None and self.account_known.shape != (n,):
            shapes_ok = False
        if self.unit_draft is not None and self.unit_draft.shape != (self.n_units,):
            shapes_ok = False
        if self.unit_empty is not None and self.unit_empty.shape != (self.n_units,):
            shapes_ok = False
        if not shapes_ok:
            raise ValueError("example arrays have inconsistent shapes")
        if n and (np.any(self.y < 0) or np.any(self.y >= self.n_alts)):
            raise ValueError("chosen alternative outside the choice set")

    @property
    def n(self) -> int:
        return int(self.y.shape[0])

    @property
    def choice_set(self) -> int:
        return int(self.value.shape[1])

    def valid(self, rows: slice | None = None) -> NDArray[np.bool_]:
        """(n, C) False for padding."""
        n_alts = self.n_alts if rows is None else self.n_alts[rows]
        return np.asarray(np.arange(self.choice_set)[None, :] < n_alts[:, None])

    def chosen_group(self) -> NDArray[np.int64]:
        """(N,) position group of the player taken."""
        return self.group[np.arange(self.n), self.y].astype(np.int64)

    def subset(self, rows: NDArray[np.bool_]) -> Examples:
        units, inverse = np.unique(self.unit[rows], return_inverse=True)
        return Examples(
            value=self.value[rows],
            rounds=self.rounds[rows],
            rel_spread=self.rel_spread[rows],
            group=self.group[rows],
            n_alts=self.n_alts[rows],
            xg=self.xg[rows],
            y=self.y[rows],
            unit=inverse.astype(np.int64),
            n_units=len(units),
            account_known=None if self.account_known is None else self.account_known[rows],
            unit_draft=None if self.unit_draft is None else self.unit_draft[units],
            unit_empty=None if self.unit_empty is None else self.unit_empty[units],
        )


def _padded(values: NDArray[Any], size: int, dtype: Any) -> NDArray[Any]:
    """``values`` at the front of a zero array of ``size``."""
    out = np.zeros(size, dtype=dtype)
    out[: values.shape[0]] = values
    return out


def build_examples(
    drafts: Iterable[Prepared],
    *,
    choice_set: int = 150,
    max_examples: int = 200_000,
) -> Examples:
    """Training examples from replayed drafts.

    Stops taking new drafts once ``max_examples`` picks are collected; a draft that has
    been started is always finished, so every (draft, team) unit is complete.
    """
    if choice_set < 2:
        raise ValueError("choice_set must be >= 2")
    if max_examples < 1:
        raise ValueError("max_examples must be >= 1")
    c = choice_set
    value_l: list[F32] = []
    rounds_l: list[F32] = []
    rel_l: list[F32] = []
    grp_l: list[NDArray[np.int8]] = []
    xg_l: list[F32] = []
    n_alts_l: list[int] = []
    y_l: list[int] = []
    unit_l: list[int] = []
    known_l: list[bool] = []
    draft_ends: list[int] = []
    empty_l: list[int] = []
    unit_base = 0
    skipped = 0
    for draft, universe, spec in drafts:
        if len(y_l) >= max_examples:
            break
        for step in replay(draft, universe, spec):
            if step.pick.is_keeper:
                continue
            alts = np.flatnonzero(step.state.open_to(step.team, universe.group)[0])[:c]
            if step.chosen < 0 or alts.size < 2:
                skipped += 1
                continue
            where = int(np.searchsorted(alts, step.chosen))
            if where >= alts.size or alts[where] != step.chosen:
                skipped += 1
                continue
            raw = alt_raw(universe, spec, step.pick.pick_no)
            k = alts.size
            value_l.append(_padded(raw.value[alts], c, np.float32))
            rounds_l.append(_padded(raw.rounds[alts], c, np.float32))
            rel_l.append(_padded(raw.rel_spread[alts], c, np.float32))
            grp_l.append(_padded(universe.group[alts], c, np.int8))
            xg_l.append(
                group_features(step.state, step.team, step.pick.pick_no, universe.group)[0].astype(
                    np.float32
                )
            )
            n_alts_l.append(k)
            y_l.append(where)
            unit_l.append(unit_base + step.team)
            known_l.append(step.pick.picked_by_known)
        empty_l.extend(
            unit_base + team
            for team in range(spec.teams)
            if draft.team_managers.get(team + 1) is None
        )
        unit_base += spec.teams
        draft_ends.append(unit_base)
    if not y_l:
        raise ValueError("no usable training picks")
    log.info("built %d examples (%d picks skipped)", len(y_l), skipped)
    used, inverse = np.unique(np.asarray(unit_l, dtype=np.int64), return_inverse=True)
    return Examples(
        value=np.stack(value_l),
        rounds=np.stack(rounds_l),
        rel_spread=np.stack(rel_l),
        group=np.stack(grp_l),
        n_alts=np.asarray(n_alts_l, dtype=np.int64),
        xg=np.stack(xg_l),
        y=np.asarray(y_l, dtype=np.int64),
        unit=inverse.astype(np.int64),
        n_units=len(used),
        account_known=np.asarray(known_l, dtype=bool),
        # Unit ids run draft after draft: the draft is the first whose end is past it.
        unit_draft=np.searchsorted(np.asarray(draft_ends, dtype=np.int64), used, side="right"),
        unit_empty=np.isin(used, np.asarray(empty_l, dtype=np.int64)),
    )


# ------------------------------------------------------------------ logit fitting

BLAS_THREADS = 1
"""Fitting runs its matrix products on one thread. The products are many and small, so
extra BLAS threads add nothing, and on machines with fewer real cores than they report
(containers, CI) the threads fight each other and fitting gets several times slower."""

_TARGET_CHUNK_CELLS = 200_000
"""Rows per pass are sized so rows x alternatives x components stays near this: small
enough that a pass's working arrays stay in the processor's cache."""


def _chunk_rows(ex: Examples, k: int) -> int:
    return max(16, _TARGET_CHUNK_CELLS // (ex.choice_set * max(k, 1)))


_MIN_LOG_RATIO = np.float32(-80.0)
"""Probabilities below e^-80 of the best alternative's are treated as e^-80: anything
smaller would be a float32 denormal, which is extremely slow to compute with."""
_NEGLIGIBLE = np.float32(1e-20)
"""Relative probabilities below this are set to exactly 0, so that their products with
small weights and features can't turn into denormals either. (Padding, whose utility
is ``-inf``, ends up here too.)"""


FE = FA + FT + FX
"""A cell's own columns in the fits: its alt features, then its three raw value numbers
times the draft's progress, then the same three times each state feature of its
position (the order of a slope block after the per-position part)."""
_PROGRESS_COLUMN = group_feature_index("progress", 0)


@dataclass(frozen=True)
class _Chunk:
    """A block of picks laid out for the fits: everything that does not depend on the
    weights. A **cell** is one alternative of one pick. The cells' own features are
    stored **sorted by position group** (``order`` says which cell each sorted place
    holds), so that each group's cells are one slice: a group has its own weights for
    them (see :func:`~ontheclock.prediction.features.alt_weights_by_group`)."""

    n: int
    ext_t: F32
    """(FE, n*C) the own features of every cell, one row per feature, sorted."""
    order: NDArray[np.intp]
    """(n*C,) the cell (in row order) at each sorted place."""
    bounds: NDArray[np.intp]
    """(G + 1,) group ``g``'s cells are sorted places ``bounds[g]:bounds[g + 1]``."""
    xg: F32
    """(n*G, FG) per pick and position group."""
    cell_group: NDArray[np.int32]
    """(n*C,) which row of ``xg`` each cell (in row order) reads: ``pick * G + group``."""
    padding: NDArray[np.intp]
    """Cells (in row order) that are not real alternatives."""
    y: NDArray[np.intp]
    """(n,) which alternative of each pick was taken."""
    chosen: NDArray[np.intp]
    """(n,) the cell (in row order) of that alternative."""

    def ext(self) -> F32:
        """(n*C, FE) the own features again, one row per sorted cell (a copy)."""
        return np.ascontiguousarray(self.ext_t.T)

    def group_slices(self) -> list[slice]:
        return [slice(int(self.bounds[g]), int(self.bounds[g + 1])) for g in range(G)]


def _chunks(ex: Examples, k: int) -> Iterator[tuple[slice, _Chunk]]:
    c = ex.choice_set
    step = _chunk_rows(ex, k)
    for start in range(0, ex.n, step):
        sl = slice(start, min(start + step, ex.n))
        n = sl.stop - sl.start
        rows = np.arange(n, dtype=np.int32)
        y = ex.y[sl].astype(np.intp)
        group = ex.group[sl].reshape(n * c)
        order = np.argsort(group, kind="stable")
        ext_t = np.empty((FE, n * c), dtype=np.float32)
        ext_t[:FA] = alt_features_by_feature(
            ex.value[sl].reshape(n * c)[order],
            ex.rounds[sl].reshape(n * c)[order],
            ex.rel_spread[sl].reshape(n * c)[order],
        )
        progress = np.repeat(ex.xg[sl, 0, _PROGRESS_COLUMN], c)[order]
        stage = ext_t[list(STAGE_COLUMNS)]  # (FT, cells) the three raw value numbers
        np.multiply(stage, progress[None, :], out=ext_t[FA : FA + FT])
        cell_group = (rows[:, None] * np.int32(G) + ex.group[sl]).reshape(n * c)
        # (states, cells): each cell's position's state at its pick.
        state = cross_state(ex.xg[sl]).reshape(n * G, -1)[cell_group[order]].T
        states = state.shape[0]
        np.multiply(
            stage[:, None, :], state[None, :, :], out=ext_t[FA + FT :].reshape(FT, states, n * c)
        )
        yield (
            sl,
            _Chunk(
                n=n,
                ext_t=ext_t,
                order=order,
                bounds=np.searchsorted(group[order], np.arange(G + 1)),
                xg=np.ascontiguousarray(ex.xg[sl].reshape(n * G, FG)),
                cell_group=cell_group,
                padding=np.flatnonzero(~ex.valid(sl).reshape(n * c)),
                y=y,
                chosen=rows.astype(np.intp) * c + y,
            ),
        )


@dataclass(frozen=True)
class _Theta:
    """K weight vectors, split into the blocks a pass uses, in float32."""

    ext: F32
    """(K, G, FE) the weights of a cell's own features, for a cell of each group."""
    group: F32
    rank_utility: F32
    """(K, C) the rank block's part of every alternative's utility."""

    @classmethod
    def of(cls, theta: NDArray[np.floating[Any]], rank_table: F32) -> _Theta:
        t = theta.astype(np.float32)
        slope = t[:, SLOPE_BLOCK]
        ext = np.empty((t.shape[0], G, FE), dtype=np.float32)
        # The stage and state weights multiply columns of their own, so none is folded
        # in here.
        ext[:, :, :FA] = alt_weights_by_group(t[:, ALT_BLOCK], slope, 0.0)
        ext[:, :, FA:] = slope[:, None, G * FA :]
        return cls(ext, np.ascontiguousarray(t[:, GROUP_BLOCK]), t[:, RANK_BLOCK] @ rank_table.T)

    @property
    def k(self) -> int:
        return int(self.ext.shape[0])


def _rank_table(c: int) -> F32:
    return rank_features(np.arange(1, c + 1)).astype(np.float32)


def _utilities(chunk: _Chunk, theta: _Theta) -> F32:
    """Utilities (K, n, C) under K weight vectors, ``-inf`` for padding."""
    own = np.empty((theta.k, chunk.order.shape[0]), dtype=np.float32)
    for g, cells in enumerate(chunk.group_slices()):
        own[:, cells] = theta.ext[:, g] @ chunk.ext_t[:, cells]
    u = np.empty_like(own)
    u[:, chunk.order] = own
    u += np.take(theta.group @ chunk.xg.T, chunk.cell_group, axis=1)
    u[:, chunk.padding] = -np.inf
    u3 = u.reshape(theta.k, chunk.n, -1)
    u3 += theta.rank_utility[:, None, :]
    return np.asarray(u3)


def _relative(u: F32) -> tuple[F32, F32, F32]:
    """From utilities (K, n, C): each alternative's probability relative to the pick's
    best (exactly 0 for padding), their sum per pick (K, n, 1), and the log of the
    softmax's normalizer (K, n)."""
    m = u.max(axis=2, keepdims=True)
    d = u - m
    np.maximum(d, _MIN_LOG_RATIO, out=d)
    np.exp(d, out=d)
    d[d < _NEGLIGIBLE] = 0.0
    z = d.sum(axis=2, keepdims=True)
    return d, z, m[:, :, 0] + np.log(z[:, :, 0])


def _chosen_log_probs(chunk: _Chunk, theta: _Theta) -> F32:
    """(K, n) log P(actual pick | component) for the chunk's picks."""
    u = _utilities(chunk, theta)
    _, _, log_z = _relative(u)
    return np.asarray(u.reshape(theta.k, -1)[:, chunk.chosen] - log_z)


def chosen_log_probs(ex: Examples, components: list[Weights]) -> Array:
    """(N, K) log P(actual pick | component)."""
    theta = _Theta.of(np.stack([w.vector() for w in components]), _rank_table(ex.choice_set))
    out = np.empty((ex.n, theta.k))
    with threadpool_limits(limits=BLAS_THREADS, user_api="blas"):
        for sl, chunk in _chunks(ex, theta.k):
            out[sl] = _chosen_log_probs(chunk, theta).T
    return out


def _loss(theta: Array, ex: Examples, sample_weight: Array) -> Array:
    """Weighted negative log-likelihood (K,), as a sum over examples."""
    split = _Theta.of(theta, _rank_table(ex.choice_set))
    nll = np.zeros(split.k)
    for sl, chunk in _chunks(ex, split.k):
        nll -= (sample_weight[sl].T * _chosen_log_probs(chunk, split)).sum(axis=1)
    return nll


# The curvature is summed with a cell's features in this order, where every block is
# one slice: alt, stage (the value numbers x progress), the alt features once per
# position group, group, rank. ``_LAYOUT[i]`` is where column ``i`` of it sits in a
# weight vector.
_W_ALT = slice(0, FA)
_W_EXT = slice(0, FE)
_W_OWN = slice(FE, FE + G * FA)
_W_GROUP = slice(_W_OWN.stop, _W_OWN.stop + FG)
_W_RANK = slice(_W_GROUP.stop, N_FEATURES)
_LAYOUT = np.concatenate(
    [
        np.arange(N_FEATURES)[ALT_BLOCK],
        np.arange(N_FEATURES)[SLOPE_BLOCK][G * FA :],
        np.arange(N_FEATURES)[SLOPE_BLOCK][: G * FA],
        np.arange(N_FEATURES)[GROUP_BLOCK],
        np.arange(N_FEATURES)[RANK_BLOCK],
    ]
)


def _own(g: int) -> slice:
    """Where group ``g``'s own alt features sit in the curvature's order."""
    return slice(FE + g * FA, FE + (g + 1) * FA)


def _add_both(h: F32 | Array, rows: slice, cols: slice, block: NDArray[Any]) -> None:
    """Add ``block`` at (rows, cols) of a symmetric matrix, and its mirror image."""
    h[rows, cols] += block
    h[cols, rows] += block.T


@dataclass(frozen=True)
class _Sums:
    """What one pass needs of a chunk besides the features: the sparse sums and the
    features of the picks made. Its two sum matrices have one column per sorted cell,
    and their entries are set to each component's cell weights in turn."""

    ext: F32
    """(n*C, FE) see :meth:`_Chunk.ext`."""
    per_group: csc_matrix
    """Multiplying by this sums cells per pick and group: (n*G, n*C)."""
    per_place: csc_matrix
    """And this sums them per group and place in the list: (G*C, n*C)."""
    rank1: F32
    """(n*C, FR + 1) every sorted cell's rank features, and a 1."""
    chosen: F32
    """(n, F) the features of the alternative taken, in the curvature's order."""

    @classmethod
    def of(cls, chunk: _Chunk, c: int, rank_table: F32) -> _Sums:
        n = chunk.n
        cells = n * c
        ext = chunk.ext()
        row_group = chunk.cell_group[chunk.order]
        place = (chunk.order % c).astype(np.int32)
        ones = np.ones(cells, dtype=np.float32)
        ends = np.arange(cells + 1, dtype=np.int32)
        inverse = np.empty(cells, dtype=np.intp)
        inverse[chunk.order] = np.arange(cells)
        taken_group = chunk.cell_group[chunk.chosen] % G
        chosen = np.zeros((n, N_FEATURES), dtype=np.float32)
        chosen[:, _W_EXT] = ext[inverse[chunk.chosen]]
        own = FE + taken_group[:, None] * FA + np.arange(FA)[None, :]
        chosen[np.arange(n)[:, None], own] = chosen[:, _W_ALT]
        chosen[:, _W_GROUP] = chunk.xg[chunk.cell_group[chunk.chosen]]
        chosen[:, _W_RANK] = rank_table[chunk.y]
        rank1 = np.concatenate([rank_table, np.ones((c, 1), dtype=np.float32)], axis=1)
        return cls(
            ext=ext,
            per_group=csc_matrix((ones, row_group, ends), shape=(n * G, cells)),
            per_place=csc_matrix(
                (ones.copy(), (row_group % G) * np.int32(c) + place, ends), shape=(G * c, cells)
            ),
            rank1=rank1[place],
            chosen=chosen,
        )


def _component_curvature(
    chunk: _Chunk, sums: _Sums, rank_table: F32, q: F32, weight: F32
) -> tuple[F32, F32]:
    """One component's part of a chunk's gradient (F,) and Hessian (F, F), in the
    curvature's order, without the chosen alternatives' part of the gradient. ``q`` is
    (n, C): the pick's weight times each cell's probability; ``weight`` (n,)."""
    n, c = q.shape
    q_sorted = q.reshape(n * c)[chunk.order]
    sums.per_group.data[:] = q_sorted
    sums.per_place.data[:] = q_sorted
    ext_sums = np.asarray(sums.per_group @ sums.ext).reshape(n, G, FE)
    rank_sums = np.asarray(sums.per_group @ sums.rank1)  # (n*G, FR + 1)
    mass = rank_sums[:, FR:]  # (n*G, 1): weighted probability of each group
    xg_mass = chunk.xg * mass
    xg3 = chunk.xg.reshape(n, G, FG)
    # (G, FE, FR): each group's own features against the rank features of its places.
    ext_rank = np.einsum(
        "gcf,cr->gfr", np.asarray(sums.per_place @ sums.ext).reshape(G, c, FE), rank_table
    )
    weighted = sums.ext * q_sorted[:, None]
    # Per pick: weight x the mean features under the model.
    mean = np.empty((n, N_FEATURES), dtype=np.float32)
    mean[:, _W_EXT] = ext_sums.sum(axis=1)
    mean[:, _W_OWN] = ext_sums[:, :, :FA].reshape(n, G * FA)
    mean[:, _W_GROUP] = xg_mass.reshape(n, G, FG).sum(axis=1)
    mean[:, _W_RANK] = rank_sums[:, :FR].reshape(n, G, FR).sum(axis=1)
    h = np.zeros((N_FEATURES, N_FEATURES), dtype=np.float32)
    for g, cells in enumerate(chunk.group_slices()):
        own = _own(g)
        square = sums.ext[cells].T @ weighted[cells]  # (FE, FE)
        with_group = ext_sums[:, g].T @ xg3[:, g]  # (FE, FG)
        h[_W_EXT, _W_EXT] += square
        h[own, own] += square[:FA, :FA]
        _add_both(h, own, _W_EXT, square[:FA])
        _add_both(h, _W_EXT, _W_GROUP, with_group)
        _add_both(h, own, _W_GROUP, with_group[:FA])
        _add_both(h, _W_EXT, _W_RANK, ext_rank[g])
        _add_both(h, own, _W_RANK, ext_rank[g, :FA])
    h[_W_RANK, _W_RANK] += (rank_table * q.sum(axis=0)[:, None]).T @ rank_table
    h[_W_GROUP, _W_GROUP] += chunk.xg.T @ xg_mass
    _add_both(h, _W_RANK, _W_GROUP, rank_sums[:, :FR].T @ chunk.xg)
    scaled = mean / np.where(weight > 0, weight, np.float32(1.0))[:, None]
    h -= scaled.T @ mean
    return mean.sum(axis=0, dtype=np.float64).astype(np.float32), h


def _curvature(
    theta: Array, ex: Examples, sample_weight: Array, wanted: NDArray[np.bool_] | None = None
) -> tuple[Array, Array, Array]:
    """Weighted negative log-likelihood (K,), its gradient (K, F) and its Hessian
    (K, F, F), as sums over examples, for K weight vectors at once. Components that are
    not ``wanted`` get the loss only (their gradient and Hessian stay zero).

    With ``x`` a cell's features, ``p`` its probability and ``w`` the pick's weight,
    the gradient is ``sum w (mean_p x - x_chosen)`` and the Hessian
    ``sum w (mean_p x x' - mean_p x mean_p x')``. A cell's features are its own alt
    features (once as they are, once in its position group's columns, and three of
    them times the draft's progress), the rank features of its place in the list and
    the group features of its position, so every product is built from sums per pick
    and group and sums per group and place, never from a (cells x F) matrix.
    """
    k = theta.shape[0]
    c = ex.choice_set
    rank_table = _rank_table(c)
    split = _Theta.of(theta, rank_table)
    todo = np.flatnonzero(np.ones(k, dtype=bool) if wanted is None else wanted)
    nll = np.zeros(k)
    grad = np.zeros((k, N_FEATURES))
    hess = np.zeros((k, N_FEATURES, N_FEATURES))
    for sl, chunk in _chunks(ex, k):
        n = chunk.n
        sw = sample_weight[sl]
        u = _utilities(chunk, split)
        rel, z, log_z = _relative(u)
        nll -= (sw.T * (u.reshape(k, n * c)[:, chunk.chosen] - log_z)).sum(axis=1)
        sw32 = sw.astype(np.float32)
        sums = _Sums.of(chunk, c, rank_table)
        for j in todo:
            weight = sw32[:, j]
            # Per cell: the pick's weight times the cell's probability.
            q = rel[j] * (weight[:, None] / z[j])  # (n, C)
            g_j, h_j = _component_curvature(chunk, sums, rank_table, q, weight)
            grad[j] += g_j
            grad[j] -= (weight @ sums.chosen).astype(np.float64)
            hess[j] += h_j
    # From the curvature's order back to a weight vector's.
    back = np.argsort(_LAYOUT)
    return nll, grad[:, back], hess[:, back][:, :, back]


NEWTON_TOL = 1e-9
"""A component is fitted when a full Newton step would lower its mean loss per pick by
less than this."""
_ARMIJO = 1e-4
_MAX_HALVINGS = 12
_LAST_STEP_GAIN = 1e-6


def _newton_direction(h: Array, g: Array) -> Array:
    """The step ``-h^-1 g`` for a positive (semi)definite ``h``. If it is singular (no
    L2 penalty and a feature that never varies, say), a small ridge is added until it
    is not."""
    trace = float(np.trace(h)) / max(h.shape[0], 1)
    scale = max(trace, 1e-6) if np.isfinite(trace) else 1.0
    ridge = 0.0
    for _ in range(8):
        try:
            factor = cho_factor(h + ridge * np.eye(h.shape[0]), lower=True)
            return np.asarray(-cho_solve(factor, g), dtype=np.float64)
        except (LinAlgError, ValueError):  # not positive definite, or not finite
            pass
        ridge = scale * 1e-8 if ridge == 0.0 else ridge * 100.0
    return np.asarray(-g / scale, dtype=np.float64)  # steepest descent: still downhill


def fit_components(
    ex: Examples,
    init: list[Weights],
    *,
    sample_weight: Array | None = None,
    free: NDArray[np.bool_] | None = None,
    l2: float = 1e-3,
    max_iter: int = 50,
    tol: float = NEWTON_TOL,
) -> list[Weights]:
    """Maximum-likelihood weights (L2-penalized) for K multinomial logits at once.

    ``sample_weight`` is (N, K): how much each pick counts for each component (the EM
    responsibilities). ``free`` is (K, F): weights that may change; the rest stay at
    ``init``. A component whose total weight is zero keeps its ``init``.

    Newton's method with the exact Hessian and a backtracking line search. The loss is
    convex, so every step taken lowers it and a handful of steps reach the optimum;
    ``max_iter`` caps the steps (the EM takes one or two per round).
    """
    k = len(init)
    if k < 1:
        raise ValueError("need at least one component")
    if max_iter < 1:
        raise ValueError("max_iter must be >= 1")
    sw = np.ones((ex.n, k)) if sample_weight is None else np.asarray(sample_weight, float)
    if sw.shape != (ex.n, k) or np.any(sw < 0) or not np.all(np.isfinite(sw)):
        raise ValueError("sample_weight must be finite, non-negative and (N, K)")
    totals = sw.sum(axis=0)
    active = totals > 1e-9
    if not active.any():
        raise ValueError("sample_weight is zero everywhere")
    theta = np.stack([w.vector() for w in init])
    mask = np.ones((k, N_FEATURES), dtype=bool) if free is None else np.array(free, dtype=bool)
    if mask.shape != (k, N_FEATURES):
        raise ValueError("free must be (K, F)")
    mask &= active[:, None]
    safe_totals = np.where(active, totals, 1.0)
    open_ = mask.any(axis=1)  # components still being fitted

    def penalty(at: Array) -> Array:
        return np.asarray(0.5 * l2 * np.where(mask, at * at, 0.0).sum(axis=1))

    with threadpool_limits(limits=BLAS_THREADS, user_api="blas"):
        for _ in range(max_iter):
            if not open_.any():
                break
            nll, grad, hess = _curvature(theta, ex, sw, open_)
            value = nll / safe_totals + penalty(theta)
            step = np.zeros_like(theta)
            gain = np.zeros(k)  # what a full step promises, per component
            for j in np.flatnonzero(open_):
                m = mask[j]
                g = grad[j, m] / safe_totals[j] + l2 * theta[j, m]
                h = hess[j][np.ix_(m, m)] / safe_totals[j] + l2 * np.eye(int(m.sum()))
                step[j, m] = _newton_direction(h, g)
                gain[j] = -float(g @ step[j, m])
                if gain[j] <= 2.0 * tol:
                    open_[j] = False
                    step[j] = 0.0
            # Backtracking, for all components at once: each keeps halving its own step
            # until its own loss has gone down enough.
            size = np.where(open_, 1.0, 0.0)
            moving = open_.copy()
            for _ in range(_MAX_HALVINGS):
                if not moving.any():
                    break
                trial = theta + size[:, None] * step
                trial_value = _loss(trial, ex, sw) / safe_totals + penalty(trial)
                good = trial_value <= value - _ARMIJO * size * gain
                accepted = moving & good
                theta[accepted] = trial[accepted]
                moving &= ~good
                # Newton's steps square their error: after a full step that promised
                # this little, the next would promise less than ``tol``.
                open_ &= ~(accepted & (size == 1.0) & (gain < _LAST_STEP_GAIN))
                size[moving] *= 0.5
            # No step lowers the loss (as far as float32 can tell): it is at its optimum.
            open_ &= ~moving
    if open_.any():  # (what the EM does on purpose, every round)
        log.debug("logit fit stopped at the cap of %d Newton steps", max_iter)
    return [Weights.from_vector(row) for row in theta]


def fit_logit(
    ex: Examples,
    *,
    sample_weight: Array | None = None,
    init: Weights | None = None,
    l2: float = 1e-3,
    max_iter: int = 50,
) -> Weights:
    """Maximum-likelihood weights for a single multinomial logit."""
    sw = None if sample_weight is None else np.asarray(sample_weight, float)[:, None]
    return fit_components(
        ex, [init or Weights.zeros()], sample_weight=sw, l2=l2, max_iter=max_iter
    )[0]


def mean_log_likelihood(ex: Examples, weights: Weights) -> float:
    return float(chosen_log_probs(ex, [weights]).mean())


# --------------------------------------------------------------- baseline fitting


def fit_adp_noise(
    steps: Iterable[tuple[Universe, ReplayStep]],
    *,
    scales: tuple[float, ...] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0),
    max_picks: int = 600,
    every: int = 1,
) -> AdpNoiseModel:
    """Pick the spread multiplier with the best log-likelihood on a sample of picks:
    every ``every``-th usable pick, up to ``max_picks`` of them."""
    if every < 1 or max_picks < 1:
        raise ValueError("every and max_picks must be >= 1")
    sample: list[tuple[Universe, BatchState, int]] = []
    seen = 0
    for universe, step in steps:
        if len(sample) >= max_picks:
            break
        if step.chosen >= 0 and not step.pick.is_keeper:
            if seen % every == 0:
                sample.append((universe, step.state.copy(), step.chosen))
            seen += 1
    if not sample:
        raise ValueError("no picks to fit the baseline on")
    if not scales:
        raise ValueError("no scales to try")
    scores: dict[float, float] = {}
    for scale in scales:
        model = AdpNoiseModel(scale=scale)
        scores[scale] = sum(
            float(np.maximum(model.log_probs(universe, state, 0, 1)[chosen], -MAX_SURPRISE))
            for universe, state, chosen in sample
        )
    return AdpNoiseModel(scale=max(scores, key=lambda s: scores[s]))
