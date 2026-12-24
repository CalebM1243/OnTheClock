"""A manager takes his own guys again (issue 968).

Measured on real Sleeper redraft leagues: a manager took again 16% of the backs,
receivers, tight ends and quarterbacks he took in his previous draft that summer; any
other manager in the room took 7% of them. The styles can't see this, since the history
start (:mod:`ontheclock.prediction.priors`) only moves a manager's starting *style*.

So a model may carry three weights (:data:`LEAN_NAMES`), and a manager with earlier
drafts of the same season gets an offset per player, added to the utility of every
learned style (not autopick), the way :mod:`ontheclock.prediction.stacks` adds its own::

    offset(player) = a * taken + b * passed + c * club

* ``taken``: share of his earlier drafts in which he took the player.
* ``passed``: share of them in which one of his picks came at or after the player's
  expected pick while the player was still there, and he took someone else.
* ``club``: share of his earlier picks that came from the player's NFL club (not
  counting the player himself) minus 1/32.

Only drafts of the same season in *other* leagues count (a manager's habits in the room
being predicted are already in the room's own history), drafts that share more than
:data:`MAX_SHARED` managers with this room are left out, and so are kept players.

The weights are fitted on drafts set aside from training (:func:`fit_lean_weights`) and
adopted only if they also help on drafts they were not fitted on; that check is run
outside this module and the weights are written into a model file as a later step. A
model without weights behaves exactly as before.

Privacy: a lean is a player-level fact about a person. It lives in memory for the length
of the draft, is never written to disk or logged, and an account that asked not to be
profiled never gets one (see the top of :mod:`ontheclock.adapters.sleeper.profiles`).
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.universe import Universe

Array = NDArray[np.float64]

LEAN_NAMES: tuple[str, ...] = ("taken", "passed", "club")
NL = len(LEAN_NAMES)
MAX_SHARED = 2
"""An earlier draft that shares more managers than this with the room is left out."""
MAX_DRAFTS = 8
"""Most earlier drafts used per manager."""
MAX_WEIGHT = 3.0
"""No weight is fitted past this either way."""


OFF_ENV = "ONTHECLOCK_LEANS"
"""Set to ``off`` (also ``0``, ``false``, ``no``) to ignore the lean weights of every
model without touching the model files: the simple way back to the numbers without
them. Read at each use, so restarting the server is the only step."""


def leans_enabled() -> bool:
    return os.environ.get(OFF_ENV, "").strip().lower() not in {"off", "0", "false", "no"}


@dataclass(frozen=True)
class LeanWeights:
    """The fitted weights, in :data:`LEAN_NAMES` order."""

    weights: Array

    def __post_init__(self) -> None:
        w = np.asarray(self.weights, dtype=np.float64)
        if w.shape != (NL,) or not np.all(np.isfinite(w)) or np.any(np.abs(w) > MAX_WEIGHT):
            raise ValueError(f"lean weights need {NL} finite numbers within +-{MAX_WEIGHT}")
        object.__setattr__(self, "weights", w)

    @property
    def active(self) -> bool:
        return bool(np.any(self.weights != 0.0))

    def to_dict(self) -> dict[str, Any]:
        return {"names": list(LEAN_NAMES), "weights": self.weights.tolist()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LeanWeights:
        if tuple(data.get("names", ())) != LEAN_NAMES:
            raise ValueError("lean weights were fitted for a different set; refit")
        return cls(np.asarray(data["weights"], dtype=np.float64))


@dataclass(frozen=True)
class LeanDraft:
    """One earlier draft as one manager's seat saw it."""

    teams: int
    mine: tuple[int, ...]
    """Overall numbers of his picks (kept players left out), ascending."""
    took: frozenset[str]
    """Players he took."""
    others: tuple[tuple[str, int], ...]
    """Player -> overall pick number at which somebody else took him."""
    clubs: tuple[tuple[str, int], ...]
    """NFL club -> how many of his picks came from it."""


@dataclass(frozen=True)
class Lean:
    """What one manager's earlier drafts of this season say about the players."""

    drafts: tuple[LeanDraft, ...]


def lean_draft(draft: CorpusDraft, account: str) -> LeanDraft | None:
    """``account``'s seat(s) in ``draft``; ``None`` when he made no pick we can use."""
    seats = {slot for slot, who in draft.team_managers.items() if who == account}
    if not seats:
        return None
    mine: list[int] = []
    took: set[str] = set()
    others: dict[str, int] = {}
    clubs: Counter[str] = Counter()
    for pick in draft.picks:
        if pick.team in seats:  # both are 1-based draft slots
            if pick.is_keeper:
                continue
            mine.append(pick.pick_no)
            took.add(pick.player_id)
            if pick.nfl_team:
                clubs[str(pick.nfl_team)] += 1
        else:
            others[pick.player_id] = pick.pick_no
    if not mine:
        return None
    return LeanDraft(
        teams=draft.teams,
        mine=tuple(sorted(mine)),
        took=frozenset(took),
        others=tuple(others.items()),
        clubs=tuple(clubs.items()),
    )


def build_leans(
    history: Iterable[CorpusDraft],
    room: Collection[str],
    accounts: Collection[str],
    season: str,
    *,
    max_drafts: int = MAX_DRAFTS,
) -> dict[str, Lean]:
    """A :class:`Lean` per account in ``accounts`` from ``history`` (earlier drafts, most
    recent first): only drafts of ``season`` that share at most :data:`MAX_SHARED`
    managers with ``room`` count. An account with no usable draft gets none."""
    in_room = {a for a in room if a}
    found: dict[str, list[LeanDraft]] = {}
    for draft in history:
        if draft.season != season:
            continue
        who = {a for a in draft.team_managers.values() if a}
        if len(who & in_room) > MAX_SHARED:
            continue
        for account in accounts:
            if account in who and len(found.get(account, ())) < max_drafts:
                one = lean_draft(draft, account)
                if one is not None:
                    found.setdefault(account, []).append(one)
    return {account: Lean(tuple(items)) for account, items in found.items()}


def lean_features(lean: Lean, universe: Universe) -> NDArray[np.float64]:
    """(NL, players): taken, passed and club for every player of ``universe``."""
    size = universe.size
    taken = np.zeros(size)
    passed = np.zeros(size)
    own = np.zeros(size)
    clubs: Counter[str] = Counter()
    total = 0
    index = universe.index
    n = len(lean.drafts)
    for d in lean.drafts:
        at = np.full(size, np.inf)
        for pid in d.took:
            a = index.get(pid)
            if a is not None:
                taken[a] += 1
                own[a] += 1
                at[a] = -1.0
        for pid, number in d.others:
            a = index.get(pid)
            if a is not None:
                at[a] = number
        clubs.update(dict(d.clubs))
        total += len(d.mine)
        mine = np.asarray(d.mine)
        k = np.searchsorted(mine, universe.expected_pick(d.teams))
        reached = k < mine.size
        passed += reached & (mine[np.minimum(k, mine.size - 1)] < at)
    teams = list(universe.nfl_teams[:size])
    teams += [None] * (size - len(teams))
    known = np.array([t is not None for t in teams])
    counts = np.array([clubs.get(str(t), 0) if t is not None else 0 for t in teams], dtype=float)
    club = np.where(known, (counts - own) / max(total, 1) - 1 / 32, 0.0)
    return np.stack([taken / n, passed / n, club])


def lean_offset(
    weights: LeanWeights | None, lean: Lean | None, universe: Universe
) -> NDArray[np.float32] | None:
    """(players,) what the lean adds to each player's utility for the manager; ``None``
    when it adds nothing (no weights, no lean, or no player it touches)."""
    if weights is None or not weights.active or lean is None or not lean.drafts:
        return None
    if not leans_enabled():
        return None
    out = weights.weights @ lean_features(lean, universe)
    if not np.any(out):
        return None
    if not np.all(np.isfinite(out)):  # pragma: no cover - the inputs are finite
        raise ValueError("lean offset is not finite")
    return np.asarray(out, dtype=np.float32)


@dataclass(frozen=True)
class LeanSample:
    """One scored pick of a manager who has a lean: for fitting the weights."""

    log_probs: NDArray[np.float64]
    """(styles, players) log P(player | style), the learned styles first, any autopick
    style last, ``-inf`` for players he could not take."""
    log_mix: NDArray[np.float64]
    """(styles,) log of the manager's belief over the styles at this pick."""
    chosen: int
    features: NDArray[np.float64]
    """(NL, players) from :func:`lean_features`."""


def lean_nll(
    weights: NDArray[np.float64],
    samples: Sequence[LeanSample],
    *,
    autopick: bool,
    max_surprise: float = 12.0,
) -> float:
    """Mean negative log-likelihood of the chosen players when ``weights`` are added to
    the learned styles' utilities (the autopick style, last, gets none)."""
    if not samples:
        raise ValueError("no samples")
    total = 0.0
    for s in samples:
        lp = s.log_probs.copy()
        learned = lp.shape[0] - int(autopick)
        shifted = lp[:learned] + (weights @ s.features)[None, :]
        shifted = shifted - np.logaddexp.reduce(shifted, axis=-1, keepdims=True)
        lp[:learned] = shifted
        mixed = np.logaddexp.reduce(lp + s.log_mix[:, None], axis=0)
        total -= max(float(mixed[s.chosen]), -max_surprise)
    return total / len(samples)


def fit_lean_weights(
    samples: Sequence[LeanSample], *, autopick: bool, start: Sequence[float] = (0.0,) * NL
) -> NDArray[np.float64]:
    """Weights that minimise :func:`lean_nll` on ``samples``, each within
    +-:data:`MAX_WEIGHT`. A small, slow fit: for the check on set-aside drafts."""
    from scipy.optimize import minimize

    def loss(w: NDArray[np.float64]) -> float:
        return lean_nll(np.clip(w, -MAX_WEIGHT, MAX_WEIGHT), samples, autopick=autopick)

    found = minimize(
        loss,
        np.asarray(start, dtype=np.float64),
        method="Nelder-Mead",
        options={"xatol": 0.02, "fatol": 1e-6, "maxiter": 120},
    )
    return np.asarray(np.clip(found.x, -MAX_WEIGHT, MAX_WEIGHT))
