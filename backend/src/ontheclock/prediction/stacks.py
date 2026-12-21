"""Same-team stacks: a manager leans toward players on the NFL team of players he has.

Measured on real drafts (issue 235): after taking a quarterback, managers take that
quarterback's wide receivers and tight ends about 1.4 times as often as the styles
expect, and the other way round; a second running back from the same team 1.24 times
as often; a second wide receiver from the same team only 0.78 times as often. The
styles can't see this: nothing in their features knows a player's NFL team.

So a pick model may carry four offsets (:data:`STACK_NAMES`), added to the utility of
a player when the team on the clock already has a player that makes him a stack:

* ``qb_to_catcher``: a wide receiver or tight end whose quarterback the team has.
* ``catcher_to_qb``: a quarterback whose wide receiver or tight end the team has.
* ``rb_pair``: a running back from the same team as one of the team's running backs.
* ``wr_pair``: a wide receiver from the same team as one of the team's receivers.

They are fitted after the styles, on the drafts set aside from training, with the
styles held as they are (:func:`fit_stacks`), and adopted only if they also predict
better on drafts they were not fitted on (a two-fold cross-fit). The autopick style
gets no offset: the platform's autopick drafts from its list, not from the roster's
NFL teams. A player whose NFL team isn't known is never a stack.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize

from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import G, Universe

if TYPE_CHECKING:
    from ontheclock.prediction.models import LogitMixture
    from ontheclock.prediction.training import Prepared

Array = NDArray[np.float64]

STACK_NAMES: tuple[str, ...] = ("qb_to_catcher", "catcher_to_qb", "rb_pair", "wr_pair")
_QB, _RB, _WR, _TE = 0, 1, 2, 3
_HOLDERS: tuple[tuple[int, ...], ...] = ((_QB,), (_WR, _TE), (_RB,), (_WR,))
"""Per offset: the position groups of the rostered player that makes the stack."""
_CANDIDATES: tuple[tuple[int, ...], ...] = ((_WR, _TE), (_QB,), (_RB,), (_WR,))
"""Per offset: the position groups of the player the offset is added to."""
NS = len(STACK_NAMES)

MAX_OFFSET = 2.0
"""No offset is fitted past this either way (a factor of about 7)."""
RIDGE = 1e-3
"""A small pull towards zero per pick, so an offset no pick informs stays at zero."""
MAX_ITER = 200


@dataclass(frozen=True)
class Stacks:
    """The fitted offsets, in :data:`STACK_NAMES` order."""

    weights: Array

    def __post_init__(self) -> None:
        w = np.asarray(self.weights, dtype=np.float64)
        if w.shape != (NS,) or not np.all(np.isfinite(w)):
            raise ValueError(f"stack offsets need {NS} finite numbers")
        object.__setattr__(self, "weights", w)

    @property
    def active(self) -> bool:
        return bool(np.any(self.weights != 0.0))

    def to_dict(self) -> dict[str, Any]:
        return {"names": list(STACK_NAMES), "weights": self.weights.tolist()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Stacks:
        names = tuple(data.get("names", ()))
        if names != STACK_NAMES:
            raise ValueError("stack offsets were fitted for a different set; retrain")
        return cls(np.asarray(data["weights"], dtype=np.float64))


def stack_features(universe: Universe, state: BatchState, team: int) -> NDArray[np.bool_] | None:
    """(NS, runs, players): which offsets apply to each player still on the board for
    ``team`` now. ``None`` when none applies in any run (nothing to add)."""
    tidx = universe.nfl_team_index
    roster = state.roster[:, team, :]  # (R, C)
    held = roster >= 0
    if not held.any() or not (tidx >= 0).any():
        return None
    safe = np.maximum(roster, 0)
    team_of = np.where(held, tidx[safe], -1)  # (R, C)
    group_of = np.where(held, universe.group[safe], -1)
    teams = int(tidx.max()) + 1
    out = np.zeros((NS, state.runs, universe.size), dtype=bool)
    found = False
    for s in range(NS):
        mask = np.isin(group_of, _HOLDERS[s]) & (team_of >= 0)
        if not mask.any():
            continue
        rows, cols = np.nonzero(mask)
        has = np.zeros((state.runs, teams), dtype=bool)
        has[rows, team_of[rows, cols]] = True
        cand = np.flatnonzero(np.isin(universe.group, _CANDIDATES[s]) & (tidx >= 0))
        if cand.size == 0:
            continue
        out[s][:, cand] = has[:, tidx[cand]] & state.available[:, cand]
        found = True
    return out if found and out.any() else None


def _holder_tables() -> NDArray[np.bool_]:
    """(NS, G + 1) whether a rostered player of each group (the last column: none)
    makes offset ``s`` a stack."""
    table = np.zeros((NS, G + 1), dtype=bool)
    for s, groups in enumerate(_HOLDERS):
        table[s, list(groups)] = True
    return table


_HOLDER_TABLE = _holder_tables()


def stack_utility(
    stacks: Stacks | None, universe: Universe, state: BatchState, team: int
) -> NDArray[np.float32] | None:
    """(runs, players) what the offsets add to each player's utility for ``team``, or
    ``None`` when they add nothing. The same numbers as ``weights`` times
    :func:`stack_features`, except that players already taken may get an offset too
    (every caller masks them out); this runs at every simulated pick, so it gathers
    only the players each offset can apply to."""
    if stacks is None or not stacks.active:
        return None
    tidx = universe.nfl_team_index
    roster = state.roster[:, team, :]
    held = (roster >= 0) & (tidx[np.maximum(roster, 0)] >= 0)
    if not held.any():
        return None
    safe = np.maximum(roster, 0)
    team_of = tidx[safe]
    group_of = np.where(held, universe.group[safe], G)  # G: nobody, holds nothing
    teams = int(tidx.max()) + 1
    out: NDArray[np.float32] | None = None
    for s in range(NS):
        weight = float(stacks.weights[s])
        if weight == 0.0:
            continue
        mask = _HOLDER_TABLE[s][group_of]
        if not mask.any():
            continue
        cand = _candidates(universe, s)
        if cand.size == 0:
            continue
        rows, cols = np.nonzero(mask)
        has = np.zeros((state.runs, teams), dtype=np.float32)
        has[rows, team_of[rows, cols]] = weight
        if out is None:
            out = np.zeros((state.runs, universe.size), dtype=np.float32)
        out[:, cand] += has[:, tidx[cand]]
    return out


def _candidates(universe: Universe, s: int) -> NDArray[np.int64]:
    """The players with a known NFL team offset ``s`` can apply to."""
    return np.flatnonzero(np.isin(universe.group, _CANDIDATES[s]) & (universe.nfl_team_index >= 0))


# ------------------------------------------------------------------------ fitting


@dataclass(frozen=True)
class _Pick:
    """What one real pick contributes to the stack likelihood. ``k`` runs over the
    model's components (autopick last, if the model has it)."""

    draft: int
    log_mix: Array
    """(K,) log-probability of each component making this pick."""
    p_chosen: Array
    """(K,) each component's probability of the player taken, without offsets."""
    f_chosen: NDArray[np.bool_]
    """(NS,) the offsets that apply to the player taken."""
    p_stack: Array
    """(K, S) each component's probability of the players any offset applies to."""
    f_stack: NDArray[np.bool_]
    """(NS, S) which offsets apply to them."""


def _collect(model: LogitMixture, prepared: Sequence[Prepared]) -> list[_Pick]:
    """Replay ``prepared`` with ``model`` (its offsets left out) and keep what the
    likelihood of the offsets needs, pick by pick."""
    from dataclasses import replace

    from ontheclock.prediction.training import replay

    base = replace(model, stacks=None)
    picks: list[_Pick] = []
    for d, (draft, universe, spec) in enumerate(prepared):
        beliefs = {
            t: base.start(empty_seat=draft.team_managers.get(t + 1) is None)
            for t in range(spec.teams)
        }
        for step in replay(draft, universe, spec):
            if step.pick.is_keeper or step.chosen < 0:
                continue
            comp = base.component_log_probs(universe, step.state, step.team, step.pick.pick_no)[
                :, 0, :
            ]
            belief = beliefs[step.team]
            mix = base.weights(belief)
            beliefs[step.team] = base.update(
                belief, comp[:, step.chosen], account_known=step.pick.picked_by_known
            )
            f = stack_features(universe, step.state, step.team)
            if f is None:
                continue
            f1 = f[:, 0, :]
            idx = np.flatnonzero(f1.any(axis=0) & np.isfinite(comp).any(axis=0))
            if idx.size == 0:
                continue
            p = np.exp(comp)
            picks.append(
                _Pick(
                    draft=d,
                    log_mix=np.asarray(mix, dtype=np.float64),
                    p_chosen=p[:, step.chosen],
                    f_chosen=f1[:, step.chosen].copy(),
                    p_stack=p[:, idx],
                    f_stack=f1[:, idx],
                )
            )
    return picks


def _nll(beta: Array, picks: Iterable[_Pick], learned: int) -> tuple[Array, list[Array]]:
    """Per pick: the negative log-likelihood the offsets ``beta`` give (only picks
    where an offset applies differ from no offsets), and its gradient. ``learned``: how
    many components get the offsets (the autopick style, last, gets none)."""
    out: list[float] = []
    grads: list[Array] = []
    for pk in picks:
        e_stack = np.exp(beta @ pk.f_stack)  # (S,)
        e_chosen = float(np.exp(beta @ pk.f_chosen))
        k = pk.p_chosen.shape[0]
        on = np.arange(k) < learned
        z = 1.0 + (pk.p_stack * (e_stack - 1.0)[None, :]).sum(axis=1)  # (K,)
        z = np.where(on, z, 1.0)
        # d z_k / d beta = sum_j p_kj e_j f_j
        dz = (pk.p_stack * e_stack[None, :]) @ pk.f_stack.T.astype(np.float64)  # (K, NS)
        dz[~on] = 0.0
        num = pk.p_chosen * np.where(on, e_chosen, 1.0)
        terms = np.exp(pk.log_mix) * num / z  # (K,)
        total = float(terms.sum())
        if total <= 0.0:
            out.append(0.0)
            grads.append(np.zeros(NS))
            continue
        # d log terms_k = on_k * f_chosen - dz_k / z_k
        dlog = np.where(on[:, None], pk.f_chosen[None, :].astype(np.float64), 0.0) - dz / z[:, None]
        g = (terms[:, None] * dlog).sum(axis=0) / total
        out.append(-np.log(total))
        grads.append(-g)
    return np.asarray(out), grads


def _fit(picks: Sequence[_Pick], learned: int) -> Array:
    if not picks:
        return np.zeros(NS)
    n = len(picks)
    base, _ = _nll(np.zeros(NS), picks, learned)
    base_sum = float(base.sum())

    def objective(beta: Array) -> tuple[float, Array]:
        nll, grads = _nll(beta, picks, learned)
        value = (float(nll.sum()) - base_sum) / n + RIDGE * float(beta @ beta)
        grad = np.sum(grads, axis=0) / n + 2 * RIDGE * beta
        return value, grad

    result = minimize(
        objective,
        np.zeros(NS),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-MAX_OFFSET, MAX_OFFSET)] * NS,
        options={"maxiter": MAX_ITER},
    )
    return np.clip(np.asarray(result.x, dtype=np.float64), -MAX_OFFSET, MAX_OFFSET)


@dataclass(frozen=True)
class StackFit:
    stacks: Stacks | None
    """The offsets to use, or ``None`` when the cross-fit did not show a gain."""
    fitted: Array
    """The offsets fitted on all the set-aside drafts (whether adopted or not)."""
    cross_gain: float
    """The two-fold cross-fitted change in log-loss, per scored pick of the drafts
    (every pick counts, not only those where an offset applied; negative is better)."""
    cross_interval: tuple[float, float]
    picks: int
    """Picks where an offset applied to some player."""
    drafts: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "adopted": self.stacks is not None,
            "fitted": dict(zip(STACK_NAMES, self.fitted.round(4).tolist(), strict=True)),
            "cross_fit_change_per_pick": round(self.cross_gain, 6),
            "cross_fit_interval": [round(x, 6) for x in self.cross_interval],
            "stack_picks": self.picks,
            "drafts": self.drafts,
        }


def fit_stacks(
    model: LogitMixture,
    prepared: Sequence[Prepared],
    *,
    seed: int = 0,
    resamples: int = 1_000,
) -> StackFit:
    """Fit the offsets for ``model``'s styles on ``prepared`` (drafts the styles were
    not fitted on). Two-fold cross-fit first: offsets fitted on one half of the drafts
    score the other half, and the summed change per pick decides adoption (it must be
    a gain, and its 95% interval over drafts must not reach zero). Then the offsets
    are fitted on all the drafts."""
    learned = len(model.components)
    picks = _collect(model, prepared)
    drafts = len(prepared)
    picks_by_draft = np.array(
        [
            sum(1 for p in draft.picks if not p.is_keeper and p.pick_no <= spec.total_picks)
            for draft, _, spec in prepared
        ],
        dtype=np.float64,
    )
    fold = np.arange(drafts) % 2
    change_by_draft = np.zeros(drafts)
    for half in (0, 1):
        fit_on = [p for p in picks if fold[p.draft] != half]
        score_on = [p for p in picks if fold[p.draft] == half]
        beta = _fit(fit_on, learned)
        new, _ = _nll(beta, score_on, learned)
        old, _ = _nll(np.zeros(NS), score_on, learned)
        np.add.at(change_by_draft, [p.draft for p in score_on], new - old)
    per_pick = float(change_by_draft.sum() / max(picks_by_draft.sum(), 1.0))
    rng = np.random.default_rng(seed)
    if drafts:
        draws = rng.integers(drafts, size=(resamples, drafts))
        ratios = change_by_draft[draws].sum(axis=1) / np.maximum(
            picks_by_draft[draws].sum(axis=1), 1
        )
        lo, hi = (float(x) for x in np.percentile(ratios, [2.5, 97.5]))
    else:
        lo = hi = 0.0
    fitted = _fit(picks, learned)
    adopted = drafts >= 2 and per_pick < 0 and hi < 0 and bool(np.any(fitted != 0))
    return StackFit(
        stacks=Stacks(fitted) if adopted else None,
        fitted=fitted,
        cross_gain=per_pick,
        cross_interval=(lo, hi),
        picks=len(picks),
        drafts=drafts,
    )


__all__ = [
    "STACK_NAMES",
    "StackFit",
    "Stacks",
    "fit_stacks",
    "stack_features",
    "stack_utility",
]
