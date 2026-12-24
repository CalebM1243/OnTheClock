"""A plain copy of the pick simulation as it was before the compiled loop (the table of
group features, ``einsum``, one numpy pass per part). The tests keep it as the reference
the fast versions must equal pick for pick; do not "improve" it."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.features import (
    CROSS_SLOPES,
    AltRaw,
    alt_raw,
    alt_utility,
    alt_weights_by_group,
    cross_state,
    cross_utility,
    draft_progress,
    group_features,
    rank_features,
)
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.simulate import _TINY, _apply_choice
from ontheclock.prediction.stacks import stack_utility
from ontheclock.prediction.state import BatchState, ranks_among
from ontheclock.prediction.universe import Universe

Array = NDArray[np.float64]


def reference_run_mixture(
    model: LogitMixture,
    universe: Universe,
    batch: BatchState,
    upcoming: Sequence[tuple[int, int]],
    rng: np.random.Generator,
    log_posteriors: Mapping[int, Array],
    record: Callable[[int, NDArray[np.int64]], None],
    offsets: Mapping[int, NDArray[np.float32]] | None = None,
) -> None:
    comps = model.all_components
    k = len(comps)
    wa = np.stack([c.alt for c in comps])  # (K, FA)
    ws = np.stack([c.slope for c in comps])  # (K, FS)
    wg = np.stack([c.group for c in comps])  # (K, FG)
    wr = np.stack([c.rank for c in comps])  # (K, FR)
    switching = model.switching
    # The room's own list, which the autopick style (the last component) drafts from.
    listed = universe.list_order if model.autopick is not None else None
    start = model.start()
    archetype: dict[int, NDArray[np.int64]] = {}
    # With switching: per run, whether the team is away at its next simulated pick
    # (``archetype`` is then its own style, used while present).
    away: dict[int, NDArray[np.bool_]] = {}
    for team in sorted({t for t, _ in upcoming}):
        belief = np.asarray(log_posteriors.get(team, start), dtype=np.float64)
        if belief.shape != start.shape:
            raise ValueError(
                f"team {team}: expected archetype probabilities of shape {start.shape}"
            )
        p = np.exp(belief - np.max(belief)).ravel()
        cell = rng.choice(p.size, size=batch.runs, p=p / p.sum())
        if switching is None:
            archetype[team] = cell
        else:
            # Cells: present with each style, away with each style, never there. One
            # who is never there has the autopick style as his own.
            styles = k - 1
            archetype[team] = np.where(cell < 2 * styles, cell % styles, styles)
            away[team] = (cell >= styles) & (cell < 2 * styles)

    # Rank utilities depend only on the rank, so look them up instead of recomputing
    # logs for runs x players values at every pick.
    rank_table = (rank_features(np.arange(universe.size + 1)) @ wr.T).T.astype(np.float32)
    for done, (team, pick_no) in enumerate(upcoming, start=1):
        arch = archetype[team]
        if switching is not None:
            gone = away[team]
            arch = np.where(gone, k - 1, arch)  # autopick is the last component
            # Where the team will be at its following pick.
            flip = rng.random(batch.runs) < np.where(gone, switching.back, switching.leave)
            away[team] = gone ^ flip
        raw = alt_raw(universe, batch.spec, pick_no)
        progress = draft_progress(batch.spec, pick_no)
        group_f = group_features(batch, team, pick_no, universe.group)  # (R, G, FG)
        u = _value_utilities(wa, ws, arch, raw, group_f, progress, universe.group)
        group_u = np.einsum("rgf,rf->rg", group_f, wg[arch])  # (R, G)
        u += group_u.astype(np.float32)[:, universe.group]
        allowed = batch.open_to(team, universe.group)
        ranks = batch.ranks(allowed)
        if listed is not None:
            # Runs in which the team is on autopick rank the players by the room's list.
            auto = arch == k - 1
            if auto.any():
                ranks[auto] = ranks_among(allowed[auto], listed)
        u += rank_table[arch[:, None], ranks]
        stack_u = stack_utility(model.stacks, universe, batch, team)
        lean = None if offsets is None else offsets.get(team)
        if lean is not None:
            stack_u = lean[None, :] if stack_u is None else stack_u + lean
        if stack_u is not None:
            # Same-team stacks and own-guys offsets lean the learned styles only.
            learned = arch < len(model.components)
            u += np.where(learned[:, None], stack_u, np.float32(0.0))
        # Gumbel-max: adding Gumbel noise and taking the best is one softmax sample per run.
        noise = rng.standard_exponential(size=u.shape, dtype=np.float32)
        u -= np.log(np.maximum(noise, _TINY))
        u[~allowed] = -np.inf
        record(done, _apply_choice(batch, universe, team, np.argmax(u, axis=1)))


def _value_utilities(
    wa: Array,
    ws: Array,
    arch: NDArray[np.int64],
    raw: AltRaw,
    group_f: Array,
    progress: float,
    groups: NDArray[np.int64],
) -> NDArray[np.float32]:
    """(runs, players): the value features' part of every player's utility, under each
    run's style ``arch`` (``wa``, ``ws``: every style's alt and slope weights). The
    weights per position are the same in every run of a style; the value x state part
    follows each run's own board and roster, and is skipped by models from before
    those weights."""
    alt_u = alt_utility(raw, alt_weights_by_group(wa, ws, progress), groups)  # (K, P)
    u = alt_u.astype(np.float32)[arch]
    if ws[:, CROSS_SLOPES].any():
        u += cross_utility(raw, ws[arch], cross_state(group_f), groups).astype(np.float32)
    return np.asarray(u)
