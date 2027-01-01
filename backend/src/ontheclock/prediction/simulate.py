"""Monte Carlo: the chance each player is still available at a team's next pick.

Starting from the current state, simulate every pick until the user's next turn, many
times, and count how often each player survives. Runs are simulated together as arrays
(see :class:`~ontheclock.prediction.state.BatchState`), in chunks to bound memory.

For the archetype model, each opponent's draft style is sampled once per run from their
current archetype probabilities and kept for the whole run, so a manager who looks
RB-heavy acts RB-heavy on both of their picks before the user's turn. With switching
rates (see :mod:`ontheclock.prediction.switching`) each run also draws whether the
manager is away at his first simulated pick and lets that move between his picks, so a
manager who has walked away mostly stays away.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.features import (
    CROSS_SLOPES,
    GroupWeights,
    alt_raw,
    alt_utility,
    alt_weights_by_group,
    cross_utility,
    draft_progress,
    group_effects,
    rank_features,
)
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel
from ontheclock.prediction.pickkernel import EMPTY, choose
from ontheclock.prediction.stacks import stack_utility
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import OTHER, Universe

Array = NDArray[np.float64]

MAX_RUNS = 100_000
_TINY = np.float32(1e-30)
DEFAULT_CHUNK = 2_000


@dataclass(frozen=True)
class Availability:
    p_available: Array
    """(players,) share of runs in which the player was still available at the end."""
    runs: int
    picks_simulated: int
    at_checkpoints: Array | None = None
    """(checkpoints, players) share of runs in which the player was still available
    after each requested number of simulated picks."""
    picked: Array | None = None
    """(counted picks, players) share of runs in which each of the first
    ``count_picks`` simulated picks took the player (rows sum to at most 1: a run with
    nobody left takes nobody)."""

    def standard_error(self) -> Array:
        p = self.p_available
        return np.asarray(np.sqrt(p * (1 - p) / max(self.runs, 1)))


class SimulationStopped(Exception):  # noqa: N818 - a stop, not a fault
    """The caller's ``stop`` said to stop: nobody wants this result any more."""


def simulate_availability(
    model: PickModel,
    universe: Universe,
    state: BatchState,
    upcoming: Sequence[tuple[int, int]],
    *,
    runs: int = 5_000,
    rng: np.random.Generator | None = None,
    log_posteriors: Mapping[int, Array] | None = None,
    offsets: Mapping[int, NDArray[np.float32]] | None = None,
    chunk: int = DEFAULT_CHUNK,
    checkpoints: Sequence[int] = (),
    count_picks: int = 0,
    stop: Callable[[], bool] | None = None,
) -> Availability:
    """Simulate ``upcoming`` picks (``(team, pick_no)`` pairs, in order) ``runs`` times.

    ``state`` is the current single-run state; it is not modified. ``checkpoints`` asks
    for availability part-way through as well: ``[5]`` records who is left after the
    first 5 of the simulated picks, from the same runs. ``count_picks`` asks who each
    of the first that many simulated picks took, as a share of runs. ``stop`` is
    asked after every simulated pick; once it says so, :class:`SimulationStopped` is
    raised (the board has moved on, say), so a worker is not tied up for nothing.
    """
    if state.runs != 1:
        raise ValueError("start from a single-run state")
    if not 1 <= runs <= MAX_RUNS:
        raise ValueError(f"runs must be in 1..{MAX_RUNS}")
    if chunk < 1:
        raise ValueError("chunk must be >= 1")
    if any(not 0 <= team < state.spec.teams for team, _ in upcoming):
        raise ValueError("upcoming picks name a team outside the draft")
    if universe.size != state.size:
        raise ValueError("state and universe have different sizes")
    if any(not 0 <= c <= len(upcoming) for c in checkpoints):
        raise ValueError("checkpoints must be between 0 and the number of upcoming picks")
    if not 0 <= count_picks <= len(upcoming):
        raise ValueError("count_picks must be between 0 and the number of upcoming picks")
    rng = rng or np.random.default_rng()
    survived = np.zeros(universe.size)
    at_checkpoints = np.zeros((len(checkpoints), universe.size))
    picked = np.zeros((count_picks, universe.size))
    done = 0
    while done < runs:
        n = min(chunk, runs - done)
        batch = state.copy(runs=n)

        def record(
            picks_done: int, choice: NDArray[np.int64] | None, batch: BatchState = batch
        ) -> None:
            if stop is not None and stop():
                raise SimulationStopped
            for i, checkpoint in enumerate(checkpoints):
                if checkpoint == picks_done:
                    at_checkpoints[i] += batch.available.sum(axis=0)
            if choice is not None and picks_done <= count_picks:
                taken = choice[choice >= 0]
                picked[picks_done - 1] += np.bincount(taken, minlength=universe.size)

        record(0, None)
        if isinstance(model, AdpNoiseModel):
            _run_adp_noise(model, universe, batch, upcoming, rng, record)
        else:
            _run_mixture(
                model, universe, batch, upcoming, rng, log_posteriors or {}, record, offsets
            )
        survived += batch.available.sum(axis=0)
        done += n
    return Availability(
        p_available=survived / runs,
        runs=runs,
        picks_simulated=len(upcoming),
        at_checkpoints=at_checkpoints / runs if checkpoints else None,
        picked=picked / runs if count_picks else None,
    )


NEVER_TAKEN = 10**6
"""In :func:`simulate_room`: the pick number of a player nobody takes."""


def simulate_room(
    model: PickModel,
    universe: Universe,
    state: BatchState,
    upcoming: Sequence[tuple[int, int]],
    *,
    runs: int,
    rng: np.random.Generator,
    log_posteriors: Mapping[int, Array] | None = None,
    offsets: Mapping[int, NDArray[np.float32]] | None = None,
    stop: Callable[[], bool] | None = None,
) -> NDArray[np.int64]:
    """(runs, players): the pick number at which each player is taken when the
    ``upcoming`` picks (``(team, pick_no)``, in order) are simulated, or
    :data:`NEVER_TAKEN`. ``state`` is not modified; ``stop`` as in
    :func:`simulate_availability`. Only a model with draft styles can do this."""
    if not isinstance(model, LogitMixture):
        raise ValueError("this pick model can't simulate a room to the end")
    if state.runs != 1:
        raise ValueError("start from a single-run state")
    if not 1 <= runs <= MAX_RUNS:
        raise ValueError(f"runs must be in 1..{MAX_RUNS}")
    batch = state.copy(runs=runs)
    taken = np.full((runs, universe.size), NEVER_TAKEN, dtype=np.int64)

    def record(done: int, choice: NDArray[np.int64]) -> None:
        if stop is not None and stop():
            raise SimulationStopped
        chose = choice >= 0
        taken[np.flatnonzero(chose), choice[chose]] = upcoming[done - 1][1]

    if upcoming:
        _run_mixture(model, universe, batch, upcoming, rng, log_posteriors or {}, record, offsets)
    return taken


def _run_adp_noise(
    model: AdpNoiseModel,
    universe: Universe,
    batch: BatchState,
    upcoming: Sequence[tuple[int, int]],
    rng: np.random.Generator,
    record: Callable[[int, NDArray[np.int64]], None],
) -> None:
    draws = model.draw(universe, batch.spec, batch.runs, rng)  # once per run
    for done, (team, _pick_no) in enumerate(upcoming, start=1):
        masked = np.where(batch.open_to(team, universe.group), draws, np.inf)
        record(done, _apply_choice(batch, universe, team, np.argmin(masked, axis=1)))


def _run_mixture(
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
    rank_table = np.ascontiguousarray(
        (rank_features(np.arange(universe.size + 1)) @ wr.T).T.astype(np.float32)
    )
    weights = GroupWeights(wg)
    crossed = bool(ws[:, CROSS_SLOPES].any())
    groups = np.asarray(universe.group, dtype=np.int64)
    order = np.arange(universe.size) if listed is None else np.asarray(listed, dtype=np.int64)
    no_auto = np.zeros(batch.runs, dtype=np.bool_)
    learned_styles = len(model.components)
    noise = np.empty((batch.runs, universe.size), dtype=np.float32)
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
        # The position part and the cross state, without the (runs, G, FG) table.
        position, cross_values = group_effects(batch, team, pick_no, groups, weights, arch)
        values = alt_utility(raw, alt_weights_by_group(wa, ws, progress), groups).astype(np.float32)
        cross = (
            cross_utility(raw, ws[arch], cross_values, groups).astype(np.float32)
            if crossed
            else EMPTY
        )
        allowed = batch.open_to(team, groups)
        # Runs in which the team is on autopick rank the players by the room's list.
        auto = (arch == k - 1) if listed is not None else no_auto
        # Same-team stacks lean the learned styles only, not autopick.
        stack_u = stack_utility(model.stacks, universe, batch, team)
        stack_u = _add_lean(stack_u, None if offsets is None else offsets.get(team), batch.runs)
        # Gumbel-max: adding Gumbel noise and taking the best is one softmax sample per
        # run. The noise is drawn for every player, so the random stream is fixed.
        rng.standard_exponential(dtype=np.float32, out=noise)
        np.maximum(noise, _TINY, out=noise)
        np.log(noise, out=noise)
        choice = choose(
            values,
            cross,
            position.astype(np.float32),
            groups,
            allowed,
            auto,
            order,
            rank_table,
            arch,
            EMPTY if stack_u is None else stack_u,
            arch < learned_styles,
            noise,
        )
        record(done, _apply_choice(batch, universe, team, choice))


def _add_lean(
    stack_u: NDArray[np.float32] | None, lean: NDArray[np.float32] | None, runs: int
) -> NDArray[np.float32] | None:
    """The stack offsets with the team's own-guys offsets added (both for the learned
    styles only), as (runs, players), or ``None`` when neither adds anything."""
    if lean is None:
        return stack_u
    if stack_u is None:
        return np.broadcast_to(lean, (runs, lean.size)).astype(np.float32)
    return np.asarray(stack_u + lean, dtype=np.float32)


def _apply_choice(
    batch: BatchState, universe: Universe, team: int, choice: NDArray[np.int64]
) -> NDArray[np.int64]:
    """Record ``choice`` per run; a run with nobody left takes "nobody" (-1). Returns
    the choices as recorded."""
    exhausted = ~batch.available.any(axis=1)
    choice = np.where(exhausted, -1, choice)
    group = np.where(choice >= 0, universe.group[np.maximum(choice, 0)], OTHER)
    batch.apply(team, choice, group)
    return choice
