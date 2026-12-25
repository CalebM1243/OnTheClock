"""``ontheclock news arms``: the forecast files of the frozen 2027 test (#426, #637), in
the shape ``news seal`` takes.

Every arm starts from the newest copy of Sleeper's season projections at the cutoff, read
from the PC's snapshots, the server's captures or both (:mod:`ontheclock.news.reference`).
The arms are the entries of :data:`ARMS`: ``sleeper`` is that copy, ``sleeper-news`` is the
same after :func:`ontheclock.news.effects.adjust` with the events that pass
:func:`ontheclock.news.events.usable`. ``sleeper-ranks`` and ``sleeper-news-ranks`` mix in
expert ranks (:mod:`ontheclock.news.ranks`) and are skipped without them. Another arm is
one more entry: a name, which is also its file name, and a function from :class:`Inputs`
and the arms built before it to :class:`Built`.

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

from ontheclock.adapters.sleeper.projections import STAT_ROWS, position_of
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
    rescale,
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
from ontheclock.news.ranks import POSITIONS, Ranks, RanksError, load_ranks
from ontheclock.news.reference import Copy, Rows, Store, copies, projected_rows, snapshot_history

MAX_EVENTS_FILE = 20_000_000
RANK_SHARE = 0.25
"""The ranks' part of the mix, fixed by the 2027 test plan."""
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
    ranks: Ranks | None = None


@dataclass(frozen=True)
class Built:
    rows: Rows
    outcomes: tuple[Outcome, ...] = ()


@dataclass(frozen=True)
class Arm:
    name: str
    build: Callable[[Inputs, Mapping[str, Built]], Built]
    """Gets the shared inputs and the arms listed before it, to build on their rows."""
    needs_ranks: bool = False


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


def _points(row: dict[str, Any]) -> float:
    return float(row["stats"]["pts_ppr"])


def rank_numbers(rows: Rows, ecr: Mapping[str, float]) -> dict[str, float]:
    """For each ranked player with points: at his position (Sleeper's), the player the
    experts rank k-th gets the k-th highest of these players' points. Equal ranks: the
    higher projection first, then the lower player id."""
    groups: dict[str, list[tuple[str, float]]] = {}
    for parsed in STAT_ROWS.validate_python(list(rows.values())):
        position = position_of(parsed)
        points = parsed.stats.get("pts_ppr", 0.0)
        if position is None or position.value not in POSITIONS or points <= 0:
            continue
        if parsed.player_id in ecr:
            groups.setdefault(position.value, []).append((parsed.player_id, points))
    numbers: dict[str, float] = {}
    for players in groups.values():
        curve = sorted((points for _, points in players), reverse=True)
        order = sorted(players, key=lambda p: (ecr[p[0]], -p[1], len(p[0]), p[0]))
        numbers.update({player: curve[place] for place, (player, _) in enumerate(order)})
    return numbers


def _mixed(base: Rows, numbers: Mapping[str, float]) -> Rows:
    """``base`` with each ranked player's line scaled to the mix of its own points and his
    rank number. A line at 0 stays at 0."""
    rows = dict(base)
    for player, number in numbers.items():
        row = rows.get(player)
        if row is None or _points(row) <= 0:
            continue
        own = _points(row)
        factor = ((1 - RANK_SHARE) * own + RANK_SHARE * number) / own
        stats = STAT_ROWS.validate_python([row])[0].stats
        rows[player] = {**row, "stats": {**row["stats"], **rescale(stats, factor)}}
    return rows


def _ranked(base: str) -> Callable[[Inputs, Mapping[str, Built]], Built]:
    """The arm ``base`` mixed with ranks. The rank numbers always come from the newest
    copy itself, never from the news version, so the news is not taken off twice."""

    def build_arm(inputs: Inputs, earlier: Mapping[str, Built]) -> Built:
        if inputs.ranks is None:
            raise RanksError("this arm needs --ranks")
        return Built(_mixed(earlier[base].rows, rank_numbers(inputs.rows, inputs.ranks.ecr)))

    return build_arm


ARMS: tuple[Arm, ...] = (
    Arm("sleeper", _sleeper),
    Arm("sleeper-news", _sleeper_news),
    Arm("sleeper-ranks", _ranked("sleeper"), needs_ranks=True),
    Arm("sleeper-news-ranks", _ranked("sleeper-news"), needs_ranks=True),
)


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
    ranks: Path | None = None


@dataclass(frozen=True)
class Done:
    lines: list[str] = field(default_factory=list)


def _stores(snapshots: Path | None, captures: Path | None) -> list[Store]:
    stores: list[Store] = []
    given = ((snapshots, SnapshotStore), (captures, CaptureStore))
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


def _copies_by(stores: Sequence[Store], season: str, cutoff: datetime) -> list[Copy]:
    """The copies at or before the cutoff, oldest first; never none."""
    seen = copies(stores, season, cutoff)
    if seen:
        return seen
    later = copies(stores, season)
    found = f"the oldest copy found is {later[0].name}" if later else "no copy was found at all"
    raise SnapshotError(
        f"no copy of season {season} at or before the cutoff ({found}); never move the cutoff "
        "of a real seal; look for an earlier copy in the other folder (--captures, --snapshots)"
    )


def check(
    season: str, cutoff: datetime, snapshots: Path | None, captures: Path | None
) -> list[str]:
    """The copy :func:`build` would start from, read but not written anywhere: what to run
    on the night before the news is read."""
    newest = _copies_by(_stores(snapshots, captures), season, cutoff)[-1]
    players = len(projected_rows(newest, season))
    age = (cutoff - newest.taken_at).total_seconds() / 86_400
    return [
        f"would use: {newest.name} ({age:.1f} days before the cutoff), {players} players",
        *_stale(age),
    ]


def _stale(age: float) -> list[str]:
    if age <= STALE_DAYS:
        return []
    return [f"WARNING: the newest copy is more than {STALE_DAYS} days old"]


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
    support = ["effects", "events", "report", *(["ranks"] if request.ranks else [])]
    deadline = request.deadline.isoformat() if request.deadline else "DEADLINE-FROM-THE-PLAN"
    parts = ["ontheclock", "news", "seal", "--out", str(request.evidence)]
    parts += ["--cutoff", request.cutoff.isoformat(), "--deadline", deadline]
    parts += ["--require", *names]
    for name in names:
        parts += ["--arm", f"{name}={request.out / f'{name}.json'}"]
    for name in support:
        parts += ["--support", f"{name}={request.out / f'{name}.json'}"]
    return " ".join(_quoted(p) for p in parts)


def build(request: Request, arms: Sequence[Arm] = ARMS) -> Done:
    """Write each arm's forecast, the effect map, the usable events and a report."""
    stores = _stores(request.snapshots, request.captures)
    seen = _copies_by(stores, request.season, request.cutoff)
    newest = seen[-1]
    evidence = EvidenceStore(request.evidence)
    events = _read_events(request.events)
    if events and not evidence.records():
        raise EventError(f"{request.evidence} has no evidence log: give --evidence")
    effects_text = _effects_text(request.effects)
    ranks = None if request.ranks is None else load_ranks(request.ranks, request.cutoff)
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
        ranks,
    )
    built: dict[str, Built] = {}
    skipped: list[str] = []
    for arm in arms:
        if arm.needs_ranks and ranks is None:
            skipped.append(arm.name)
        else:
            built[arm.name] = arm.build(inputs, built)
    outcomes = sorted(
        [*refused, *(o for b in built.values() for o in b.outcomes)], key=lambda o: o.event_id
    )
    report: dict[str, Any] = {
        "season": request.season,
        "cutoff": request.cutoff.isoformat(),
        "minimumConfidence": request.minimum.value,
        "newestCopy": {"name": newest.name, "sha256": newest.sha256},
        "copies": dict(sorted(Counter(c.where for c in seen).items())),
        "players": {name: len(b.rows) for name, b in built.items()},
        "counts": _counts(outcomes),
        "events": [o.to_dict() for o in outcomes],
        "ranks": None,
        "skippedArms": skipped,
    }
    if ranks is not None:
        report["ranks"] = {
            "scrapeDate": ranks.scraped.isoformat(),
            "source": ranks.source,
            "sourceSha256": ranks.source_sha256,
            "playersMixed": len(rank_numbers(inputs.rows, ranks.ecr)),
        }
    files = {
        f"{name}.json": _json([b.rows[p] for p in sorted(b.rows)]) for name, b in built.items()
    }
    files["effects.json"] = effects_text
    files["events.json"] = _json([e.to_dict() for e in sorted(keep, key=lambda e: e.id)])
    files["report.json"] = _json(report)
    if ranks is not None:
        files["ranks.json"] = ranks.text
    request.out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (request.out / name).write_bytes(text.encode("utf-8"))
    return Done(_lines(request, newest, outcomes, built, skipped))


def _lines(
    request: Request,
    newest: Copy,
    outcomes: Sequence[Outcome],
    built: Mapping[str, Built],
    skipped: Sequence[str],
) -> list[str]:
    age = (request.cutoff - newest.taken_at).total_seconds() / 86_400
    lines = [f"newest copy: {newest.name} ({age:.1f} days before the cutoff)"]
    lines += _stale(age)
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
    if skipped:
        lines.append(f"skipped {', '.join(skipped)}: no --ranks file")
    lines += ["seal them with:", seal_command(request, list(built))]
    return lines
