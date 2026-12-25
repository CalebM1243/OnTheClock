"""What an event is worth: from event to an adjusted stat line, with bounds.

Agents say what happened (:mod:`ontheclock.news.events`); this module says how much it
matters, and nothing an agent writes can change that. An effect is one of:

* **structural**, true by definition and typed in code: a season-ending injury leaves no
  games; a suspension of N games leaves (17 - N) / 17 of them;
* **fitted**, read from an effect map (a JSON file written by a fit on nflverse history,
  :mod:`ontheclock.news.fit`, with what it was fitted on written into it): the share of
  his games a player plays after an injury of a given length, or the factor on his volume
  after a role change;
* **unpriced**, the rest: the event is kept and reported but moves nothing. A class gets a
  price only when history can give one; the prospective test can then say whether the
  unpriced classes mattered.

A retirement is unpriced whatever a map says: the reading of it failed the audit (#425), and
a wrong one would wipe out a season.

**The same news is never priced twice.** Sleeper's projection already knows much of it, so
an effect is not multiplied onto the current number. It gives a *target*: the player's
points in a snapshot from before the news, times the effect. The current line is scaled
down to that target, and left alone if Sleeper has already cut as far (see
:func:`adjust`). Only a season with no games left (the structural zeros) needs no
snapshot.

Every effect is bounded however it was set: a games share lies in [0, 1], a volume factor
within 0.5 to 1.5 (and within the cap written beside it), and the total change to a stat
line is at most 1.5 times. Conflicting reports of one class for one player (an injury
said to be season-ending and to be over by week 1) price nothing: the conflict is
reported. Events below the minimum confidence are reported and move nothing.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from importlib import resources
from pathlib import Path

from ontheclock.adapters.sleeper.projections import _is_amount
from ontheclock.news.events import (
    CLASSES,
    LENGTH_UNKNOWN,
    SEASON_GAMES,
    Confidence,
    Event,
    EventClass,
)

VOLUME_LOW, VOLUME_HIGH = 0.5, 1.5
MAX_EFFECT_FILE_BYTES = 1_000_000
PACKAGED_EFFECTS = "effects.json"
REFERENCE_WINDOW = timedelta(days=14)
# the collector reads once a day, so news fetched now may be up to a day old, and a
# snapshot from that day may already hold Sleeper's cut
REFERENCE_LAG = timedelta(days=1)
NO_REFERENCE = "no projection from before the news"
ALREADY_PRICED = "already in the projection"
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
}
# never priced, by a map either: its reading failed the audit (#425)
NOT_PRICED = frozenset({_key(EventClass.RETIREMENT)})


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
    if key in NOT_PRICED:
        raise EffectError(f"{key} is not priced and cannot be set")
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


def default_effects() -> EffectMap:
    """The fitted map that ships with the package."""
    text = resources.files("ontheclock.news").joinpath(PACKAGED_EFFECTS).read_text("utf-8")
    return parse_effects(text)


# ------------------------------------------------------------------------ applying


@dataclass(frozen=True)
class Snapshot:
    """A player's projected PPR points as Sleeper served them at a time (with a zone)."""

    taken_at: datetime
    points: float
    source: str = field(default="", compare=False)
    """Which saved copy this was read from, for reports."""


@dataclass(frozen=True)
class Applied:
    event_id: str
    key: str
    games: float | None
    """The share of his games the event leaves him, if it says."""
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
    factor: float = 1.0
    """What the line's counting stats were multiplied by."""
    reference: Snapshot | None = None
    """The copy from before the news that the priced events were measured against."""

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
    """Drop every event of a class that the player has two different details for. An
    injury report that names no length is not a different one: a report that names one
    is used instead."""
    by_class: dict[EventClass, list[Event]] = {}
    for event in events:
        by_class.setdefault(event.event_class, []).append(event)
    keep: list[Event] = []
    skipped: list[Skipped] = []
    for group in by_class.values():
        named = [e for e in group if e.detail != LENGTH_UNKNOWN]
        if named and len(named) < len(group):
            skipped += [
                Skipped(e.id, "another report names the length")
                for e in group
                if e.detail == LENGTH_UNKNOWN
            ]
            group = named
        differing = len({(e.detail, e.games) for e in group}) > 1
        if differing:
            skipped += [Skipped(e.id, "conflicting reports of the same class") for e in group]
        else:
            keep.append(group[0])
    return keep, skipped


def _priced(event: Event, effects: EffectMap) -> Effect | None:
    """What the event is worth, or None when it has no price."""
    if event.detail == LENGTH_UNKNOWN:  # no length, so no price, whatever a map says
        return None
    if _key(event.event_class) in NOT_PRICED:
        return None
    if event.event_class is EventClass.SUSPENSION:
        return Effect(games_share=(SEASON_GAMES - (event.games or 0)) / SEASON_GAMES)
    effect = effects.effect_for(event)
    if effect is None or (effect.games_share is None and effect.volume is None):
        return None
    return effect


def _record(event: Event, effect: Effect) -> Applied:
    detail = None if event.event_class is EventClass.SUSPENSION else event.detail
    return Applied(event.id, _key(event.event_class, detail), effect.games_share, effect.volume)


def _total(priced: Sequence[tuple[Event, Effect]]) -> float:
    """The events' effects multiplied together, inside the hard bounds."""
    share, volume = 1.0, 1.0
    for _, effect in priced:
        share, volume = _combine(share, volume, effect)
    return share * min(VOLUME_HIGH, max(VOLUME_LOW, volume))


def _reference_factor(
    current: float, total: float, when: datetime, history: Sequence[Snapshot]
) -> tuple[float, Snapshot] | None:
    """The factor that takes ``current`` points to the reference times ``total``, never
    past it in the other direction, and the copy used. None unless there is a copy in the
    window, which starts :data:`REFERENCE_WINDOW` and ends :data:`REFERENCE_LAG` before
    ``when``: a gap right before the news is reported, not bridged. The reference is then
    the highest points of **every** copy up to the window's end for a cut (the lowest for a
    raise). News is often first collected long after Sleeper acted on it, and a reference
    from the window alone would take it off a second time. An unrelated earlier move makes
    the change smaller, which errs toward Sleeper's own number."""
    seen = sorted(
        (s for s in history if s.taken_at <= when - REFERENCE_LAG and s.points > 0),
        key=lambda s: s.taken_at,
    )
    if not any(s.taken_at >= when - REFERENCE_WINDOW for s in seen):
        return None
    cut = total <= 1
    best = (max if cut else min)(seen, key=lambda s: s.points)
    if current <= 0:
        return 1.0, best
    wanted = best.points * total / current
    return (min(1.0, wanted) if cut else min(VOLUME_HIGH, max(1.0, wanted))), best


def adjust(
    stats: Mapping[str, float],
    player_id: str,
    events: Sequence[Event],
    effects: EffectMap | None = None,
    *,
    known: Mapping[str, datetime] | None = None,
    history: Sequence[Snapshot] = (),
    minimum: Confidence = Confidence.MEDIUM,
) -> Adjusted:
    """``stats`` (a season's counting stats with ``pts_ppr``, as Sleeper has them now) as
    the player's events change them. Only events about ``player_id`` count.

    ``known`` maps an event's id to when it could first have been known
    (:func:`ontheclock.news.events.known_by`) and ``history`` holds the player's earlier
    snapshots. The reference comes from the copies up to a day before the earliest priced
    event was known, one of which must be from the 14 days before it.
    A season-ending injury needs neither. ``effects`` defaults to the
    fitted map in the package. ``gp`` is left as it came: Sleeper writes a constant there.
    Nothing here reads a number from an event except a suspension's announced games."""
    effects = default_effects() if effects is None else effects
    known = known or {}
    chosen, skipped = _eligible(events, player_id, minimum)
    chosen, conflicts = _unconflicted(chosen)
    skipped += conflicts
    priced: list[tuple[Event, Effect]] = []
    ending: list[tuple[Event, Effect]] = []
    for event in chosen:
        effect = _priced(event, effects)
        if effect is None:
            skipped.append(Skipped(event.id, "unpriced: no effect for this class"))
        elif _key(event.event_class, event.detail) in STRUCTURAL:
            ending.append((event, effect))
        else:
            priced.append((event, effect))
    if ending:
        skipped += [Skipped(e.id, "no games left after another event") for e, _ in priced]
        applied = tuple(_record(e, f) for e, f in ending)
        return Adjusted(rescale(stats, 0.0), applied, tuple(skipped), 0.0)
    skipped += [Skipped(e.id, NO_REFERENCE) for e, _ in priced if e.id not in known]
    priced = [(e, f) for e, f in priced if e.id in known]
    if not priced:
        return Adjusted(dict(stats), (), tuple(skipped))
    when = min(known[e.id] for e, _ in priced)
    found = _reference_factor(stats.get("pts_ppr", 0.0), _total(priced), when, history)
    if found is None or found[0] == 1.0:
        reason = NO_REFERENCE if found is None else ALREADY_PRICED
        skipped += [Skipped(e.id, reason) for e, _ in priced]
        reference = None if found is None else found[1]
        return Adjusted(dict(stats), (), tuple(skipped), reference=reference)
    factor, reference = found
    applied = tuple(_record(e, f) for e, f in priced)
    return Adjusted(rescale(stats, factor), applied, tuple(skipped), factor, reference)


def _combine(share: float, volume: float, effect: Effect) -> tuple[float, float]:
    if effect.games_share is not None:
        share *= effect.games_share
    if effect.volume is not None:
        low, high = max(VOLUME_LOW, 1 - effect.cap), min(VOLUME_HIGH, 1 + effect.cap)
        volume *= min(high, max(low, effect.volume))
    return share, volume


def rescale(stats: Mapping[str, float], factor: float) -> dict[str, float]:
    """``stats`` with every season count and points total multiplied by ``factor``."""
    return {key: (value * factor if _scaled(key) else value) for key, value in stats.items()}
