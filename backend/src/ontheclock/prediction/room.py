"""One draft room, one style: beliefs shared across the teams of a draft.

Managers in one room draft alike: the styles mostly follow the league's format (kicker
and defense slots, bench depth, rounds, tight-end premium, drafts held in season), so
what the other teams have shown says a lot about a team that has not picked much yet.
A model may therefore carry ``room_share``: the starting point of a team's belief is
moved that far from its own start towards the mean of the other teams' current
beliefs, and the team's own pick evidence is applied on top. Beliefs are *stored*
unshared and shared on read (:func:`shared_beliefs`), so one team's update never feeds
back into itself. A model with switching rates is left unshared.

A team whose manager has past drafts (:mod:`ontheclock.prediction.priors`) would lose
them to the room: at a share of 0.98 its own start counts for a fiftieth. So what its
history says is kept as how the team *stands apart* (:class:`Apart`): the ratio of its
history start to a reference, multiplied onto the shared start. For past drafts of this
same league the reference is the mean of the other teams' starts, so that what the
history says about the room (which the others' beliefs already carry) cancels and only
the person is left; for drafts in other leagues it is the population shares the
history was blended with. Measured on unseen 2025 and 2026 drafts (24 styles, share
0.98, managers with past drafts): 0.0094 and 0.0075 nats a pick better than the
history start alone, the form chosen on 2025.

A model may also carry a :class:`FormatStart`: where a team without a history of its
own starts, read off the league's format (known before the first pick).

Both are fitted on the drafts set aside from training (:func:`fit_room`) and adopted
only if a two-fold cross-fit on those drafts shows a gain.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize
from scipy.special import logsumexp

from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.corpus import CorpusDraft

if TYPE_CHECKING:
    from ontheclock.prediction.models import LogitMixture
    from ontheclock.prediction.training import Prepared

Array = NDArray[np.float64]

SHARE_GRID: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 0.9, 0.98)
FORMAT_NAMES: tuple[str, ...] = (
    "intercept",
    "rounds",
    "bench",
    "kicker",
    "defense",
    "te_premium",
    "superflex",
    "teams",
    "in_season",
    "full_ppr",
)
NF = len(FORMAT_NAMES)
FORMAT_L2 = 0.05
"""Penalty on every format weight but the intercepts."""
MAX_ITER = 500


# ------------------------------------------------------------------------ sharing


def sharing(model: LogitMixture) -> bool:
    """Whether ``model`` shares beliefs across a room."""
    return bool(model.room_share) and model.switching is None


@dataclass(frozen=True)
class Apart:
    """How a team with past drafts stands apart from its room."""

    base: Array
    """The log-start the team would have without its history."""
    lean: Array
    """Its history start over the reference, in logs (see the module's text)."""


def stand_apart(
    model: LogitMixture,
    starts: Mapping[int, Array],
    bases: Mapping[int, Array],
    league: Collection[int] = (),
) -> dict[int, Apart]:
    """An :class:`Apart` for every team of ``bases`` (team -> its start without its
    history; the teams whose start in ``starts`` comes from past drafts). ``league``:
    those of them with past drafts of this same league. Nothing for a model that does
    not share."""
    if not sharing(model):
        return {}
    population = model.log_prior - logsumexp(model.log_prior)
    out = {}
    for team, base in bases.items():
        others = [s for t, s in starts.items() if t != team]
        reference = population
        if team in league and others:
            reference = np.log(np.exp(np.stack(others)).mean(axis=0))
        out[team] = Apart(np.asarray(base, dtype=np.float64), starts[team] - reference)
    return out


def _shared_one(
    share: float,
    beliefs: Mapping[int, Array],
    starts: Mapping[int, Array],
    team: int,
    apart: Apart | None = None,
) -> Array:
    """``team``'s belief with its start moved ``share`` of the way to the mean of the
    other teams' beliefs; with ``apart``, that done to the start it would have without
    its history, and what sets it apart put back on top."""
    mine = beliefs[team]
    others = [b for t, b in beliefs.items() if t != team]
    if not share or not others:
        return mine
    mean = np.exp(np.stack(others)).mean(axis=0)
    start = starts[team]
    if apart is None:
        prior = np.log((1.0 - share) * np.exp(start) + share * mean)
    else:
        prior = np.log((1.0 - share) * np.exp(apart.base) + share * mean) + apart.lean
    shared = prior + (mine - start)
    return np.asarray(shared - logsumexp(shared))


def shared_belief(
    model: LogitMixture,
    beliefs: Mapping[int, Array],
    starts: Mapping[int, Array],
    team: int,
    apart: Mapping[int, Apart] | None = None,
) -> Array:
    """One team of :func:`shared_beliefs`."""
    if not sharing(model):
        return beliefs[team]
    return _shared_one(
        float(model.room_share or 0.0), beliefs, starts, team, (apart or {}).get(team)
    )


def shared_beliefs(
    model: LogitMixture,
    beliefs: Mapping[int, Array],
    starts: Mapping[int, Array],
    apart: Mapping[int, Apart] | None = None,
) -> dict[int, Array]:
    """``beliefs`` (team -> the belief its own picks built, from ``starts``) as they are
    to be turned into pick odds. Teams without a belief are left out of the mean.
    ``apart``: from :func:`stand_apart`, for the teams that started from past drafts."""
    return {team: shared_belief(model, beliefs, starts, team, apart) for team in beliefs}


# ------------------------------------------------------------------- format start


@dataclass(frozen=True)
class FormatStart:
    """A softmax map from the league format to starting style shares."""

    weights: Array
    """(:data:`NF`, components)."""

    def __post_init__(self) -> None:
        w = np.asarray(self.weights, dtype=np.float64)
        if w.ndim != 2 or w.shape[0] != NF or not np.all(np.isfinite(w)):
            raise ValueError(f"a format start needs {NF} rows of finite numbers")
        object.__setattr__(self, "weights", w)

    def log_shares(self, log_prior: Array, features: Array) -> Array:
        z = log_prior + features @ self.weights
        return np.asarray(z - logsumexp(z))

    def to_dict(self) -> dict[str, Any]:
        return {"names": list(FORMAT_NAMES), "weights": self.weights.tolist()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormatStart:
        if tuple(data.get("names", ())) != FORMAT_NAMES:
            raise ValueError("the format start was fitted on a different set; retrain")
        return cls(np.asarray(data["weights"], dtype=np.float64))


def _features(
    *,
    rounds: int,
    roster: Mapping[RosterSlot, int],
    te_premium: float,
    superflex: bool,
    teams: int,
    week: int | None,
    ppr: float,
) -> Array:
    return np.array(
        [
            1.0,
            rounds / 16 - 1,
            roster.get(RosterSlot.BENCH, 0) / 6 - 1,
            float(roster.get(RosterSlot.K, 0) > 0),
            float(roster.get(RosterSlot.DEF, 0) > 0),
            float(te_premium > 0),
            float(superflex),
            teams / 12 - 1,
            float(week is not None and (week >= 38 or week < 10)),
            float(ppr >= 0.75),
        ]
    )


def corpus_features(draft: CorpusDraft) -> Array:
    return _features(
        rounds=draft.rounds,
        roster=draft.roster_slots,
        te_premium=draft.te_premium,
        superflex=draft.superflex,
        teams=draft.teams,
        week=None if draft.start_week is None else int(draft.start_week[6:]),
        ppr=draft.ppr,
    )


def live_features(context: DraftContext) -> Array:
    """The same from a live draft's settings (a start time it doesn't give is not in
    season)."""
    started = context.start_time
    return _features(
        rounds=context.settings.rounds,
        roster=context.roster.slots,
        te_premium=context.scoring.te_reception_bonus,
        superflex=context.roster.is_superflex,
        teams=context.settings.teams,
        week=None if started is None else started.isocalendar().week,
        ppr=context.scoring.points_per_reception,
    )


# ------------------------------------------------------------------------ fitting


@dataclass(frozen=True)
class _Room:
    """What one set-aside draft contributes: per real pick the team and each
    component's (floored) log-probability of the player taken."""

    empty: tuple[bool, ...]
    features: Array
    picks: tuple[tuple[int, Array], ...]


def _collect(model: LogitMixture, prepared: Sequence[Prepared]) -> list[_Room]:
    from ontheclock.prediction.models import MAX_SURPRISE
    from ontheclock.prediction.training import replay

    rooms = []
    for draft, universe, spec in prepared:
        picks = []
        for step in replay(draft, universe, spec):
            if step.pick.is_keeper or step.chosen < 0:
                continue
            comp = model.component_log_probs(universe, step.state, step.team, step.pick.pick_no)
            picks.append((step.team, np.maximum(comp[:, 0, step.chosen], -MAX_SURPRISE)))
        empty = tuple(draft.team_managers.get(t + 1) is None for t in range(spec.teams))
        rooms.append(_Room(empty, corpus_features(draft), tuple(picks)))
    return rooms


def _loss(model: LogitMixture, room: _Room, share: float) -> float:
    """The summed -log p of a room's picks, with beliefs shared at ``share``."""
    starts = {
        t: model.start(empty_seat=e, format_features=room.features)
        for t, e in enumerate(room.empty)
    }
    beliefs = dict(starts)
    total = 0.0
    for team, evidence in room.picks:
        belief = _shared_one(share, beliefs, starts, team)
        total -= float(logsumexp(evidence + belief))
        beliefs[team] = model.update(beliefs[team], evidence)
    return total


def _room_mean(model: LogitMixture, room: _Room) -> Array:
    """The room's mean belief at the end of the draft."""
    beliefs = {t: model.start(empty_seat=e) for t, e in enumerate(room.empty)}
    for team, evidence in room.picks:
        beliefs[team] = model.update(beliefs[team], evidence)
    return np.asarray(np.exp(np.stack(list(beliefs.values()))).mean(axis=0))


def _fit_format(model: LogitMixture, rooms: Sequence[_Room]) -> FormatStart:
    x = np.stack([r.features for r in rooms])
    y = np.stack([_room_mean(model, r) for r in rooms])
    shape = (NF, model.n_components)

    def objective(flat: Array) -> tuple[float, Array]:
        w = flat.reshape(shape)
        z = x @ w + model.log_prior
        lp = z - logsumexp(z, axis=1, keepdims=True)
        value = -float((y * lp).sum()) / len(x) + FORMAT_L2 * float((w[1:] ** 2).sum())
        grad = x.T @ (np.exp(lp) - y) / len(x)
        grad[1:] += 2 * FORMAT_L2 * w[1:]
        return value, grad.ravel()

    result = minimize(
        objective,
        np.zeros(shape).ravel(),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": MAX_ITER},
    )
    return FormatStart(np.asarray(result.x).reshape(shape))


@dataclass(frozen=True)
class CrossFit:
    """A two-fold cross-fitted change in log-loss per scored pick (negative is
    better), with its 95% interval over drafts."""

    change: float
    interval: tuple[float, float]

    @property
    def gain(self) -> bool:
        return self.change < 0 and self.interval[1] < 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "cross_fit_change_per_pick": round(self.change, 6),
            "cross_fit_interval": [round(x, 6) for x in self.interval],
        }


def _cross_fit(changes: Array, picks: Array, seed: int, resamples: int) -> CrossFit:
    rng = np.random.default_rng(seed)
    draws = rng.integers(len(changes), size=(resamples, len(changes)))
    ratios = changes[draws].sum(axis=1) / np.maximum(picks[draws].sum(axis=1), 1.0)
    lo, hi = (float(v) for v in np.percentile(ratios, [2.5, 97.5]))
    return CrossFit(float(changes.sum() / max(picks.sum(), 1.0)), (lo, hi))


@dataclass(frozen=True)
class RoomFit:
    room_share: float | None
    """The share to use, or ``None`` when the cross-fit did not show a gain."""
    format_start: FormatStart | None
    fitted_share: float
    """The best share of the grid on all the set-aside drafts."""
    grid: tuple[tuple[float, float], ...]
    """(share, change in log-loss per pick against no sharing)."""
    share_test: CrossFit
    format_test: CrossFit | None
    """The format start on top of sharing; ``None``: not tried (no sharing)."""
    drafts: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "adopted": self.room_share is not None,
            "share": self.fitted_share,
            "grid": {f"{s:g}": round(v, 6) for s, v in self.grid},
            **self.share_test.to_dict(),
            "drafts": self.drafts,
            "format_start": None
            if self.format_test is None
            else {"adopted": self.format_start is not None, **self.format_test.to_dict()},
        }


def fit_room(
    model: LogitMixture,
    prepared: Sequence[Prepared],
    *,
    seed: int = 0,
    resamples: int = 1_000,
) -> RoomFit:
    """Choose the share on ``prepared`` (drafts the styles were not fitted on) and, if
    sharing is adopted, try the format start on top of it. Each is adopted only if a
    two-fold cross-fit (chosen on one half of the drafts, scored on the other) gains,
    with the whole 95% interval below zero."""
    base = replace(model, room_share=None, format_start=None)
    rooms = _collect(base, prepared)
    n = len(rooms)
    picks = np.array([len(r.picks) for r in rooms], dtype=np.float64)
    losses = np.array([[_loss(base, r, s) for s in SHARE_GRID] for r in rooms]).reshape(
        n, len(SHARE_GRID)
    )
    total = max(float(picks.sum()), 1.0)
    grid = tuple(
        (s, float((losses[:, i] - losses[:, 0]).sum()) / total) for i, s in enumerate(SHARE_GRID)
    )
    best = int(np.argmin(losses.sum(axis=0)))
    fold = np.arange(n) % 2
    # The share each draft is scored with out of sample: chosen on the other half.
    held = np.zeros(n, dtype=np.int64)
    for half in (0, 1):
        held[fold == half] = int(np.argmin(losses[fold != half].sum(axis=0)))
    changes = losses[np.arange(n), held] - losses[:, 0]
    test = _cross_fit(changes, picks, seed, resamples) if n >= 2 else CrossFit(0.0, (0.0, 0.0))
    share = SHARE_GRID[best]
    if not (test.gain and share > 0):
        return RoomFit(None, None, share, grid, test, None, n)

    formatted = np.zeros(n)
    for half in (0, 1):
        start = _fit_format(base, [r for r, f in zip(rooms, fold, strict=True) if f != half])
        candidate = replace(base, format_start=start)
        for i in np.flatnonzero(fold == half):
            column = held[i]
            formatted[i] = _loss(candidate, rooms[i], SHARE_GRID[column]) - losses[i, column]
    format_test = _cross_fit(formatted, picks, seed + 1, resamples)
    adopted = _fit_format(base, rooms) if format_test.gain else None
    return RoomFit(share, adopted, share, grid, test, format_test, n)


__all__ = [
    "FORMAT_NAMES",
    "SHARE_GRID",
    "Apart",
    "CrossFit",
    "FormatStart",
    "RoomFit",
    "corpus_features",
    "fit_room",
    "live_features",
    "shared_belief",
    "shared_beliefs",
    "sharing",
    "stand_apart",
]
