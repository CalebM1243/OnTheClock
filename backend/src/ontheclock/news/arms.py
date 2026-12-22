"""``ontheclock news arms``: the forecast files of the frozen 2027 test (#426, #637), in
the shape ``news seal`` takes.

Every arm starts from the newest copy of Sleeper's season projections at the cutoff, read
from the PC's snapshots, the server's captures or both (:mod:`ontheclock.news.reference`).
The arms are the entries of :data:`ARMS`: ``sleeper`` is that copy, ``sleeper-news`` is the
same after :func:`ontheclock.news.effects.adjust` with the events that pass
:func:`ontheclock.news.events.usable`. Another arm is one more entry: a name, which is
also its file name, and a function from :class:`Inputs` and the arms built before it to
:class:`Built`.

A forecast file is a JSON list of Sleeper projection rows, sorted by player id, holding
only players with projected points. Nothing written depends on the clock or on where the
inputs sit, so the same inputs give the same bytes. The numbers are Sleeper's: keep the
folder in the git-ignored ``data/``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.adapters.sleeper.snapshots import SnapshotError, SnapshotStore
from ontheclock.inseason.store import CaptureStore
from ontheclock.news.effects import (
    ALREADY_PRICED,
    MAX_EFFECT_FILE_BYTES,
    NO_REFERENCE,
    PACKAGED_EFFECTS,
    REFERENCE_LAG,
    REFERENCE_WINDOW,
    Adjusted,
    EffectError,
    EffectMap,
    Snapshot,
    adjust,
    parse_effects,
)
from ontheclock.news.events import (
    Confidence,
    Event,
    EventError,
    EvidenceIndex,
    known_by,
    parse_events,
    usable,
)
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.reference import Copy, Rows, Store, copies, projected_rows, snapshot_history

MAX_EVENTS_FILE = 20_000_000
STALE_DAYS = 8
"""The server saves at least weekly; an older newest copy is worth a warning."""

# what happened to an event
APPLIED = "applied"
ALREADY = "already in the projection"
NO_COPY = "no earlier copy"
UNPRICED = "unpriced"
LOW = "below the minimum confidence"
CONFLICT = "conflicting reports"
ENDED = "no games left after another event"
REPEAT = "repeat of another report"
ABSENT = "player not in the newest copy"
LATE = "evidence fetched after the cutoff"
UNPROVEN = "evidence does not check out"


@dataclass(frozen=True)
class Outcome:
    """One event and what was done with it."""

    event_id: str
    event_class: str
    player_id: str | None
    player_name: str | None
    status: str
    detail: str = ""
    reference: str = ""
    """The copy the event was measured against, and the player's points in it."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.event_id,
            "class": self.event_class,
            "playerId": self.player_id,
            "playerName": self.player_name,
            "status": self.status,
            "detail": self.detail,
            "reference": self.reference,
        }


@dataclass(frozen=True)
class Inputs:
    cutoff: datetime
    newest: Copy
    rows: Rows
    """The newest copy's projected rows."""
    events: tuple[Event, ...]
    """Usable events, the earliest known first."""
    known: Mapping[str, datetime]
    history: Mapping[str, Sequence[Snapshot]]
    effects: EffectMap
    minimum: Confidence


@dataclass(frozen=True)
class Built:
    rows: Rows
    outcomes: tuple[Outcome, ...] = ()


@dataclass(frozen=True)
class Arm:
    name: str
    build: Callable[[Inputs, Mapping[str, Built]], Built]
    """Gets the shared inputs and the arms listed before it, to build on their rows."""


def _sleeper(inputs: Inputs, earlier: Mapping[str, Built]) -> Built:
    return Built(inputs.rows)


def _sleeper_news(inputs: Inputs, earlier: Mapping[str, Built]) -> Built:
    rows = dict(inputs.rows)
    outcomes: list[Outcome] = []
    by_player: dict[str, list[Event]] = {}
    for event in inputs.events:
        if event.player_id is None:
            outcomes.append(_outcome(event, UNPRICED, "a team event moves nothing"))
        else:
            by_player.setdefault(event.player_id, []).append(event)
    for player, events in by_player.items():
        row = rows.get(player)
        stats = STAT_ROWS.validate_python([row])[0].stats if row else {}
        done = adjust(
            stats,
            player,
            events,
            inputs.effects,
            known=inputs.known,
            history=inputs.history.get(player, ()),
            minimum=inputs.minimum,
        )
        if row and done.changed:
            rows[player] = {**row, "stats": {**row["stats"], **done.stats}}
        outcomes += [_judge(event, done, inputs, row is not None) for event in events]
    return Built(rows, tuple(outcomes))


ARMS: tuple[Arm, ...] = (Arm("sleeper", _sleeper), Arm("sleeper-news", _sleeper_news))


def _outcome(event: Event, status: str, detail: str = "", reference: str = "") -> Outcome:
    return Outcome(
        event.id,
        event.event_class.value,
        event.player_id,
        event.player_name,
        status,
        detail,
        reference,
    )


def _judge(event: Event, done: Adjusted, inputs: Inputs, listed: bool) -> Outcome:
    reason = next((s.reason for s in done.skipped if s.event_id == event.id), None)
    applied = any(a.event_id == event.id for a in done.applied)
    if reason is not None and reason.startswith("confidence below"):
        return _outcome(event, LOW, reason)
    if reason is not None and reason.startswith("unpriced"):
        return _outcome(event, UNPRICED)
    if reason is not None and reason.startswith("conflicting"):
        return _outcome(event, CONFLICT)
    if reason is not None and reason.startswith("no games left"):
        return _outcome(event, ENDED)
    if reason is None and not applied:
        return _outcome(event, REPEAT)
    if not listed:
        return _outcome(event, ABSENT)
    if reason == NO_REFERENCE:
        return _outcome(event, NO_COPY, _gap(event, inputs))
    used = done.reference
    reference = "" if used is None else f"{used.source}: {used.points:g} points"
    if reason == ALREADY_PRICED:
        return _outcome(event, ALREADY, reference=reference)
    return _outcome(event, APPLIED, f"line x {done.factor:.4f}", reference)


def _gap(event: Event, inputs: Inputs) -> str:
    """Why there was nothing to measure the news against."""
    known = inputs.known[event.id]
    start, end = known - REFERENCE_WINDOW, known - REFERENCE_LAG
    earlier = [
        s.taken_at for s in inputs.history.get(event.player_id or "", ()) if s.taken_at < start
    ]
    last = max(earlier).date().isoformat() if earlier else "none"
    return (
        f"no copy with his points from {start.date()} to {end.date()} "
        f"(last one before that: {last})"
    )


# ------------------------------------------------------------------------- inputs


@dataclass(frozen=True)
class Request:
    season: str
    cutoff: datetime
    events: tuple[Path, ...]
    evidence: Path
    out: Path
    snapshots: Path | None = None
    captures: Path | None = None
    effects: Path | None = None
    minimum: Confidence = Confidence.MEDIUM
    deadline: datetime | None = None


@dataclass(frozen=True)
class Done:
    lines: list[str] = field(default_factory=list)


def _stores(request: Request) -> list[Store]:
    stores: list[Store] = []
    given = ((request.snapshots, SnapshotStore), (request.captures, CaptureStore))
    for folder, kind in given:
        if folder is None:
            continue
        store = kind(folder)
        if not store.manifest.is_file():
            raise SnapshotError(f"{folder} has no manifest.jsonl")
        stores.append(store)
    if not stores:
        raise SnapshotError("give --snapshots, --captures or both")
    return stores


def _read_events(paths: Sequence[Path]) -> list[Event]:
    found: dict[str, Event] = {}
    for path in paths:
        if path.stat().st_size > MAX_EVENTS_FILE:
            raise EventError(f"{path} is too large")
        events, rejected = parse_events(path.read_text(encoding="utf-8"))
        if rejected:
            first = rejected[0]
            raise EventError(f"{path}: event {first.index} rejected: {first.reason}")
        for event in events:
            found.setdefault(event.id, event)
    return list(found.values())


def _split_events(
    events: Sequence[Event], store: EvidenceStore, cutoff: datetime
) -> tuple[list[Event], dict[str, datetime], list[Outcome]]:
    """(usable events, when each was known, what was refused)."""
    good = {e.id for e in usable(events, store, cutoff)}
    index = EvidenceIndex(store)
    keep: list[Event] = []
    known: dict[str, datetime] = {}
    refused: list[Outcome] = []
    for event in events:
        when = known_by(event, index)
        if event.id in good and when is not None:
            keep.append(event)
            known[event.id] = when
        else:
            late = when is not None and when > cutoff
            refused.append(_outcome(event, LATE if late else UNPROVEN))
    return sorted(keep, key=lambda e: (known[e.id], e.id)), known, refused


def _effects_text(path: Path | None) -> str:
    if path is None:
        return resources.files("ontheclock.news").joinpath(PACKAGED_EFFECTS).read_text("utf-8")
    if path.stat().st_size > MAX_EFFECT_FILE_BYTES:
        raise EffectError("the effect map is too large")
    return path.read_text(encoding="utf-8")


# ------------------------------------------------------------------------- output


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def _counts(outcomes: Sequence[Outcome]) -> dict[str, dict[str, int]]:
    tally = Counter((o.event_class, o.status) for o in outcomes)
    out: dict[str, dict[str, int]] = {}
    for (event_class, status), count in sorted(tally.items()):
        out.setdefault(event_class, {})[status] = count
    return out


def _quoted(token: str) -> str:
    """``token`` as PowerShell (on Windows) or a POSIX shell reads it back."""
    if re.fullmatch(r"[\w./\\:=+-]+", token):
        return token
    if os.name == "nt":
        return "'" + token.replace("'", "''") + "'"
    return shlex.quote(token)


def seal_command(request: Request, names: Sequence[str]) -> str:
    deadline = request.deadline.isoformat() if request.deadline else "DEADLINE-FROM-THE-PLAN"
    parts = ["ontheclock", "news", "seal", "--out", str(request.evidence)]
    parts += ["--cutoff", request.cutoff.isoformat(), "--deadline", deadline]
    parts += ["--require", *names]
    for name in names:
        parts += ["--arm", f"{name}={request.out / f'{name}.json'}"]
    for name in ("effects", "events", "report"):
        parts += ["--support", f"{name}={request.out / f'{name}.json'}"]
    return " ".join(_quoted(p) for p in parts)


def build(request: Request, arms: Sequence[Arm] = ARMS) -> Done:
    """Write each arm's forecast, the effect map, the usable events and a report."""
    stores = _stores(request)
    seen = copies(stores, request.season, request.cutoff)
    if not seen:
        raise SnapshotError(f"no copy of season {request.season} at or before the cutoff")
    newest = seen[-1]
    evidence = EvidenceStore(request.evidence)
    events = _read_events(request.events)
    if events and not evidence.records():
        raise EventError(f"{request.evidence} has no evidence log: give --evidence")
    effects_text = _effects_text(request.effects)
    keep, known, refused = _split_events(events, evidence, request.cutoff)
    players = {e.player_id for e in keep if e.player_id}
    inputs = Inputs(
        request.cutoff,
        newest,
        projected_rows(newest, request.season),
        tuple(keep),
        known,
        snapshot_history(stores, request.season, players, request.cutoff),
        parse_effects(effects_text),
        request.minimum,
    )
    built: dict[str, Built] = {}
    for arm in arms:
        built[arm.name] = arm.build(inputs, built)
    outcomes = sorted(
        [*refused, *(o for b in built.values() for o in b.outcomes)], key=lambda o: o.event_id
    )
    report = {
        "season": request.season,
        "cutoff": request.cutoff.isoformat(),
        "minimumConfidence": request.minimum.value,
        "newestCopy": {"name": newest.name, "sha256": newest.sha256},
        "copies": dict(sorted(Counter(c.where for c in seen).items())),
        "players": {name: len(b.rows) for name, b in built.items()},
        "counts": _counts(outcomes),
        "events": [o.to_dict() for o in outcomes],
    }
    files = {
        f"{name}.json": _json([b.rows[p] for p in sorted(b.rows)]) for name, b in built.items()
    }
    files["effects.json"] = effects_text
    files["events.json"] = _json([e.to_dict() for e in sorted(keep, key=lambda e: e.id)])
    files["report.json"] = _json(report)
    request.out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (request.out / name).write_bytes(text.encode("utf-8"))
    return Done(_lines(request, newest, outcomes, built))


def _lines(
    request: Request, newest: Copy, outcomes: Sequence[Outcome], built: Mapping[str, Built]
) -> list[str]:
    age = (request.cutoff - newest.taken_at).total_seconds() / 86_400
    lines = [f"newest copy: {newest.name} ({age:.1f} days before the cutoff)"]
    if age > STALE_DAYS:
        lines.append(f"WARNING: the newest copy is more than {STALE_DAYS} days old")
    for o in outcomes:
        who = o.player_name or o.player_id or "team"
        notes = "; ".join(n for n in (o.detail, o.reference) if n)
        lines.append(
            f"{o.event_id} {o.event_class} {who}: {o.status}" + (f" ({notes})" if notes else "")
        )
    for event_class, statuses in _counts(outcomes).items():
        lines.append(f"{event_class}: " + ", ".join(f"{n} {s}" for s, n in statuses.items()))
    lines += [
        f"wrote {request.out / f'{name}.json'}: {len(b.rows)} players" for name, b in built.items()
    ]
    lines += ["seal them with:", seal_command(request, list(built))]
    return lines
