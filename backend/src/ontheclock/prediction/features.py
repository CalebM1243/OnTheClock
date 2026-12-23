"""Features for the pick-choice models.

A player's utility for the team on the clock is linear in three blocks of features:

* **alt** (per player): the player's value at this pick, from ADP: the log ratio of the
  pick ADP expects them at to the current pick (with hinges, so the effect can bend),
  the same gap in rounds, and how much drafts disagree about them.
  Then the same gap in units of the player's own spread (``z``: two picks past ADP
  is a long way for a player every draft takes at the same spot and nothing for one
  drafts disagree on), with hinges, and the value and round numbers times the spread
  (:data:`SPREAD_NAMES`).
* **group** (per position group, for the picking team): everything that is the same for
  all players of one position: a position intercept, the stage of the draft, lineup
  need, how many the team already has, the team's current streak, how long since it
  took the position, league-wide runs, and how much of the position is left at the top
  of the board. Lineup need, the wait and the league-wide run have one weight for all
  positions and one more per position (:data:`STATE_BY_GROUP`), and a third per
  position that grows with the stage of the draft (:data:`STATE_BY_STAGE`).
* **rank** (per player): the player's rank among the players still available, by ADP.
* **slope** (per player): the alt features again, once per position group (a kicker
  past his ADP is not a running back past his), and the three raw value numbers times
  the stage of the draft (a reach means something else in round 2 than in round 12).
  These only change the weights the alt features get: at one pick, every player of a
  position has the same ones (:meth:`Weights.alt_by_group`).
  Last in the block, the same three numbers times state features of the player's
  position (:data:`CROSS_STATE`): those do differ from run to run
  (:func:`cross_utility`).

``utility = alt @ wa[player's group] + (group @ wg)[player's group] + rank @ wr``.
Keeping the blocks apart is what makes simulating 10,000 drafts fast: nothing has
runs x players x features.

The alt features are derived from three raw numbers per player (:func:`alt_raw`), so
training stores those and expands the hinges on the fly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.state import BatchState, DraftSpec, lineup_need
from ontheclock.prediction.universe import G, Universe

Array = NDArray[np.float64]

VALUE_KNOTS = (-1.0, -0.5, 0.0, 0.5, 1.0)
VALUE_CLIP = 3.0
ROUNDS_CLIP = (-4.0, 8.0)
LATE_PROGRESS = 0.75
"""Draft progress past which the per-position ``late`` feature starts to rise (kickers
and defenses go in the last rounds, more sharply than a quadratic can follow)."""

Z_KNOTS = (-2.0, -1.0, 0.0, 1.0, 2.0)
Z_CLIP = 4.0
SPREAD_NAMES: tuple[str, ...] = (
    "z",
    *(f"z_hinge_{k:+.1f}" for k in Z_KNOTS),
    "value_x_spread",
    *(f"value_hinge_{k:+.1f}_x_spread" for k in VALUE_KNOTS),
    "rounds_x_spread",
    "rounds_hinge_0_x_spread",
)
ALT_NAMES: tuple[str, ...] = (
    "value",
    *(f"value_hinge_{k:+.1f}" for k in VALUE_KNOTS),
    "rounds",
    "rounds_hinge_0",
    "log_rel_spread",
    *SPREAD_NAMES,
)
RANK_NAMES: tuple[str, ...] = ("log_rank", "rank1", "rank_le3", "rank_le10", "log_rank_past10")
_PER_GROUP = (
    "intercept",
    "progress",
    "progress2",
    "late",
    "final_two_rounds",
    "has_starters",
    "has_starters_x_progress",
    "saturation",
    "two_spare",
    "run6",
    "board_share",
    "board_one",
    "board_none",
)
_SHARED = (
    "open_dedicated",
    "open_flex",
    "streak1",
    "streak2",
    "streak3",
    "streak4",
    "streak5plus",
    "log_picks_since",
    "never_taken",
    "run12_share",
    "superflex_qb",
    "no_slot",
)
STATE_NAMES: tuple[str, ...] = (
    "open_dedicated",
    "open_flex",
    "log_picks_since",
    "never_taken",
    "run12_share",
    "no_slot",
)
"""The shared features that also get a weight per position group: an open starting
slot, a long wait or a run does not mean the same for a quarterback, a running back
and a kicker. (Not the streaks: per position they measured no gain. ``superflex_qb``
is a quarterback feature already.)"""
STATE_BY_GROUP: tuple[str, ...] = tuple(f"{name}_g{g}" for name in STATE_NAMES for g in range(G))
STATE_BY_STAGE: tuple[str, ...] = tuple(
    f"{name}_x_progress_g{g}" for name in STATE_NAMES for g in range(G)
)
"""The same per-position state features times the draft's progress: an open starting
slot at quarterback pulls differently in round 2 than in round 12, and a long wait for
a kicker means little until the end. (Not the streaks: by stage they measured a loss.)"""
GROUP_NAMES: tuple[str, ...] = (
    *(f"{name}_g{g}" for name in _PER_GROUP for g in range(G)),
    *_SHARED,
    *STATE_BY_GROUP,
    *STATE_BY_STAGE,
)

STAGE_NAMES: tuple[str, ...] = ("value", "rounds", "log_rel_spread")
"""The alt features that also get a weight times the draft's progress."""
STAGE_COLUMNS: tuple[int, ...] = tuple(ALT_NAMES.index(name) for name in STAGE_NAMES)
CROSS_STATE: tuple[str, ...] = (
    "board_share",
    "board_one",
    "board_none",
    "open_dedicated",
    "open_flex",
    "no_slot",
)
"""What the same three numbers are also weighed by, for the player's position: what
the top of the board holds of it, and whether the team still has a slot for it. A
position that is running out, or a starting slot still open, changes how far a manager
reaches."""
SLOPE_NAMES: tuple[str, ...] = (
    *(f"{name}_g{g}" for g in range(G) for name in ALT_NAMES),
    *(f"{name}_x_progress" for name in STAGE_NAMES),
    *(f"{name}_x_{state}" for name in STAGE_NAMES for state in CROSS_STATE),
)

FA = len(ALT_NAMES)
FG = len(GROUP_NAMES)
FR = len(RANK_NAMES)
FS = len(SLOPE_NAMES)
FT = len(STAGE_NAMES)
FX = FT * len(CROSS_STATE)
_OWN_SLOPES = slice(0, G * FA)
_STAGE_SLOPES = slice(G * FA, G * FA + FT)
CROSS_SLOPES = slice(G * FA + FT, FS)
"""Where the weights of value x state sit in a slope block: one row of
``len(CROSS_STATE)`` per stage feature."""
N_FEATURES = FA + FG + FR + FS
FEATURE_NAMES: tuple[str, ...] = (*ALT_NAMES, *GROUP_NAMES, *RANK_NAMES, *SLOPE_NAMES)
ALT_BLOCK = slice(0, FA)
GROUP_BLOCK = slice(FA, FA + FG)
RANK_BLOCK = slice(FA + FG, FA + FG + FR)
SLOPE_BLOCK = slice(FA + FG + FR, N_FEATURES)

BOARD_FEATURES = ("board_share", "board_one", "board_none")
ADDED_FEATURES: frozenset[str] = frozenset(
    (
        *(f"{name}_g{g}" for name in BOARD_FEATURES for g in range(G)),
        *SLOPE_NAMES,
        *STATE_BY_GROUP,
        *STATE_BY_STAGE,
        *SPREAD_NAMES,
    )
)
"""Features added after models were already in use. A model file without them is read
with their weights at zero (see ``models._weights``), so the models on a server keep
working until the next retrain puts fitted ones in their place."""

_LOG10 = float(np.log(10.0))


def group_feature_index(name: str, group: int | None = None) -> int:
    """Column of a group feature: ``group_feature_index("has_starters", 0)`` or
    ``group_feature_index("no_slot")``."""
    return GROUP_NAMES.index(name if group is None else f"{name}_g{group}")


@dataclass(frozen=True)
class Weights:
    """Weights of one choice model (or one archetype)."""

    alt: Array
    group: Array
    rank: Array
    slope: Array = field(default_factory=lambda: np.zeros(FS))

    def __post_init__(self) -> None:
        shapes = (self.alt.shape, self.group.shape, self.rank.shape, self.slope.shape)
        if shapes != ((FA,), (FG,), (FR,), (FS,)):
            raise ValueError("weight blocks have the wrong shapes")

    @classmethod
    def from_vector(cls, theta: Array) -> Weights:
        theta = np.asarray(theta, dtype=np.float64)
        if theta.shape != (N_FEATURES,):
            raise ValueError(f"expected {N_FEATURES} weights, got {theta.shape}")
        return cls(
            theta[ALT_BLOCK].copy(),
            theta[GROUP_BLOCK].copy(),
            theta[RANK_BLOCK].copy(),
            theta[SLOPE_BLOCK].copy(),
        )

    @classmethod
    def zeros(cls) -> Weights:
        return cls.from_vector(np.zeros(N_FEATURES))

    def vector(self) -> Array:
        return np.concatenate([self.alt, self.group, self.rank, self.slope])

    def alt_by_group(self, progress: float) -> Array:
        """(G, FA) the weights the alt features get for a player of each position
        group, ``progress`` of the way through the draft."""
        return alt_weights_by_group(self.alt, self.slope, progress)

    def named(self) -> dict[str, float]:
        return dict(zip(FEATURE_NAMES, (float(x) for x in self.vector()), strict=True))


def alt_weights_by_group[F: np.floating](
    alt: NDArray[F], slope: NDArray[F], progress: float
) -> NDArray[F]:
    """(..., G, FA) from alt weights (..., FA) and slope weights (..., FS): the shared
    weight of each alt feature, plus the position's own, plus ``progress`` times the
    stage weight of the three raw value numbers."""
    shared = alt.copy()
    shared[..., STAGE_COLUMNS] += alt.dtype.type(progress) * slope[..., _STAGE_SLOPES]
    own = slope[..., _OWN_SLOPES].reshape(*slope.shape[:-1], G, FA)
    return np.asarray(shared[..., None, :] + own)


def _cross_columns() -> tuple[NDArray[np.intp], NDArray[np.intp]]:
    """For every (group, state): the row and column of ``group_features`` to read."""
    rows = np.repeat(np.arange(G), len(CROSS_STATE))
    cols = [
        GROUP_NAMES.index(f"{name}_g{g}" if name in _PER_GROUP else name)
        for g in range(G)
        for name in CROSS_STATE
    ]
    return rows, np.asarray(cols, dtype=np.intp)


_CROSS_ROWS, _CROSS_COLS = _cross_columns()


def cross_state[F: np.floating](group_f: NDArray[F]) -> NDArray[F]:
    """(..., G, len(CROSS_STATE)) from group features (..., G, FG): each position's
    own values of the :data:`CROSS_STATE` features."""
    picked = group_f[..., _CROSS_ROWS, _CROSS_COLS]
    return np.asarray(picked.reshape(*group_f.shape[:-2], G, len(CROSS_STATE)))


def cross_utility(raw: AltRaw, slope: Array, state: Array, groups: NDArray[np.int64]) -> Array:
    """(runs, players): what the value x state weights add to every player's utility.
    ``slope`` is one style's slope block (FS,), or one per run (runs, FS); ``state``
    is :func:`cross_state` of the picking team's group features, (runs, G, states)."""
    w = slope[..., CROSS_SLOPES].reshape(*slope.shape[:-1], FT, len(CROSS_STATE))
    by_group = np.einsum("rts,rgs->rgt" if w.ndim == 3 else "ts,rgs->rgt", w, state)
    numbers = np.stack([raw.value, raw.rounds, raw.rel_spread])  # (FT, P)
    # One matrix product: every player's numbers sit in the rows of his own group.
    in_group = groups[None, :] == np.arange(G)[:, None]  # (G, P)
    spread_out = (in_group[:, None, :] * numbers[None, :, :]).reshape(G * FT, -1)
    return np.asarray(by_group.reshape(-1, G * FT) @ spread_out)


def draft_progress(spec: DraftSpec, pick_no: int) -> float:
    """How far into the draft overall pick ``pick_no`` is: 0 at the first pick, 1 at
    the last."""
    return (pick_no - 1) / max(spec.total_picks - 1, 1)


# ------------------------------------------------------------------ alt block


@dataclass(frozen=True)
class AltRaw:
    """The three numbers per player the alt features are built from."""

    value: Array
    """log(pick ADP expects the player at / current pick), clipped. Above 0 = a reach."""
    rounds: Array
    """The same gap in rounds: (expected pick - current pick) / teams, clipped."""
    rel_spread: Array
    """log(ADP spread / expected pick), clipped."""


def alt_raw(universe: Universe, spec: DraftSpec, pick_no: int) -> AltRaw:
    """Raw value numbers for every player in the universe at ``pick_no``."""
    expected = universe.expected_pick(spec.teams)
    value = np.clip(np.log(expected / pick_no), -VALUE_CLIP, VALUE_CLIP)
    rounds = np.clip((expected - pick_no) / spec.teams, *ROUNDS_CLIP)
    rel_spread = np.clip(np.log(universe.spread(spec.teams) / expected + 1e-3), -5.0, 2.0)
    return AltRaw(value, rounds, rel_spread)


def alt_features[F: np.floating](
    value: NDArray[F], rounds: NDArray[F], rel_spread: NDArray[F]
) -> NDArray[F]:
    """(..., FA) features from the raw numbers (keeps their dtype)."""
    zero = value.dtype.type(0)
    cols = [value]
    cols += [np.maximum(value - value.dtype.type(k), zero) for k in VALUE_KNOTS]
    cols += [rounds, np.maximum(rounds, zero), rel_spread]
    z = spread_gap(value, rel_spread)
    cols += [z, *(np.maximum(z - value.dtype.type(k), zero) for k in Z_KNOTS)]
    cols += [col * rel_spread for col in cols[: 3 + len(VALUE_KNOTS)]]
    return np.stack(cols, axis=-1)


def spread_gap[F: np.floating](value: NDArray[F], rel_spread: NDArray[F]) -> NDArray[F]:
    """How far past (negative) or short of (positive) his ADP a player is at this pick,
    in units of how much drafts disagree about him: ``(expected - pick) / spread``,
    from the two raw numbers, clipped."""
    one = value.dtype.type(1)
    z = (one - np.exp(-value)) / np.exp(rel_spread)
    clipped: NDArray[F] = np.clip(z, -value.dtype.type(Z_CLIP), value.dtype.type(Z_CLIP))
    return clipped


def alt_features_by_feature(
    value: NDArray[np.float32], rounds: NDArray[np.float32], rel_spread: NDArray[np.float32]
) -> NDArray[np.float32]:
    """The same numbers as :func:`alt_features`, laid out (FA, cells): one row per
    feature, each written in one sweep. Training builds these for every pass over the
    data, and this layout is several times cheaper to fill. Keep the two in step (a
    test compares them)."""
    v, r = value.reshape(-1), rounds.reshape(-1)
    out = np.empty((FA, v.shape[0]), dtype=np.float32)
    out[0] = v
    for row, knot in enumerate(VALUE_KNOTS, start=1):
        np.subtract(v, np.float32(knot), out=out[row])
        np.maximum(out[row], 0.0, out=out[row])
    first = 1 + len(VALUE_KNOTS)
    out[first] = r
    np.maximum(r, 0.0, out=out[first + 1])
    s = rel_spread.reshape(-1)
    out[first + 2] = s
    at = first + 3
    out[at] = spread_gap(v, s)
    for row, knot in enumerate(Z_KNOTS, start=at + 1):
        np.subtract(out[at], np.float32(knot), out=out[row])
        np.maximum(out[row], 0.0, out=out[row])
    at += 1 + len(Z_KNOTS)
    np.multiply(out[: first + 2], s[None, :], out=out[at:])
    return out


def alt_utility(raw: AltRaw, by_group: Array, groups: NDArray[np.int64]) -> Array:
    """The alt features' part of every player's utility, from the weights each position
    group gets at this pick (:meth:`Weights.alt_by_group`): (players,) for weights
    (G, FA), or (K, players) for the weights of K styles (K, G, FA). ``groups``: each
    player's position group."""
    features = alt_features(raw.value, raw.rounds, raw.rel_spread)  # (P, FA)
    return np.asarray(np.einsum("pf,...pf->...p", features, by_group[..., groups, :]))


# ----------------------------------------------------------------- rank block


def rank_features(ranks: NDArray[np.int64]) -> Array:
    """(..., FR) from ranks among available players (1 = best ADP still there)."""
    r = np.maximum(ranks, 1).astype(np.float64)
    log_r = np.log(r)
    return np.stack(
        [log_r, r == 1, r <= 3, r <= 10, np.maximum(log_r - _LOG10, 0.0)], axis=-1
    ).astype(np.float64)


def rank_utility(ranks: NDArray[np.int64], w: Array) -> Array:
    """``rank_features(ranks) @ w`` without materializing the features. ``w`` is (FR,)
    or (runs, FR) for per-run weights with ``ranks`` of shape (runs, players)."""
    r = np.maximum(ranks, 1).astype(np.float64)
    log_r = np.log(r)
    w = np.asarray(w)
    c = [w[..., i : i + 1] for i in range(FR)] if w.ndim == 2 else list(w)
    u = c[0] * log_r + c[4] * np.maximum(log_r - _LOG10, 0.0)
    u += c[1] * (r == 1) + c[2] * (r <= 3) + c[3] * (r <= 10)
    return np.asarray(u)


# ---------------------------------------------------------------- group block


def board_counts(state: BatchState, groups_of: NDArray[np.int64]) -> NDArray[np.int64]:
    """(runs, G): how many players of each position group are among the best
    ``spec.teams`` players still on the board (one round's worth, by ADP: the players
    are in ADP order). What a manager sees at the top of the room's list."""
    available = state.available
    size = available.shape[1]
    reach = state.spec.teams
    # With u players gone, the best ``reach`` left are among the first u + reach: the
    # rest of the board is not looked at (this runs for every simulated pick).
    gone = size - int(available.sum(axis=1).min())
    near = available[:, : min(size, gone + reach)]
    top = near & (np.cumsum(near, axis=1, dtype=np.int32) <= reach)
    one_hot = (groups_of[: near.shape[1], None] == np.arange(G)[None, :]).astype(np.float32)
    return np.asarray(np.rint(top.astype(np.float32) @ one_hot).astype(np.int64))


def _room_columns(state: BatchState, groups_of: NDArray[np.int64]) -> tuple[NDArray[Any], ...]:
    """The per-position columns that describe the room, not the team, each (runs, G):
    how many of the last six picks took the position, then the board features (the
    position's share of the best round's worth left, whether exactly one of it is
    among them, and whether none is)."""
    groups = np.arange(G)
    made = state.picks_made
    window = state.recent.shape[1]
    idx6 = [(made - 1 - i) % window for i in range(min(6, made))]
    recent6 = state.recent[:, idx6] if idx6 else np.full((state.runs, 0), -1)
    run6 = (recent6[:, :, None] == groups[None, None, :]).sum(axis=1)
    board = board_counts(state, groups_of)
    return run6, board / state.spec.teams, board == 1, board == 0


def group_features(
    state: BatchState, team: int, pick_no: int, groups_of: NDArray[np.int64]
) -> Array:
    """(runs, G, FG) for ``team`` picking at overall pick ``pick_no``. ``groups_of``:
    each player's position group (:attr:`Universe.group`)."""
    spec = state.spec
    runs = state.runs
    counts = state.counts[:, team, :]
    need = lineup_need(spec, counts)
    groups = np.arange(G)
    out = np.zeros((runs, G, FG))
    col = 0

    def per_group(values: NDArray[Any] | float) -> None:
        nonlocal col
        out[:, groups, col + groups] = values
        col += G

    by_group: list[NDArray[Any]] = []  # the shared columns that are repeated per group

    def shared(values: NDArray[Any]) -> None:
        nonlocal col
        out[:, :, col] = values
        if _SHARED[col - len(_PER_GROUP) * G] in STATE_NAMES:
            by_group.append(values)
        col += 1

    progress = draft_progress(spec, pick_no)
    rounds_left = spec.rounds - ((pick_no - 1) // spec.teams + 1)
    ded = spec.dedicated[None, :]
    has_starters = ((counts >= ded) & (ded > 0)).astype(np.float64)

    per_group(1.0)
    per_group(progress)
    per_group(progress * progress)
    per_group(max(progress - LATE_PROGRESS, 0.0) / (1.0 - LATE_PROGRESS))
    per_group(float(rounds_left <= 1))
    per_group(has_starters)
    per_group(has_starters * progress)
    per_group(np.minimum(counts / (ded + 1.0), 3.0))
    per_group((counts >= ded + 2).astype(np.float64))
    for column in _room_columns(state, groups_of):
        per_group(column)

    shared(np.minimum(need.open_dedicated, 2) / 2.0)
    shared(np.minimum(need.open_flex, 2) / 2.0)
    streak = np.where(
        state.last_group[:, team, None] == groups[None, :],
        state.run_length[:, team, None],
        0,
    )
    for length in range(1, 5):
        shared(streak == length)
    shared(streak >= 5)
    own = state.own_picks[:, team, None]
    last = state.last_pick_of_group[:, team, :]
    never = last < 0
    shared(np.log1p(np.where(never, own + 1, own - last)))
    shared(never)
    shared((state.recent[:, :, None] == groups[None, None, :]).sum(axis=1) / state.recent.shape[1])
    out[:, 0, col] = float(spec.superflex)
    col += 1
    shared((need.open_dedicated + need.open_flex == 0) & (need.open_bench[:, None] == 0))
    for values in (*by_group, *(values * progress for values in by_group)):
        per_group(values)
    if col != FG:  # pragma: no cover - guards against a names/columns mismatch
        raise AssertionError("group feature columns out of step with GROUP_NAMES")
    return out


class GroupWeights:
    """The group block's weights of every style, cut up by feature (see
    :func:`group_effects`): ``per[name]`` is (styles, G); ``shared[name]`` is (styles, 1),
    or for the state features a pair (shared + per position, times progress), both
    (styles, G)."""

    def __init__(self, wg: Array) -> None:
        def at(name: str) -> int:
            return GROUP_NAMES.index(name)

        self.per = {n: wg[:, at(f"{n}_g0") : at(f"{n}_g0") + G] for n in _PER_GROUP}
        self.shared: dict[str, Any] = {n: wg[:, at(n)][:, None] for n in _SHARED}
        for n in STATE_NAMES:
            self.shared[n] = (
                self.shared[n] + wg[:, at(f"{n}_g0") : at(f"{n}_g0") + G],
                wg[:, at(f"{n}_x_progress_g0") : at(f"{n}_x_progress_g0") + G],
            )


def group_effects(
    state: BatchState,
    team: int,
    pick_no: int,
    groups_of: NDArray[np.int64],
    weights: GroupWeights,
    arch: NDArray[np.int64],
) -> tuple[Array, Array]:
    """What ``group_features(...) @ wg[arch]`` gives (up to float64 rounding from adding
    in another order; the pick simulation rounds it to float32), (runs, G), without building the
    (runs, G, FG) table (nearly all zeros): each feature's value times the weight of the
    run's style and position, added up directly. Also the :data:`CROSS_STATE` values,
    (runs, G, len(CROSS_STATE)), which :func:`cross_utility` needs (they equal
    ``cross_state(group_features(...))``)."""
    spec = state.spec
    counts = state.counts[:, team, :]
    need = lineup_need(spec, counts)
    groups = np.arange(G)
    per, sh = weights.per, weights.shared
    progress = draft_progress(spec, pick_no)
    rounds_left = spec.rounds - ((pick_no - 1) // spec.teams + 1)
    ded = spec.dedicated[None, :]
    base = (
        per["intercept"]
        + progress * per["progress"]
        + progress * progress * per["progress2"]
        + max(progress - LATE_PROGRESS, 0.0) / (1.0 - LATE_PROGRESS) * per["late"]
        + float(rounds_left <= 1) * per["final_two_rounds"]
    ).copy()
    base[:, 0] += float(spec.superflex) * sh["superflex_qb"][:, 0]
    u = base[arch]
    has = (counts >= ded) & (ded > 0)
    u += (per["has_starters"] + progress * per["has_starters_x_progress"])[arch] * has
    u += per["saturation"][arch] * np.minimum(counts / (ded + 1.0), 3.0)
    u += per["two_spare"][arch] * (counts >= ded + 2)
    room = _room_columns(state, groups_of)
    for name, value in zip(("run6", "board_share", "board_one", "board_none"), room, strict=True):
        u += per[name][arch] * value
    open_ded = np.minimum(need.open_dedicated, 2) / 2.0
    open_flex = np.minimum(need.open_flex, 2) / 2.0
    streak = np.where(
        state.last_group[:, team, None] == groups[None, :], state.run_length[:, team, None], 0
    )
    streak_w = np.concatenate(
        [
            np.zeros((len(per["intercept"]), 1)),
            *[sh[f"streak{i}"] for i in range(1, 5)],
            sh["streak5plus"],
        ],
        axis=1,
    )
    u += streak_w[arch[:, None], np.minimum(streak, 5)]
    own = state.own_picks[:, team, None]
    last = state.last_pick_of_group[:, team, :]
    never = last < 0
    no_slot = (need.open_dedicated + need.open_flex == 0) & (need.open_bench[:, None] == 0)
    for name, value in (
        ("open_dedicated", open_ded),
        ("open_flex", open_flex),
        ("log_picks_since", np.log1p(np.where(never, own + 1, own - last))),
        ("never_taken", never),
        (
            "run12_share",
            (state.recent[:, :, None] == groups[None, None, :]).sum(axis=1) / state.recent.shape[1],
        ),
        ("no_slot", no_slot),
    ):
        a, b = sh[name]
        u += (a + progress * b)[arch] * value
    cross = np.stack([room[1], room[2], room[3], open_ded, open_flex, no_slot], axis=-1)
    return u, cross.astype(np.float64)


# -------------------------------------------------------------------- helpers


def logsumexp(a: Array, axis: int = -1, keepdims: bool = False) -> Array:
    """Log-sum-exp that tolerates slices of all ``-inf`` (returns ``-inf`` for them)."""
    m = np.max(a, axis=axis, keepdims=True)
    m_safe = np.where(np.isfinite(m), m, 0.0)
    with np.errstate(divide="ignore"):
        out = np.log(np.sum(np.exp(a - m_safe), axis=axis, keepdims=True)) + m_safe
    return np.asarray(out if keepdims else np.squeeze(out, axis=axis))


def utilities(
    weights: Weights,
    raw: AltRaw,
    group_f: Array,
    ranks: NDArray[np.int64],
    groups: NDArray[np.int64],
    available: NDArray[np.bool_],
    progress: float,
) -> Array:
    """(runs, players) utilities, ``-inf`` for unavailable players. ``progress``: see
    :func:`draft_progress`."""
    u_alt = alt_utility(raw, weights.alt_by_group(progress), groups)  # (P,)
    u_cross = cross_utility(raw, weights.slope, cross_state(group_f), groups)  # (R, P)
    u_group = group_f @ weights.group  # (R, G)
    u_rank = rank_utility(ranks, weights.rank)  # (R, P)
    u = u_alt[None, :] + u_cross + u_group[:, groups] + u_rank
    return np.where(available, u, -np.inf)
