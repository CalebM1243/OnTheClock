"""What an event is worth: from event to an adjusted stat line, with bounds.

Agents say what happened (:mod:`ontheclock.news.events`); this module says how much it
matters, and nothing an agent writes can change that. An effect is one of:

* **structural**, true by definition and typed in code: a season-ending injury or a
  retirement leaves no games, a suspension of N games removes N;
* **fitted**, read from an effect map (a JSON file written by a fit on nflverse history,
  with what it was fitted on written into it): the share of his games a player plays after
  an injury of a given length, or the factor on his volume after a role change;
* **unpriced**, the rest: the event is kept and reported but moves nothing. A class gets a
  price only when history can give one; the prospective test can then say whether the
  unpriced classes mattered.

Every effect is bounded however it was set: a games share lies in [0, 1], a volume factor
within 0.5 to 1.5 (and within the cap written beside it), and the total change to a stat
line within the same bounds. Conflicting reports of one class for one player (an injury
said to be season-ending and to be over by week 1) price nothing: the conflict is
reported. Events below the minimum confidence are reported and move nothing.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ontheclock.adapters.sleeper.projections import _is_amount
from ontheclock.news.events import CLASSES, Confidence, Event, EventClass

VOLUME_LOW, VOLUME_HIGH = 0.5, 1.5
MAX_EFFECT_FILE_BYTES = 1_000_000
# stat keys that are not season counts: never scaled
_FIXED_KEYS = frozenset({"gp", "gs", "bye_week"})
_FIXED_PARTS = ("_pct", "_avg", "_rate", "_ratio")


class EffectError(ValueError):
    """An effect map the loader refuses."""


@dataclass(frozen=True)
class Effect:
    games_share: float | None = None
    """The share of his projected games he plays (0 to 1), or None for no games effect."""
    volume: float | None = None
    """A factor on every counting stat (0.5 to 1.5), or None."""
    cap: float = 0.5
    """The most the volume factor may differ from 1 (at most 0.5)."""


def _key(event_class: EventClass, detail: str | None = None) -> str:
    return event_class.value if detail is None else f"{event_class.value}:{detail}"


def valid_keys() -> frozenset[str]:
    """The effect keys a map may hold: each class, and each class with each detail."""
    keys: set[str] = set()
    for event_class, (_, details) in CLASSES.items():
        keys.add(_key(event_class))
        keys.update(_key(event_class, d) for d in details or ())
    return frozenset(keys)


# true by definition, not fitted
STRUCTURAL: dict[str, Effect] = {
    _key(EventClass.INJURY, "out_for_season"): Effect(games_share=0.0),
    _key(EventClass.RETIREMENT): Effect(games_share=0.0),
}


@dataclass(frozen=True)
class EffectMap:
    fitted_on: str = ""
    effects: Mapping[str, Effect] = field(default_factory=dict)

    def effect_for(self, event: Event) -> Effect | None:
        for key in (_key(event.event_class, event.detail), _key(event.event_class)):
            if key in STRUCTURAL:
                return STRUCTURAL[key]
            if key in self.effects:
                return self.effects[key]
        return None


def _number(value: object, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise EffectError(f"{name} must be a number")
    if not low <= value <= high:
        raise EffectError(f"{name} must be between {low} and {high}")
    return float(value)


def _effect(key: str, raw: object) -> Effect:
    if not isinstance(raw, dict) or not set(raw) <= {"games_share", "volume", "cap"}:
        raise EffectError(f"{key}: an effect has games_share, volume and cap only")
    if key in STRUCTURAL:
        raise EffectError(f"{key} is structural and cannot be set")
    cap = _number(raw.get("cap", 0.5), f"{key} cap", 0.0, 0.5)
    games = raw.get("games_share")
    volume = raw.get("volume")
    return Effect(
        None if games is None else _number(games, f"{key} games_share", 0.0, 1.0),
        None if volume is None else _number(volume, f"{key} volume", VOLUME_LOW, VOLUME_HIGH),
        cap,
    )


def parse_effects(text: str) -> EffectMap:
    """An effect map from its JSON: ``{"version": 1, "fitted_on": "...", "effects": {key:
    {...}}}``. Anything unexpected refuses the whole file (a half-read map is worse than
    none)."""
    try:
        raw = json.loads(text)
    except ValueError:
        raise EffectError("the effect map is not JSON") from None
    if not isinstance(raw, dict) or set(raw) != {"version", "fitted_on", "effects"}:
        raise EffectError("the effect map needs version, fitted_on and effects")
    if raw["version"] != 1:
        raise EffectError("unknown effect map version")
    fitted = raw["fitted_on"]
    if not isinstance(fitted, str) or not fitted.strip() or len(fitted) > 400:
        raise EffectError("fitted_on must say what the effects were fitted on")
    entries = raw["effects"]
    if not isinstance(entries, dict):
        raise EffectError("effects must be an object")
    unknown = sorted(set(entries) - valid_keys())
    if unknown:
        raise EffectError(f"unknown effect key {unknown[0]!r}")
    return EffectMap(fitted.strip(), {key: _effect(key, value) for key, value in entries.items()})


def load_effects(path: Path) -> EffectMap:
    if path.stat().st_size > MAX_EFFECT_FILE_BYTES:
        raise EffectError("the effect map is too large")
    return parse_effects(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------------ applying


@dataclass(frozen=True)
class Applied:
    event_id: str
    key: str
    games: float | None
    volume: float | None


@dataclass(frozen=True)
class Skipped:
    event_id: str
    reason: str


@dataclass(frozen=True)
class Adjusted:
    stats: dict[str, float]
    applied: tuple[Applied, ...]
    skipped: tuple[Skipped, ...]

    @property
    def changed(self) -> bool:
        return bool(self.applied)


def _scaled(key: str) -> bool:
    """A season count (or a points total, which is linear in the counts): not a rank, a
    draft position, a bye week, a rate or a games count. Points totals (``pts_ppr``) scale
    because the league's own scoring is applied on top of them as differences."""
    if key in _FIXED_KEYS or any(part in key for part in _FIXED_PARTS):
        return False
    return key.startswith("pts_") or _is_amount(key)


def _eligible(
    events: Sequence[Event], player_id: str, minimum: Confidence
) -> tuple[list[Event], list[Skipped]]:
    keep: list[Event] = []
    skipped: list[Skipped] = []
    seen: set[str] = set()
    for event in events:
        if event.player_id != player_id or event.id in seen:
            continue
        seen.add(event.id)
        if event.confidence.rank < minimum.rank:
            skipped.append(Skipped(event.id, f"confidence below {minimum.value}"))
        else:
            keep.append(event)
    return keep, skipped


def _unconflicted(events: list[Event]) -> tuple[list[Event], list[Skipped]]:
    """Drop every event of a class that the player has two different details for."""
    by_class: dict[EventClass, list[Event]] = {}
    for event in events:
        by_class.setdefault(event.event_class, []).append(event)
    keep: list[Event] = []
    skipped: list[Skipped] = []
    for group in by_class.values():
        differing = len({(e.detail, e.games) for e in group}) > 1
        if differing:
            skipped += [Skipped(e.id, "conflicting reports of the same class") for e in group]
        else:
            keep.append(group[0])
    return keep, skipped


def adjust(
    stats: Mapping[str, float],
    player_id: str,
    events: Sequence[Event],
    effects: EffectMap,
    *,
    minimum: Confidence = Confidence.MEDIUM,
) -> Adjusted:
    """``stats`` (a season's counting stats with ``gp``) as the player's events change
    them. Only events about ``player_id`` count. Nothing here reads a number from an
    event: the games and volume come from structural effects and the effect map."""
    chosen, skipped = _eligible(events, player_id, minimum)
    chosen, conflicts = _unconflicted(chosen)
    skipped += conflicts
    games = stats.get("gp", 0.0)
    share, volume = 1.0, 1.0
    applied: list[Applied] = []
    suspended = 0
    for event in chosen:
        effect = effects.effect_for(event)
        if event.event_class is EventClass.SUSPENSION:
            suspended = event.games or 0
            applied.append(Applied(event.id, _key(event.event_class), None, None))
        elif effect is None or (effect.games_share is None and effect.volume is None):
            skipped.append(Skipped(event.id, "unpriced: no effect for this class"))
        else:
            share, volume = _combine(share, volume, effect)
            applied.append(
                Applied(
                    event.id,
                    _key(event.event_class, event.detail),
                    effect.games_share,
                    effect.volume,
                )
            )
    after = max(0.0, games * share - suspended) if games > 0 else 0.0
    factor = _bounded(after / games if games > 0 else 1.0, volume)
    return Adjusted(
        _rescale(stats, factor, after if applied else games), tuple(applied), tuple(skipped)
    )


def _combine(share: float, volume: float, effect: Effect) -> tuple[float, float]:
    if effect.games_share is not None:
        share *= effect.games_share
    if effect.volume is not None:
        low, high = max(VOLUME_LOW, 1 - effect.cap), min(VOLUME_HIGH, 1 + effect.cap)
        volume *= min(high, max(low, effect.volume))
    return share, volume


def _bounded(games_factor: float, volume: float) -> float:
    volume = min(VOLUME_HIGH, max(VOLUME_LOW, volume))
    return games_factor * volume


def _rescale(stats: Mapping[str, float], factor: float, games: float) -> dict[str, float]:
    out = {key: (value * factor if _scaled(key) else value) for key, value in stats.items()}
    if "gp" in stats:
        out["gp"] = games
    return out
