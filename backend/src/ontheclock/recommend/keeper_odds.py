"""Fitting and checking the keeper calculator's numbers on real drafts
(``ontheclock keepers fit``; :mod:`ontheclock.recommend.keepers` uses the results).

Three steps, each fitted on some seasons and checked on a later one:

1. **Who lasts** (:data:`~ontheclock.recommend.keepers.PLAYER_ODDS`). For sampled picks
   ``n`` of each snake draft, every player Sleeper's ADP list (for the draft's format,
   from the season's projections payload) places within :data:`WINDOW` of ``n`` is an
   example, labelled 1 if he was still on the board at pick ``n`` (taken at ``n`` or
   later, or never). Keeper picks are not examples. The four numbers of
   :class:`~ontheclock.recommend.keepers.Odds` minimise the log loss.
2. **The best player left.** At sampled picks of keeper-league drafts, the expected
   best (by the calculator's value, in the draft's lineup and scoring, from the
   season's projections) against the value of the best player really left there (not
   kept, not taken before), and the least-squares line between them: a check on the
   odds. It is **not** the pick's worth: used as that, it priced picks about 31 points
   too high, because a pick's player adds less to a finished team than he is worth
   alone. ``WORTH_SCALE`` comes from replayed drafts instead (docs/KEEPERS.md).
3. **Does surplus predict?** For every player kept in those drafts (a keeper pick: the
   round he cost), the surplus the calculator gives him against the surplus he really
   had: his value from the season's real points, less the real value of the player
   the projections rated best among those left at his pick. Compared with the plain
   rule "keep whoever goes earliest compared with the round he costs" (pick less ADP
   place).
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize
from scipy.special import ndtr

from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.domain.models import RosterRequirements
from ontheclock.prediction.corpus import CorpusDraft, scoring_bucket
from ontheclock.recommend.keepers import KeeperSettings, Odds, team_values
from ontheclock.valuation.value import Baseline

WINDOW = 60
"""Players listed within this many places of a sampled pick are examples (further
away the chance is all but 0 or 1 under any spread worth considering)."""
PICKS_PER_DRAFT = 6
WORTH_PICKS_PER_DRAFT = 8
START = Odds(sd_base=2.0, sd_rate=0.12)
"""The calculator's first guess, the fit's starting point and its yardstick."""
LIST_FIELD = {
    "ppr": "adp_ppr",
    "half": "adp_half_ppr",
    "std": "adp_std",
    "ppr-sf": "adp_2qb",
    "half-sf": "adp_2qb",
    "std-sf": "adp_2qb",
}
"""The payload's ADP list per format, as the keeper page reads it (two-QB and
superflex drafts read Sleeper's 2QB list)."""

Array = NDArray[np.float64]
Places = Callable[[CorpusDraft], Mapping[str, float] | None]
Values = Callable[[CorpusDraft], Mapping[str, float] | None]
"""Each player's calculator value (keyed ``sleeper:<id>``) in the draft's league."""


def list_field(draft: CorpusDraft) -> str:
    return LIST_FIELD[scoring_bucket(draft.ppr, draft.superflex)]


def chances(odds: Odds, place: Array, pick_no: Array) -> Array:
    """:meth:`Odds.chance` over arrays."""
    sd = odds.sd_base + odds.sd_rate * place
    mean = place + odds.shift_base + odds.shift_rate * place
    out: Array = 1.0 - ndtr((pick_no - 0.5 - mean) / sd)
    return out


def expected_best_sorted(values: Array, chance: Array) -> float:
    """:func:`~ontheclock.recommend.keepers.expected_best` for values sorted best first
    (negative values count as 0)."""
    lasting = np.concatenate(([1.0], np.cumprod(1.0 - chance)[:-1]))
    return float(np.sum(np.maximum(values, 0.0) * chance * lasting))


def usable(draft: CorpusDraft) -> bool:
    return draft.draft_type is DraftType.SNAKE and draft.is_complete


# ---------------------------------------------------------------- 1. who lasts


@dataclass(frozen=True)
class Examples:
    place: Array
    pick_no: Array
    there: Array
    drafts: int

    def __len__(self) -> int:
        return len(self.there)


def _draft_examples(
    draft: CorpusDraft, places: Mapping[str, float], rng: random.Random
) -> tuple[list[float], list[float], list[float]]:
    taken_at: dict[str, int] = {}
    kept: set[str] = set()
    for pick in draft.picks:
        if pick.is_keeper:
            kept.add(pick.player_id)
        taken_at.setdefault(pick.player_id, pick.pick_no)
    last = max((p.pick_no for p in draft.picks), default=0)
    ordered = sorted((place, pid) for pid, place in places.items() if pid not in kept)
    ps: list[float] = []
    ns: list[float] = []
    ys: list[float] = []
    for n in rng.sample(range(1, last + 1), min(PICKS_PER_DRAFT, last)):
        for place, pid in ordered:
            if place < n - WINDOW:
                continue
            if place > n + WINDOW:
                break
            at = taken_at.get(pid)
            ps.append(place)
            ns.append(float(n))
            ys.append(1.0 if at is None or at >= n else 0.0)
    return ps, ns, ys


def examples(
    drafts: Iterable[CorpusDraft],
    places_for: Places,
    *,
    seed: int = 0,
) -> Examples:
    """The labelled examples of the usable drafts ``places_for`` has a list for."""
    rng = random.Random(seed)  # noqa: S311 - sampling, not secrets
    ps: list[float] = []
    ns: list[float] = []
    ys: list[float] = []
    used = 0
    for draft in drafts:
        places = places_for(draft) if usable(draft) else None
        if not places:
            continue
        p, n, y = _draft_examples(draft, places, rng)
        if y:
            used += 1
            ps += p
            ns += n
            ys += y
    return Examples(np.array(ps), np.array(ns), np.array(ys), used)


def log_loss(odds: Odds, data: Examples) -> float:
    p = np.clip(chances(odds, data.place, data.pick_no), 1e-6, 1 - 1e-6)
    y = data.there
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _odds_of(x: Sequence[float]) -> Odds | None:
    try:
        return Odds(*(float(v) for v in x))
    except ValueError:
        return None


def fit_odds(data: Examples, start: Odds = START) -> Odds:
    """The odds with the least log loss on ``data``."""
    if len(data) == 0:
        raise ValueError("no examples to fit on")

    def loss(x: Array) -> float:
        odds = _odds_of([float(v) for v in x])
        return 10.0 if odds is None else log_loss(odds, data)

    x0 = np.array([start.sd_base, start.sd_rate, start.shift_base, start.shift_rate])
    result = minimize(loss, x0, method="Nelder-Mead", options={"maxiter": 3000, "xatol": 1e-4})
    odds = _odds_of([round(float(v), 4) for v in result.x])
    if odds is None:  # pragma: no cover - the loss keeps the search inside
        raise ValueError("the fit left the valid odds")
    return odds


Band = tuple[str, int, float, float]


def calibration(
    odds: Odds, data: Examples, bands: Sequence[float] = (0, 0.1, 0.3, 0.5, 0.7, 0.9, 1)
) -> list[Band]:
    """Per band of predicted chance: examples, mean prediction, share really there."""
    p = chances(odds, data.place, data.pick_no)
    out: list[Band] = []
    for low, high in itertools.pairwise(bands):
        inside = (p >= low) & ((p < high) if high < 1 else (p <= high))
        count = int(inside.sum())
        if count:
            out.append((f"{low:.1f}-{high:.1f}", count, float(p[inside].mean()),
                        float(data.there[inside].mean())))  # fmt: skip
    return out


def odds_report(name: str, odds: Odds, data: Examples) -> list[str]:
    lines = [f"{name}: log loss {log_loss(odds, data):.4f} ({len(data):,} examples, "
             f"{data.drafts:,} drafts)"]  # fmt: skip
    lines += [f"  {band}: {count:>10,}  predicted {pred:.3f}  seen {seen:.3f}"
              for band, count, pred, seen in calibration(odds, data)]  # fmt: skip
    return lines


# -------------------------------------------------------- 2. the best player left


@dataclass(frozen=True)
class WorthSample:
    round: int
    raw: float
    """The expected best, before calibration."""
    actual: float
    """The value of the best player really left."""


def _ranked(values: Mapping[str, float]) -> tuple[list[str], Array]:
    keys = sorted((k for k, v in values.items() if v > 0), key=lambda k: (-values[k], k))
    return keys, np.array([values[k] for k in keys])


def _kept_and_taken(draft: CorpusDraft) -> tuple[set[str], dict[str, int]]:
    kept = {f"sleeper:{p.player_id}" for p in draft.picks if p.is_keeper}
    taken: dict[str, int] = {}
    for pick in draft.picks:
        taken.setdefault(f"sleeper:{pick.player_id}", pick.pick_no)
    return kept, taken


def _place_array(keys: Sequence[str], places: Mapping[str, float]) -> Array:
    return np.array([places.get(k.removeprefix("sleeper:"), np.nan) for k in keys])


def _chance_at(odds: Odds, place: Array, n: int) -> Array:
    listed = ~np.isnan(place)
    out = np.ones(len(place))
    out[listed] = chances(odds, place[listed], np.full(int(listed.sum()), float(n)))
    return out


def worth_samples(
    drafts: Iterable[CorpusDraft],
    places_for: Places,
    values_for: Values,
    odds: Odds,
    *,
    seed: int = 0,
) -> list[WorthSample]:
    rng = random.Random(seed)  # noqa: S311 - sampling, not secrets
    out: list[WorthSample] = []
    for draft in drafts:
        places = places_for(draft) if usable(draft) else None
        values = values_for(draft) if places else None
        if not places or not values:
            continue
        keys, vals = _ranked(values)
        kept, taken = _kept_and_taken(draft)
        place = _place_array(keys, places)
        left_at = np.array([-1 if k in kept else taken.get(k, 10**6) for k in keys])
        last = max(p.pick_no for p in draft.picks)
        for n in rng.sample(range(1, last + 1), min(WORTH_PICKS_PER_DRAFT, last)):
            actual = float(vals[left_at >= n].max(initial=0.0))
            raw = expected_best_sorted(vals, _chance_at(odds, place, n))
            out.append(WorthSample((n - 1) // draft.teams + 1, raw, actual))
    return out


def fit_worth(samples: Sequence[WorthSample]) -> tuple[float, float]:
    """``(scale, base)`` of the least-squares line from the raw expected best to the
    value really left."""
    if len(samples) < 2:
        raise ValueError("too few picks to fit on")
    raw = np.array([s.raw for s in samples])
    actual = np.array([s.actual for s in samples])
    a = np.vstack([raw, np.ones_like(raw)]).T
    scale, base = np.linalg.lstsq(a, actual, rcond=None)[0]
    return round(float(scale), 3), round(float(base), 2)


ROUND_BANDS = ((1, 2), (3, 5), (6, 9), (10, 99))


def worth_report(name: str, samples: Sequence[WorthSample], scale: float, base: float) -> list[str]:
    raw = np.array([s.raw for s in samples])
    actual = np.array([s.actual for s in samples])
    rounds = np.array([s.round for s in samples])
    fitted = scale * raw + base

    def rms(x: Array) -> float:
        return float(np.sqrt(np.mean(x**2)))

    lines = [f"{name}: {len(samples):,} picks; mean error raw {np.mean(raw - actual):+.1f}, "
             f"calibrated {np.mean(fitted - actual):+.1f}; root mean square raw "
             f"{rms(raw - actual):.1f}, calibrated {rms(fitted - actual):.1f}"]  # fmt: skip
    for low, high in ROUND_BANDS:
        m = (rounds >= low) & (rounds <= high)
        if m.any():
            lines.append(f"  rounds {low}-{high if high < 99 else ''}: {int(m.sum()):>6,} picks, "
                         f"best left {actual[m].mean():.1f}, raw {raw[m].mean():.1f}, "
                         f"calibrated {fitted[m].mean():.1f}")  # fmt: skip
    return lines


# ------------------------------------------------------ 3. does surplus predict


@dataclass(frozen=True)
class KeptCheck:
    predicted: float
    realized: float
    naive: float
    """The plain rule: the pick he cost less his ADP place (later is better)."""
    draft: str = ""
    """The draft he was kept in, so the check's error bars resample whole drafts."""


def _kept_checks(
    draft: CorpusDraft,
    places: Mapping[str, float],
    projected: Mapping[str, float],
    real: Mapping[str, float],
    settings: KeeperSettings,
) -> list[KeptCheck]:
    keys, vals = _ranked(projected)
    kept, taken = _kept_and_taken(draft)
    place = _place_array(keys, places)
    out: list[KeptCheck] = []
    for pick in draft.picks:
        key = f"sleeper:{pick.player_id}"
        if not pick.is_keeper or key not in projected:
            continue
        n = pick.pick_no
        worth = (
            settings.worth_scale * expected_best_sorted(vals, _chance_at(settings.odds, place, n))
            + settings.worth_base
        )
        left = next((k for k in keys if k not in kept and taken.get(k, 10**6) >= n), None)
        realized = real.get(key, 0.0) - (real.get(left, 0.0) if left else 0.0)
        naive = n - places.get(pick.player_id, 400.0)
        out.append(KeptCheck(projected[key] - worth, realized, naive, draft.draft_hash))
    return out


def kept_checks(
    drafts: Iterable[CorpusDraft],
    places_for: Places,
    projected_for: Values,
    real_for: Values,
    settings: KeeperSettings,
) -> list[KeptCheck]:
    out: list[KeptCheck] = []
    for draft in drafts:
        places = places_for(draft) if usable(draft) else None
        projected = projected_for(draft) if places else None
        real = real_for(draft) if projected else None
        if places and projected and real:
            out += _kept_checks(draft, places, projected, real, settings)
    return out


SURPLUS_BANDS = ((-1e9, 0.0), (0.0, 25.0), (25.0, 50.0), (50.0, 100.0), (100.0, 1e9))


def _corr(x: Array, y: Array) -> float:
    """Pearson correlation, ``nan`` when either side doesn't vary."""
    if x.std() == 0 or y.std() == 0:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def _rank_corr(x: Array, y: Array) -> float:
    if x.std() == 0 or y.std() == 0:
        return float("nan")
    from scipy.stats import spearmanr  # 23 MB of memory: only for this

    return float(spearmanr(x, y)[0])


def kept_report(checks: Sequence[KeptCheck], *, seed: int = 0) -> list[str]:
    """How well predicted surplus orders what keeping really gained, against the plain
    "pick less ADP place" rule. The gain's 95% interval resamples whole drafts (players
    kept in one league share its board)."""
    if len(checks) < 3:
        return [f"{len(checks)} kept players: too few to check"]
    pred = np.array([c.predicted for c in checks])
    real = np.array([c.realized for c in checks])
    naive = np.array([c.naive for c in checks])
    groups: dict[str, list[int]] = {}
    for n, check in enumerate(checks):
        groups.setdefault(check.draft, []).append(n)
    clusters = list(groups.values())
    rng = np.random.default_rng(seed)
    gains = []
    for _ in range(500):
        picked = rng.integers(0, len(clusters), len(clusters))
        i = np.concatenate([clusters[c] for c in picked])
        gains.append(_corr(pred[i], real[i]) - _corr(naive[i], real[i]))
    finite = np.array([g for g in gains if np.isfinite(g)])
    interval = (
        f"Gain {finite.mean():.3f} [{np.percentile(finite, 2.5):.3f}, "
        f"{np.percentile(finite, 97.5):.3f}] ({len(clusters):,} drafts resampled)."
        if finite.size
        else "Gain: can't be measured (one side doesn't vary)."
    )
    lines = [
        f"{len(checks):,} kept players. Predicted surplus vs realized: correlation "
        f"{_corr(pred, real):.3f} (rank {_rank_corr(pred, real):.3f}); "
        f"pick less ADP place: {_corr(naive, real):.3f} (rank "
        f"{_rank_corr(naive, real):.3f}). {interval}"
    ]
    for lo, hi in SURPLUS_BANDS:
        m = (pred >= lo) & (pred < hi)
        if m.any():
            lines.append(f"  predicted {lo:g} to {hi:g}: {int(m.sum()):>5,}  mean predicted "
                         f"{pred[m].mean():6.1f}  realized {real[m].mean():6.1f}  "
                         f"realized > 0: {np.mean(real[m] > 0):.0%}")  # fmt: skip
    return lines


def values_from(
    baselines_for: Callable[[str, float], Sequence[Baseline] | None],
) -> Values:
    """A cached :data:`Values` for drafts, from each season's baselines in a
    reception-points scoring (``baselines_for(season, ppr)``)."""
    cache: dict[tuple[object, ...], Mapping[str, float] | None] = {}

    def values(draft: CorpusDraft) -> Mapping[str, float] | None:
        lineup = draft.lineup
        key = (
            draft.season,
            draft.ppr,
            draft.teams,
            tuple(sorted((s.value, n) for s, n in lineup.items())),
        )
        if key not in cache:
            baselines = baselines_for(draft.season, draft.ppr)
            cache[key] = (
                None
                if not baselines
                else team_values(baselines, RosterRequirements(slots=lineup), draft.teams)
            )
        return cache[key]

    return values


def is_keeper_league(draft: CorpusDraft) -> bool:
    return draft.league_kind is LeagueKind.KEEPER
