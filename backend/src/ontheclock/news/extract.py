"""``ontheclock news extract``: agents turn the news in the evidence log into events.

A run lives in ``<out>/runs/<id>/``: ``plan.json`` (what each agent gets, fixed when the
run is first made), ``agents/<batch>.json`` (prompt, model, items, every raw answer,
accepted and rejected events, tokens and time), ``events.json`` (all accepted events) and
``manifest.json`` (a hash of each agent's record), whose bytes also go into the evidence
log so the result is time-stamped. Running the same id again skips finished batches.

Everything is capped: time and characters per call, calls per batch, calls and time per
run, two calls at a time. On the plan's usage limit the run stops and says what is left;
it never waits.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ontheclock.adapters.sleeper.snapshots import SnapshotError, exclusive_lock
from ontheclock.news import agent
from ontheclock.news.batches import (
    Batch,
    Item,
    make_batches,
    read_items,
    read_roster,
    render,
    roster_records,
)
from ontheclock.news.events import (
    Event,
    EventError,
    EvidenceIndex,
    Scope,
    check_evidence,
    parse_events,
)
from ontheclock.news.evidence import EvidenceError, EvidenceStore
from ontheclock.news.gdelt import names_player

PROMPT_VERSION = "extract_v2"
DEFAULT_MODEL = "claude-sonnet-5-5"
LISTING_HOSTS = ("spotrac.com",)
"""Sites whose pages are undated contract listings, not news: left out of the batches."""
RUNS = "runs"
LOCK_NAME = ".extract.lock"
RUN_SOURCE = "news.run"
RUN_URL = "https://github.com/CalebM1243/OnTheClock#news-run-"
CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class Limits:
    call_seconds: float = 300.0
    call_chars: int = 150_000
    retry_chars: int = 30_000
    """Kept free in each call for the previous answer and why it was rejected."""
    batch_calls: int = 3
    run_calls: int = 120
    run_seconds: float = 3 * 3600.0
    parallel: int = 2


@dataclass(frozen=True)
class Request:
    out: Path
    cutoff: datetime
    since: datetime | None = None
    model: str = DEFAULT_MODEL
    teams: frozenset[str] | None = None
    program: str = "claude"
    limits: Limits = Limits()
    week_1: date | None = None
    """The day week 1 of the season starts; a run needs it."""
    read: int = 1
    """Which read of the same news this is: a second one is a run of its own."""


def prompt_text() -> str:
    path = resources.files("ontheclock.news") / "prompts" / f"{PROMPT_VERSION}.txt"
    return path.read_text(encoding="utf-8")


def _sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _write(path: Path, value: Any) -> None:
    """Whole or not at all, so a crash leaves no half record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class Plan:
    run_id: str
    folder: Path
    batches: list[Batch]
    notes: list[str]
    saved: dict[str, Any]
    """What ``plan.json`` holds."""


def run_id(request: Request) -> str:
    fields = [
        request.cutoff.astimezone(UTC).isoformat(),
        request.since.astimezone(UTC).isoformat() if request.since else None,
        request.model,
        _sha(prompt_text()),
        request.week_1.isoformat() if request.week_1 else None,
        request.read,
    ]
    return f"{request.cutoff.astimezone(UTC):%Y%m%dT%H%M}-{_sha(json.dumps(fields))[:8]}"


def _already_read(out: Path, this: str, read: int) -> frozenset[tuple[str, str]]:
    """(team, article) of every finished batch of the other runs of the same read: what
    "new since the last pass" leaves out."""
    seen: set[tuple[str, str]] = set()
    for path in (out / RUNS).glob("*/agents/*.json"):
        record = _read(path)
        if path.parent.parent.name != this and record and record.get("status") == "done":
            plan = _read(path.parent.parent / "plan.json") or {}
            if plan.get("read", 1) != read:
                continue
            seen.update((record["team"], key) for key in record["articles"])
    return frozenset(seen)


def _selected(request: Request, items: list[Item]) -> list[Item]:
    return [
        i
        for i in items
        if i.stored_at <= request.cutoff and (request.since is None or i.stored_at > request.since)
    ]


def _is_listing(item: Item) -> bool:
    try:
        host = (urlsplit(item.article).hostname or "").rstrip(".")
    except ValueError:  # not an address at all
        return False
    return any(host == site or host.endswith(f".{site}") for site in LISTING_HOSTS)


def _from_saved(saved: dict[str, Any], batches: Sequence[Batch]) -> list[Batch]:
    """The batches of ``plan.json``, checked against the ones rebuilt from the log."""
    built = {b.name: b for b in batches}
    out = []
    for entry in saved["batches"]:
        batch = built.get(entry["name"])
        if batch is None or [list(r) for r in batch.refs] != entry["refs"]:
            raise EventError(f"{entry['name']}: the log no longer gives this run's batch")
        out.append(batch)
    return out


def make_plan(request: Request) -> Plan:
    """The run's batches: from ``plan.json`` when the id has run before (so a resumed
    run does exactly what was left), else from the log. Writes nothing."""
    if request.week_1 is None:
        raise EventError("a run needs the day week 1 starts (--week-1)")
    store = EvidenceStore(request.out)
    records = store.records()
    name = run_id(request)
    folder = request.out / RUNS / name
    saved = _read(folder / "plan.json")
    roster_lines = roster_records(records, saved["roster_seqs"] if saved else None)
    roster = read_roster(store, roster_lines)
    seqs = None
    if saved:
        seqs = frozenset(ref[0] for entry in saved["batches"] for ref in entry["refs"])
    items, bad = read_items(store, records, seqs)
    limit = request.limits.call_chars - request.limits.retry_chars - len(prompt_text())
    if saved:
        wanted = {tuple(ref) for entry in saved["batches"] for ref in entry["refs"]}
        items = [i for i in items if i.ref in wanted]
        read = frozenset((team, key) for team, key in saved["skipped"])
        listings = saved.get("listings", 0)
    else:
        items = _selected(request, items)
        kept = [i for i in items if not _is_listing(i)]
        listings, items = len(items) - len(kept), kept
        read = frozenset()
        if request.since is None:
            read = _already_read(request.out, name, request.read)
    batches, unnamed = make_batches(items, roster, limit, read)
    if saved:
        batches = _from_saved(saved, batches)
    hide = roster_lines[-1].fetched_at > request.cutoff
    day = request.cutoff.astimezone(UTC).date().isoformat()
    week_1 = request.week_1.isoformat()
    batches = [replace(b, cutoff=day, week_1=week_1, hide_team=hide) for b in batches]
    fetched = {r.seq: r.fetched_at for r in records}
    late = sum(fetched[i.seq] > request.cutoff for b in batches for i in b.items)
    notes = [
        text
        for count, text in (
            (bad, f"{bad} news item(s) or day(s) could not be read"),
            (unnamed, f"{unnamed} item(s) name no player with a Sleeper id"),
            (
                listings,
                f"{listings} contract-listing page(s) left out ({', '.join(LISTING_HOSTS)})",
            ),
            (
                late,
                f"{late} item(s) were logged after the cutoff: their events are not usable at it",
            ),
        )
        if count
    ]
    plan = saved or {
        "run": name,
        "cutoff": request.cutoff.isoformat(),
        "since": request.since.isoformat() if request.since else None,
        "model": request.model,
        "week_1_starts": week_1,
        "read": request.read,
        "listings": listings,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": _sha(prompt_text()),
        "roster_seqs": [r.seq for r in roster_lines],
        "skipped": sorted([team, key] for team, key in read),
        "batches": [{"name": b.name, "team": b.team, "refs": b.refs} for b in batches],
    }
    return Plan(name, folder, batches, notes, plan)


# -------------------------------------------------------------------- checking answers


def _mismatch(event: Event, batch: Batch) -> str:
    """Why the event is not about what this agent was given, or ''. Whether the cited
    item says it is :func:`check_evidence`'s part."""
    if event.scope is Scope.PLAYER:
        names = {p.id: p.name for p in batch.players}
        if event.player_id not in names:
            return "player_id is not one of the players given"
        said, listed = event.player_name or "", names[event.player_id]
        if not (names_player(listed, said) and names_player(said, listed)):
            return "player_name is not the full name of that player_id"
    elif not batch.hide_team and event.team != batch.team:
        return "a team event must be about the team given"
    given = set(batch.refs)
    if any((e.seq, e.item) not in given for e in event.evidence):
        return "the evidence cites an item (seq and item) that was not given"
    return ""


def _unfenced(text: str) -> str:
    lines = text.strip().split("\n")
    if len(lines) > 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return text.strip()


def judge(text: str, batch: Batch, index: EvidenceIndex) -> tuple[list[Event], list[str]] | str:
    """(accepted events, why each other one was rejected), or the reason the whole
    answer could not be read."""
    try:
        events, rejected = parse_events(_unfenced(text))
    except EventError as error:
        return str(error)
    accepted, reasons = [], [f"event {r.index}: {r.reason}" for r in rejected]
    for event in events:
        problem = _mismatch(event, batch) or "; ".join(check_evidence(event, index))
        if problem:
            reasons.append(f"event about {event.key} ({event.event_class.value}): {problem}")
        else:
            accepted.append(event)
    return accepted, reasons


def _retry_prompt(prompt: str, answer: str, reasons: Sequence[str], room: int) -> str:
    why = "\n".join(reasons)[: room // 3]
    said = answer[: room // 2].replace("<", "\\u003c")
    return (
        f"{prompt}\nYour previous answer was:\n<previous>\n{said}\n</previous>\n"
        f"It was rejected for:\n<reasons>\n{why}\n</reasons>\n"
        "Answer again with the whole JSON list, fixed. Leave out what cannot be supported.\n"
    )


# ------------------------------------------------------------------------- the run


@dataclass
class Outcome:
    code: int
    lines: list[str]


class Run:
    """One invocation: shared caps and the reason to stop, across the worker threads."""

    def __init__(
        self,
        request: Request,
        plan: Plan,
        program: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.request, self.plan, self.program, self._clock = request, plan, program, clock
        self.index = EvidenceIndex(EvidenceStore(request.out))
        self.system = prompt_text()
        self.system_file = plan.folder / "system.txt"
        self.deadline = clock() + request.limits.run_seconds
        self.calls = 0
        self.stop: tuple[int, str] | None = None
        self._lock = threading.Lock()

    def _halt(self, code: int, why: str) -> None:
        with self._lock:
            if self.stop is None:
                self.stop = code, why

    def _take_call(self) -> float | None:
        """Seconds the next call may take, or None when the run must not call again."""
        limits = self.request.limits
        with self._lock:
            remaining = self.deadline - self._clock()
            if self.stop is None and (self.calls >= limits.run_calls or remaining <= 0):
                cap = "call" if self.calls >= limits.run_calls else "time"
                self.stop = 4, f"the run's {cap} cap is reached"
            if self.stop is not None:
                return None
            self.calls += 1
            # a lock an hour old is taken for dead; a run may last longer, so show life
            with contextlib.suppress(OSError):
                os.utime(self.request.out / RUNS / LOCK_NAME)
        return min(limits.call_seconds, remaining)

    def _call(self, prompt: str) -> agent.Reply | None:
        timeout = self._take_call()
        if timeout is None:
            return None
        reply = agent.call(self.program, self.request.model, self.system_file, prompt, timeout)
        if reply.status is agent.Status.USAGE_LIMIT:
            resets = reply.limit.get("resetsAt")
            when = ""
            if isinstance(resets, int | float):
                when = f" (resets {datetime.fromtimestamp(resets, UTC):%Y-%m-%d %H:%M} UTC)"
            self._halt(3, f"the plan's usage limit was reached{when}: {reply.detail}")
        elif reply.status is agent.Status.REFUSED:
            self._halt(1, f"refused: {reply.detail}")
        return reply

    def batch(self, batch: Batch) -> None:
        """Ask until the answer is clean, at most ``batch_calls`` times, and record it.
        Nothing is recorded for a batch the run stopped before finishing."""
        prompt = first = render(batch)
        attempts: list[dict[str, Any]] = []
        accepted: dict[str, Event] = {}
        rejected: list[str] | None = None  # None: no answer could be read
        for _ in range(self.request.limits.batch_calls):
            reply = self._call(prompt)
            if reply is None or reply.status in (agent.Status.USAGE_LIMIT, agent.Status.REFUSED):
                return
            verdict: tuple[list[Event], list[str]] | str = reply.detail
            if reply.status is agent.Status.OK:
                verdict = judge(reply.text, batch, self.index)
            reasons = [verdict] if isinstance(verdict, str) else verdict[1]
            attempts.append(
                {
                    "status": reply.status.value,
                    "model": reply.model,
                    "output": reply.text,
                    "problems": reasons,
                    "input_tokens": reply.input_tokens,
                    "output_tokens": reply.output_tokens,
                    "seconds": reply.seconds,
                    "limit": reply.limit,
                }
            )
            if not isinstance(verdict, str):
                # A later answer may leave out what an earlier one got right, so that stays;
                # what it says again about the same subject replaces the earlier version.
                again = {(e.event_class, e.key) for e in verdict[0]}
                accepted = {
                    i: e for i, e in accepted.items() if (e.event_class, e.key) not in again
                } | {e.id: e for e in verdict[0]}
                rejected = reasons
                if not reasons:
                    break
            if reply.status is agent.Status.OK:
                prompt = _retry_prompt(first, reply.text, reasons, self.request.limits.retry_chars)
        self._record(batch, attempts, list(accepted.values()), rejected)

    def _record(
        self,
        batch: Batch,
        attempts: list[dict[str, Any]],
        accepted: list[Event],
        rejected: list[str] | None,
    ) -> None:
        _write(
            self.plan.folder / "agents" / f"{batch.name}.json",
            {
                "batch": batch.name,
                "team": batch.team,
                "status": "failed" if rejected is None else "done",
                "prompt_version": PROMPT_VERSION,
                "prompt_sha256": _sha(self.system),
                "model": self.request.model,
                "refs": batch.refs,
                "articles": [item.key for item in batch.items],
                "attempts": attempts,
                "accepted": [e.to_dict() for e in accepted],
                "rejected": attempts[-1]["problems"] if rejected is None else rejected,
            },
        )


def _record_of(folder: Path, batch: Batch) -> dict[str, Any] | None:
    """The batch's record, if it is about the same items (a name alone proves nothing)."""
    record = _read(folder / "agents" / f"{batch.name}.json")
    if not record or record.get("refs") != [list(ref) for ref in batch.refs]:
        return None
    return dict(record)


def _status(folder: Path, batch: Batch) -> str:
    record = _record_of(folder, batch)
    return str(record.get("status")) if record else "left"


def _finish(plan: Plan, out: Path) -> str:
    """Write ``events.json`` and ``manifest.json``, and log the manifest unless the log
    already holds it. '' or why it could not be logged."""
    done = {b.name: r for b in plan.batches if (r := _record_of(plan.folder, b))}
    _write(plan.folder / "events.json", [e for r in done.values() for e in r["accepted"]])
    manifest = {
        **{k: plan.saved[k] for k in ("run", "cutoff", "since", "model", "prompt_sha256")},
        "batches": {n: _sha((plan.folder / "agents" / f"{n}.json").read_bytes()) for n in done},
        "left": [b.name for b in plan.batches if b.name not in done],
        "events_sha256": _sha((plan.folder / "events.json").read_bytes()),
    }
    _write(plan.folder / "manifest.json", manifest)
    if not done:
        return ""
    body = (plan.folder / "manifest.json").read_bytes()
    url = RUN_URL + plan.run_id
    store = EvidenceStore(out)
    try:
        with store.locked():
            logged = [r for r in store.records() if r.source == RUN_SOURCE and r.url == url]
            if not logged or logged[-1].sha256 != _sha(body):
                store.append(RUN_SOURCE, url, body, datetime.now(UTC))
    except (SnapshotError, EvidenceError) as error:
        return f"the result is NOT in the evidence log yet ({error}): run the same command again"
    return ""


def _chosen(plan: Plan, teams: frozenset[str] | None) -> list[Batch]:
    return [b for b in plan.batches if teams is None or b.team in teams]


def dry_run(request: Request) -> Outcome:
    """What a run would send, calling nothing and writing nothing."""
    plan = make_plan(request)
    system = len(prompt_text())
    todo = [b for b in _chosen(plan, request.teams) if _status(plan.folder, b) != "done"]
    lines = [f"run {plan.run_id}", *plan.notes]
    total = 0
    for batch in todo:
        chars = system + len(render(batch))
        total += chars
        lines.append(
            f"{batch.name}: {len(batch.items)} items, {len(batch.players)} players, {chars} chars"
        )
    lines.append(
        f"{len(todo)} call(s) (up to {len(todo) * request.limits.batch_calls} with retries), "
        f"{total} characters, about {total // CHARS_PER_TOKEN} input tokens"
    )
    return Outcome(0, lines)


def _summary(run: Run, chosen: Sequence[Batch], unlogged: str) -> Outcome:
    plan = run.plan
    states = {b.name: _status(plan.folder, b) for b in chosen}
    records = [r for b in chosen if (r := _record_of(plan.folder, b))]
    tokens_in = sum(a["input_tokens"] for r in records for a in r["attempts"])
    tokens_out = sum(a["output_tokens"] for r in records for a in r["attempts"])
    seconds = sum(a["seconds"] for r in records for a in r["attempts"])
    failed = [n for n, s in states.items() if s == "failed"]
    left = [n for n, s in states.items() if s == "left"]
    lines = [
        f"run {plan.run_id}: {plan.folder}",
        *plan.notes,
        f"{sum(s == 'done' for s in states.values())}/{len(states)} batches done, "
        f"{sum(len(r['accepted']) for r in records)} events accepted, "
        f"{sum(len(r['rejected']) for r in records)} rejected",
        f"this invocation made {run.calls} call(s); the run so far: {tokens_in} input and "
        f"{tokens_out} output tokens, {seconds / 60:.1f} call-minutes",
    ]
    if failed:
        lines.append(f"failed (run again to retry): {', '.join(failed)}")
    code = 1 if failed else 0
    if run.stop is not None:
        code, why = run.stop
        lines.append(f"stopped: {why}")
    if left:
        lines.append(f"left: {', '.join(left)}")
    if unlogged:
        code = code or 1
        lines.append(unlogged)
    return Outcome(code, lines)


def extract(request: Request, clock: Callable[[], float] = time.monotonic) -> Outcome:
    """Run (or resume) one extraction. :class:`agent.AgentError` when it must not start."""
    program = agent.find_program(request.program)
    with exclusive_lock(request.out / RUNS, LOCK_NAME, what="news extraction"):
        plan = make_plan(request)
        chosen = _chosen(plan, request.teams)
        todo = [b for b in chosen if _status(plan.folder, b) != "done"]
        if todo:
            agent.check_sign_in(program)
        _write(plan.folder / "plan.json", plan.saved)
        run = Run(request, plan, program, clock)
        run.system_file.write_text(run.system, encoding="utf-8")
        try:
            _work(run, todo)
        finally:
            unlogged = _finish(plan, request.out)
        return _summary(run, chosen, unlogged)


def _work(run: Run, todo: Sequence[Batch]) -> None:
    """The first batch alone, so that a run which must not call (:class:`agent.Status`)
    makes one call to find out and not two; then the rest, side by side."""
    with ThreadPoolExecutor(max_workers=run.request.limits.parallel) as pool:
        try:
            for part in (todo[:1], todo[1:]):
                list(pool.map(run.batch, part))
        except BaseException:
            run._halt(1, "interrupted")
            agent.stop_all()
            raise
