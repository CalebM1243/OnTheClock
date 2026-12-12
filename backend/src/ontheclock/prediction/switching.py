"""Autopick that switches on and off: is a manager at the keyboard for this pick?

The archetype model gives every manager one draft style for the whole draft, and
"autopick" is one of the styles. A manager who drafts six rounds by hand and then walks
away fits neither: his hand picks rule the autopick style out, and it takes a dozen
list picks to bring it back.

Here a manager is one of three things at each of his picks:

- **present**: he picks by his own style (one of the K learned ones, fixed for the
  draft);
- **away**: he has a style of his own but the platform picks for him now, by the
  autopick style. After each pick a present manager leaves with chance ``leave`` and an
  away one comes back with chance ``back``; a share ``away_at_start`` of them is away
  at the first pick (the late arrivals);
- **never there**: the slot is on autopick for the whole draft (an empty seat the
  platform fills, a manager who never showed up). This is the old autopick style, and
  it never comes back.

That is a two-state hidden Markov chain per learned style, next to the autopick style.
What is kept per manager is the probability of every cell (present with style k, away
with style k, never there) *at his next pick*, and one exact Bayes step updates it
after each pick: weigh every cell by how likely it made the pick, then let present and
away move once. An away manager tends to stay away, and a clear hand pick brings
"present" back at once.

Keeping "never there" apart from "away" matters: a room with empty seats and managers
who step out for two rounds has both, and one rate of coming back cannot describe the
two (fitted on such drafts it lands in between and predicts worse than no switching).

A platform may also say whether an account made the pick (Sleeper leaves ``picked_by``
empty on some picks). That is a second observation with its own fitted odds:
``no_account_never``, ``no_account_away`` and ``no_account_present`` are the chances
that a pick carries no account in each of the three cases. Fitted equal, the flag says
nothing.

With ``leave = away_at_start = 0`` nobody with a style ever leaves and this is the
fixed-style model exactly, which is what makes the two comparable on the same picks.

The rates are fitted by maximum likelihood with the styles held fixed
(:func:`fit_switching`): the styles and their shares come from the archetype fit, and
the few numbers here are then chosen so the picks (and account flags) of the fitting
drafts are most likely.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize

from ontheclock.prediction.features import logsumexp

Array = NDArray[np.float64]

MAX_SURPRISE = 50.0
"""Cap (in nats) on how much one pick can count against a cell (as for styles)."""
RATE_BOUNDS = (1e-4, 0.9)
"""Bounds on ``leave``, ``back`` and ``away_at_start`` in the fit."""
FLAG_BOUNDS = (0.01, 0.99)
"""Bounds on the account-flag odds: one flag never counts for more than a factor of 99,
so a draft whose flags mean something else (picks entered by hand after an offline
draft) can still be read from its picks."""
MIN_FLAGGED = 50
"""Fewer picks without an account than this in the fitting drafts, and the flag is not
used at all: its odds would be fitted on almost nothing."""
FIT_MAX_ITER = 80
FIT_STARTS = (
    (0.02, 0.10, 0.03, 0.90, 0.30, 0.02),
    (0.10, 0.40, 0.15, 0.60, 0.60, 0.05),
)
"""Starting points of the fit: (leave, back, away at start, then the chance of no
account if never there, if away, if present)."""

ACCOUNT, NO_ACCOUNT, UNSEEN = 1, 0, -1
"""What a pick says about who made it: an account, no account, or nothing (the platform
doesn't say, or the flag is not used)."""


@dataclass(frozen=True)
class Switching:
    """The fitted rates of the present/away chain (see the module docstring)."""

    leave: float
    """Chance a present manager is away at his next pick."""
    back: float
    """Chance an away manager is present at his next pick."""
    away_at_start: float = 0.0
    """Chance a manager with a style of his own is away at his first pick."""
    no_account_never: float = 0.5
    """Chance a pick for a manager who is never there carries no account."""
    no_account_away: float = 0.5
    """Chance an away manager's pick carries no account."""
    no_account_present: float = 0.5
    """Chance a present manager's pick carries no account."""

    def __post_init__(self) -> None:
        if not all(0.0 <= rate < 1.0 for rate in (self.leave, self.back, self.away_at_start)):
            raise ValueError("leave, back and away_at_start must be in [0, 1)")
        if not all(0.0 < odds < 1.0 for odds in self._flag_odds):
            raise ValueError("the account-flag odds must be strictly between 0 and 1")

    @property
    def _flag_odds(self) -> tuple[float, float, float]:
        return (self.no_account_never, self.no_account_away, self.no_account_present)

    @property
    def uses_flags(self) -> bool:
        return len(set(self._flag_odds)) > 1

    def to_dict(self) -> dict[str, float]:
        return {
            "leave": self.leave,
            "back": self.back,
            "away_at_start": self.away_at_start,
            "no_account_never": self.no_account_never,
            "no_account_away": self.no_account_away,
            "no_account_present": self.no_account_present,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Switching:
        return cls(
            leave=float(data["leave"]),
            back=float(data["back"]),
            away_at_start=float(data.get("away_at_start", 0.0)),
            no_account_never=float(data.get("no_account_never", 0.5)),
            no_account_away=float(data.get("no_account_away", 0.5)),
            no_account_present=float(data.get("no_account_present", 0.5)),
        )


FIXED = Switching(leave=0.0, back=0.0)
"""Nobody with a style of his own is ever away: the fixed-style model."""


def _log(value: float) -> float:
    return math.log(value) if value > 0 else -math.inf


def start(log_prior: Array, switching: Switching = FIXED) -> Array:
    """The belief before a manager's first pick, from log-probabilities over the K
    styles and autopick (last): ``(2K + 1,)`` log-probabilities of present with each
    style, away with each style, and never there (the autopick share). Works on one
    manager or on a batch, one row each."""
    log_prior = np.asarray(log_prior, dtype=np.float64)
    log_prior = log_prior - logsumexp(log_prior, axis=-1, keepdims=True)
    styles = log_prior[..., :-1]
    return np.concatenate(
        [
            styles + _log(1.0 - switching.away_at_start),
            styles + _log(switching.away_at_start),
            log_prior[..., -1:],
        ],
        axis=-1,
    )


def _styles(belief: Array) -> int:
    return int(belief.shape[-1] - 1) // 2


def weights(belief: Array) -> Array:
    """``(..., K + 1)`` log-weights of the K styles and autopick for the next pick."""
    k = _styles(belief)
    off_the_list = logsumexp(belief[..., k:], axis=-1)
    return np.concatenate([belief[..., :k], off_the_list[..., None]], axis=-1)


def held(belief: Array, *, present: bool) -> Array:
    """``belief`` with the manager known to be at the keyboard (``present``) or known
    to be on autopick. Present keeps what his picks said about his style, whichever
    cell it sat in; if they left no style any weight, the result has none either (the
    caller falls back on the shares). On autopick, everything goes to "never there":
    the user said so, and it holds until he says otherwise."""
    k = _styles(belief)
    out = np.full_like(belief, -np.inf)
    if present:
        with np.errstate(invalid="ignore"):
            style = np.logaddexp(belief[:k], belief[k : 2 * k])
        total = logsumexp(style)
        out[:k] = style - total if np.isfinite(total) else -np.inf
    else:
        out[-1] = 0.0
    return out


def away_probability(belief: Array) -> float:
    """Chance the platform makes the manager's next pick (away or never there)."""
    return float(np.exp(logsumexp(belief[_styles(belief) :]) - logsumexp(belief)))


def never_probability(belief: Array) -> float:
    """Chance the manager is on autopick for the whole draft."""
    return float(np.exp(belief[-1] - logsumexp(belief)))


def _flag_terms(
    switching: Switching, flags: NDArray[np.int64] | None
) -> tuple[Array, Array, Array]:
    """Log-odds each case gives the picks' account flags: (present, away, never)."""
    if flags is None or not switching.uses_flags:
        zero = np.zeros(() if flags is None else flags.shape)
        return zero, zero, zero
    out = []
    for no_account in (
        switching.no_account_present,
        switching.no_account_away,
        switching.no_account_never,
    ):
        term = np.where(flags == NO_ACCOUNT, math.log(no_account), math.log1p(-no_account))
        out.append(np.where(flags == UNSEEN, 0.0, term))
    return out[0], out[1], out[2]


def step(
    belief: Array,
    evidence: Array,
    switching: Switching,
    flags: NDArray[np.int64] | None = None,
) -> tuple[Array, Array]:
    """One pick: ``(belief at the manager's following pick, log-likelihood of what was
    seen)``.

    ``belief`` is ``(..., 2K + 1)``, ``evidence`` ``(..., K + 1)`` the log-probability
    each style (autopick last) gave the pick, ``flags`` ``(...,)`` of :data:`ACCOUNT`,
    :data:`NO_ACCOUNT` or :data:`UNSEEN` (``None``: unseen). Works on one manager or on
    a batch of them."""
    k = _styles(belief)
    evidence = np.maximum(evidence, -MAX_SURPRISE)
    present_flag, away_flag, never_flag = _flag_terms(switching, flags)
    by_list = evidence[..., -1]
    present = belief[..., :k] + evidence[..., :-1] + np.asarray(present_flag)[..., None]
    away = belief[..., k : 2 * k] + (by_list + away_flag)[..., None]
    never = belief[..., 2 * k :] + (by_list + never_flag)[..., None]
    seen = logsumexp(np.concatenate([present, away, never], axis=-1), axis=-1)
    present = present - seen[..., None]
    away = away - seen[..., None]
    never = never - seen[..., None]
    stay, leave = _log(1.0 - switching.leave), _log(switching.leave)
    remain, back = _log(1.0 - switching.back), _log(switching.back)
    with np.errstate(invalid="ignore"):  # -inf + -inf inside logaddexp is fine
        to_present = np.logaddexp(present + stay, away + back)
        to_away = np.logaddexp(present + leave, away + remain)
    return np.concatenate([to_present, to_away, never], axis=-1), np.asarray(seen)


@dataclass(frozen=True)
class Sequences:
    """Picks grouped by (draft, team) in pick order, for the forward pass."""

    order: NDArray[np.int64]
    """Row order that sorts the picks by unit, keeping each unit's picks in order."""
    unit: NDArray[np.int64]
    """(N,) unit of each sorted row."""
    position: NDArray[np.int64]
    """(N,) 0 for a unit's first pick, 1 for its second, and so on."""
    n_units: int

    @classmethod
    def of(cls, unit: NDArray[np.int64], n_units: int) -> Sequences:
        order = np.argsort(unit, kind="stable")
        sorted_unit = unit[order]
        first = np.searchsorted(sorted_unit, sorted_unit, side="left")
        return cls(order, sorted_unit, np.arange(len(unit)) - first, n_units)


@dataclass(frozen=True)
class Forward:
    pick_log_prob: Array
    """(N,) log P(pick | the manager's earlier picks and flags), in the caller's row
    order."""
    seen_log_likelihood: float
    """Sum over picks of log P(pick and its flag | earlier ones): the fit's objective."""
    away_before: Array
    """(N,) chance the platform made the pick (the manager away or never there), judged
    from his earlier picks."""


def forward(
    log_probs: Array,
    sequences: Sequences,
    log_prior: Array,
    switching: Switching,
    flags: NDArray[np.int64] | None = None,
) -> Forward:
    """Run every unit's picks through :func:`step`. ``log_probs`` is ``(N, K + 1)``: the
    log-probability each style (autopick last) gave each pick. ``log_prior`` is the
    starting point of every unit, or ``(n_units, K + 1)`` with one row per unit."""
    n = log_probs.shape[0]
    first = start(log_prior, switching)
    belief = np.broadcast_to(first, (sequences.n_units, first.shape[-1])).copy()
    pick_lp = np.zeros(n)
    away_before = np.zeros(n)
    total = 0.0
    position = sequences.position
    for t in range(int(position.max()) + 1 if n else 0):
        at = np.flatnonzero(position == t)
        rows = sequences.order[at]
        units = sequences.unit[at]
        now = belief[units]
        evidence = np.maximum(log_probs[rows], -MAX_SURPRISE)
        mix = weights(now)
        pick_lp[rows] = logsumexp(mix + evidence, axis=1)
        away_before[rows] = np.exp(mix[:, -1] - logsumexp(mix, axis=1))
        following, seen = step(now, evidence, switching, None if flags is None else flags[rows])
        belief[units] = following
        total += float(seen.sum())
    return Forward(pick_lp, total, away_before)


def _logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def _expit(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


@dataclass(frozen=True)
class SwitchingFit:
    switching: Switching
    log_likelihood: float
    """Mean per-pick log-likelihood of the fitting picks (and flags, when used)."""
    flagged: int
    """Picks without an account in the fitting drafts."""
    converged: bool


def fit_switching(
    log_probs: Array,
    sequences: Sequences,
    log_prior: Array,
    flags: NDArray[np.int64] | None = None,
) -> SwitchingFit:
    """The rates that make the picks most likely, with the styles held fixed.

    A bounded quasi-Newton search from :data:`FIT_STARTS` over the six numbers (three
    when the flag is not used), at most :data:`FIT_MAX_ITER` steps each."""
    n = max(log_probs.shape[0], 1)
    flagged = 0 if flags is None else int(np.sum(flags == NO_ACCOUNT))
    use_flags = flags is not None and flagged >= MIN_FLAGGED
    used = flags if use_flags else None
    bounds = [tuple(_logit(b) for b in RATE_BOUNDS)] * 3
    if use_flags:
        bounds += [tuple(_logit(b) for b in FLAG_BOUNDS)] * 3

    def unpack(theta: Array) -> Switching:
        return Switching(*(_expit(float(x)) for x in theta))

    def loss(theta: Array) -> float:
        result = forward(log_probs, sequences, log_prior, unpack(theta), used)
        return float(-result.seen_log_likelihood / n)

    best = None
    for start_point in FIT_STARTS:
        x0 = np.array([_logit(p) for p in start_point[: len(bounds)]])
        result = minimize(
            loss, x0, method="L-BFGS-B", bounds=bounds, options={"maxiter": FIT_MAX_ITER}
        )
        if best is None or result.fun < best.fun:
            best = result
    if best is None:  # pragma: no cover - FIT_STARTS is not empty
        raise RuntimeError("no starting point for the switching fit")
    return SwitchingFit(
        switching=unpack(best.x),
        log_likelihood=-float(best.fun),
        flagged=flagged,
        converged=bool(best.success),
    )


def flags_of(account_known: NDArray[np.bool_] | None) -> NDArray[np.int64] | None:
    """Account flags from "an account made the pick" per pick (``None``: not told)."""
    if account_known is None:
        return None
    return np.where(account_known, ACCOUNT, NO_ACCOUNT).astype(np.int64)


__all__ = [
    "ACCOUNT",
    "FIXED",
    "NO_ACCOUNT",
    "UNSEEN",
    "Forward",
    "Sequences",
    "Switching",
    "SwitchingFit",
    "away_probability",
    "fit_switching",
    "flags_of",
    "forward",
    "never_probability",
    "start",
    "step",
    "weights",
]
