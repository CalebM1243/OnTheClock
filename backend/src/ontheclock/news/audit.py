"""What the extraction audit (#425) asks a judge: which events and items, and the planted
mistakes that test the judge.

The question is faithfulness only, so it can be asked about past news: does the quoted
text support the event (precision), and did an item the agents took nothing from hold one
(recall). Nothing here reads how any season went.

Precision takes :data:`SAMPLE` events, at least :data:`PER_CLASS` of each class (all of a
class that has fewer), the rest in proportion. :data:`PLANTED` wrong events, each a real
one with its class, detail or player changed, are mixed in; a judge that lets more than a
few through does not count. Every draw comes from one seed.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from ontheclock.news.batches import Item, Player, read_items, read_roster, roster_records
from ontheclock.news.events import (
    CLASSES,
    NICKNAMES,
    SEASON_GAMES,
    Event,
    EventClass,
    EventError,
    Scope,
    parse_event,
)
from ontheclock.news.evidence import EvidenceStore, Record
from ontheclock.news.extract import RUN_SOURCE, RUN_URL, RUNS
from ontheclock.news.gdelt import names_player

SAMPLE = 200
PER_CLASS = 15
RECALL = 100
PLANTED = 30
SEED = 425

Ref = tuple[int, int]

# A planted class must be plainly wrong. An injury, a camp report and a role change can
# all be true of one sentence, and so can a departure and an arrival, so a player's event
# becomes a suspension or a retirement, which text does not support by accident.
_WRONG_CLASS: dict[EventClass, EventClass] = {
    **{c: EventClass.RETIREMENT for c, (scope, _) in CLASSES.items() if scope is Scope.PLAYER},
    EventClass.INJURY: EventClass.SUSPENSION,
    EventClass.RETIREMENT: EventClass.SUSPENSION,
    EventClass.QB_CHANGE: EventClass.COACHING_CHANGE,
    EventClass.COACHING_CHANGE: EventClass.QB_CHANGE,
}
_WRONG_CLASS_DETAIL = {
    EventClass.QB_CHANGE: "new_starter",
    EventClass.COACHING_CHANGE: "head_coach",
}
# the far end of each class's details, never the neighbour
_WRONG_DETAIL = {
    "out_for_season": "back_by_week_1",
    "out_long": "back_by_week_1",
    "out_short": "out_for_season",
    "back_by_week_1": "out_for_season",
    "length_unknown": "out_for_season",
    "traded": "released",
    "released": "traded",
    "free_agent": "traded",
    "signed": "drafted",
    "drafted": "traded",
    "up": "down",
    "down": "up",
    "expected_starter": "depth",
    "rotation": "expected_starter",
    "depth": "expected_starter",
    "positive": "negative",
    "negative": "positive",
    "new_starter": "competition",
    "starter_hurt": "competition",
    "competition": "starter_hurt",
    "head_coach": "coordinator",
    "play_caller": "head_coach",
    "coordinator": "head_coach",
}


Window = tuple[datetime, datetime | None]
"""(cutoff, since) of a run: which news it read."""


@dataclass(frozen=True)
class RunData:
    """What the audited extraction runs read and said."""

    events: list[Event]
    items: Mapping[Ref, Item]
    """Every item a finished batch was given."""
    roster: Mapping[str, Player | None]
    days: Mapping[Ref, str]
    """The day each item's run read news up to."""
    models: frozenset[str]
    week_1: Mapping[Ref, str] = field(default_factory=dict)
    """When week 1 starts, as each item's run was told ('' for a run from before that)."""
    by_run: Mapping[str, tuple[Event, ...]] = field(default_factory=dict)
    """Each run's own events."""
    start: str = ""
    """The one day week 1 starts on, for all the runs."""
    windows: Mapping[str, Window] = field(default_factory=dict)
    """Each run's news: up to when, and since when."""
    unfinished: int = 0
    """Batches of the runs that were never finished, so nothing of theirs is audited."""


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise EventError(f"{path}: not there or unreadable") from None


def _records_of(folder: Path, records: Sequence[Record]) -> tuple[list[dict[str, Any]], int]:
    """The finished batches of a run, and how many are not. Each is checked against the
    run's manifest, and the manifest against the evidence log, so the audit judges what
    the run really said."""
    body = folder / "manifest.json"
    manifest = _json(body)
    logged = [r for r in records if r.source == RUN_SOURCE and r.url == RUN_URL + folder.name]
    if not logged or logged[-1].sha256 != hashlib.sha256(body.read_bytes()).hexdigest():
        raise EventError(f"run {folder.name}: its manifest is not the one in the evidence log")
    out, unfinished = [], len(manifest["left"])
    for name, digest in manifest["batches"].items():
        path = folder / "agents" / f"{name}.json"
        record = _json(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise EventError(f"run {folder.name}: {name} does not match the manifest")
        if record["status"] == "done":
            out.append(record)
        else:
            unfinished += 1
    return out, unfinished


def read_runs(store: EvidenceStore, runs: Sequence[str]) -> RunData:
    records = store.records()
    events: dict[str, Event] = {}
    days: dict[Ref, str] = {}
    models: set[str] = set()
    starts: dict[Ref, str] = {}
    seasons: set[str] = set()
    by_run: dict[str, tuple[Event, ...]] = {}
    windows: dict[str, Window] = {}
    unfinished = 0
    roster: dict[str, Player | None] = {}
    for run in runs:
        folder = store.root / RUNS / run
        if folder.parent != store.root / RUNS or not (folder / "plan.json").is_file():
            raise EventError(f"no run {run!r} under {store.root / RUNS}")
        plan = _json(folder / "plan.json")
        models.add(plan["model"])
        roster |= read_roster(store, roster_records(records, plan["roster_seqs"]))
        finished, left = _records_of(folder, records)
        unfinished += left
        week_1 = plan.get("week_1_starts", "")
        seasons.add(week_1)
        since = plan.get("since")
        windows[run] = (
            datetime.fromisoformat(plan["cutoff"]),
            datetime.fromisoformat(since) if since else None,
        )
        mine: dict[str, Event] = {}
        for record in finished:
            days.update({(seq, item): plan["cutoff"][:10] for seq, item in record["refs"]})
            starts.update({(seq, item): week_1 for seq, item in record["refs"]})
            for raw in record["accepted"]:
                event = parse_event(raw)
                events[event.id] = mine[event.id] = event
        by_run[run] = tuple(mine[k] for k in sorted(mine))
    if len(seasons) > 1:
        raise EventError("these runs were told different starts of week 1: audit them apart")
    found, _ = read_items(store, records, frozenset(seq for seq, _ in days))
    items = {i.ref: i for i in found if i.ref in days}
    lost = len(days) - len(items)
    if lost:
        raise EventError(f"{lost} item(s) of the run(s) can no longer be read from the log")
    ordered = [events[k] for k in sorted(events)]
    start = next(iter(seasons), "")
    return RunData(
        ordered, items, roster, days, frozenset(models), starts, by_run, start, windows, unfinished
    )


def _said(event: Event) -> tuple[object, ...]:
    return event.event_class, event.key, event.team, event.detail, event.games


def agreeing(data: RunData, other: RunData) -> RunData:
    """``data`` with only the events the second read also reports. A run is confirmed only
    by the second read of the same news (the same cutoff and since), so one month's read
    never confirms another's."""
    if other.start != data.start:
        raise EventError("the second read was told a different start of week 1")
    by_run = {}
    for run, mine in data.by_run.items():
        same = [r for r, window in other.windows.items() if window == data.windows[run]]
        if not same:
            raise EventError(f"run {run}: no second read with the same cutoff and since")
        also = {_said(e) for r in same for e in other.by_run[r]}
        by_run[run] = tuple(e for e in mine if _said(e) in also)
    kept = {e.id for mine in by_run.values() for e in mine}
    return replace(data, events=[e for e in data.events if e.id in kept], by_run=by_run)


def without(data: RunData, off: Collection[str]) -> RunData:
    """``data`` with no event of the classes that are switched off."""

    def keep(event: Event) -> bool:
        return event.event_class.value not in off

    return replace(
        data,
        events=[e for e in data.events if keep(e)],
        by_run={run: tuple(e for e in mine if keep(e)) for run, mine in data.by_run.items()},
    )


# ---------------------------------------------------------------- the draws


def allocate(
    counts: Mapping[str, int], total: int = SAMPLE, least: int = PER_CLASS
) -> dict[str, int]:
    """How many to take of each class: ``least`` (or all), then the rest of ``total`` in
    proportion to what each class still has, the largest remainders first."""
    take = {name: min(least, n) for name, n in counts.items()}
    spare = {name: n - take[name] for name, n in counts.items()}
    room = min(total - sum(take.values()), sum(spare.values()))
    if room <= 0:
        return take
    target = sum(take.values()) + room
    whole = sum(spare.values())
    for name in counts:
        take[name] += room * spare[name] // whole
    order = sorted(counts, key=lambda n: (-(room * spare[n] % whole), n))
    for name in order[: target - sum(take.values())]:
        take[name] += 1
    return take


def sample_events(events: Sequence[Event], rng: random.Random) -> list[Event]:
    by_class: dict[str, list[Event]] = {}
    for event in events:
        by_class.setdefault(event.event_class.value, []).append(event)
    take = allocate({name: len(found) for name, found in by_class.items()})
    return [e for name in sorted(by_class) for e in rng.sample(by_class[name], take[name])]


# ---------------------------------------------------------------- planting mistakes


def _texts(event: Event, data: RunData) -> list[str]:
    items = [data.items[(e.seq, e.item or 0)] for e in event.evidence]
    return [text for i in items for text in (i.title, i.desc)]


def _wrong_class(event: Event, data: RunData, rng: random.Random) -> Event:
    new = _WRONG_CLASS[event.event_class]
    return replace(
        event,
        event_class=new,
        detail=_WRONG_CLASS_DETAIL.get(new),
        games=6 if new is EventClass.SUSPENSION else None,
    )


def _wrong_detail(event: Event, data: RunData, rng: random.Random) -> Event | None:
    if event.games is not None:
        return replace(event, games=(event.games + 7) % SEASON_GAMES + 1)
    if event.detail is None:
        return None
    if event.event_class is EventClass.ARRIVAL and event.detail == "traded":
        return replace(event, detail="drafted")  # nobody is "released" into a team
    return replace(event, detail=_WRONG_DETAIL[event.detail])


def _wrong_subject(event: Event, data: RunData, rng: random.Random) -> Event | None:
    """Another player (of his team, if one will do) or team, one the text does not name."""
    texts = _texts(event, data)
    lower = " ".join(texts).casefold()
    if event.scope is Scope.TEAM:
        teams = sorted(t for t, nick in NICKNAMES.items() if t != event.team and nick not in lower)
        return replace(event, team=rng.choice(teams)) if teams else None
    players = sorted({p.id: p for p in data.roster.values() if p}.values(), key=lambda p: p.id)
    mine = next((p.team for p in players if p.id == event.player_id), "")
    others = [
        p
        for p in players
        if p.id != event.player_id
        and not names_player(p.name, *texts)
        and p.name.split()[-1].casefold() not in lower
    ]
    pool = [p for p in others if p.team == mine] or others
    if not pool:
        return None
    other = rng.choice(pool)
    return replace(event, player_id=other.id, player_name=other.name)


_PLANTS = {"class": _wrong_class, "detail": _wrong_detail, "player": _wrong_subject}


def plant(
    sources: Sequence[Event], data: RunData, rng: random.Random, total: int = PLANTED
) -> list[tuple[str, Event]]:
    """Up to ``total`` wrong events (what was changed, the event), a third of each kind
    where the events allow, taken from ``sources`` in their order."""
    out: list[tuple[str, Event]] = []
    queues = {}
    for n, kind in enumerate(_PLANTS):
        # each kind starts a third further on, so that few events are used twice
        start = n * len(sources) // len(_PLANTS)
        queues[kind] = [*sources[start:], *sources[:start]]
    while len(out) < total and any(queues.values()):
        for kind, queue in queues.items():
            while queue and len(out) < total:
                wrong = _PLANTS[kind](queue.pop(0), data, rng)
                if wrong is not None:
                    out.append((kind, wrong))
                    break
    return out


# ---------------------------------------------------------------- the cases


def _claim(event: Event) -> dict[str, Any]:
    out: dict[str, Any] = {"class": event.event_class.value}
    if event.player_name:
        out["player"] = event.player_name
    if event.team:
        out["team"] = f"{event.team} ({NICKNAMES[event.team].title()})"
    if event.detail:
        out["detail"] = event.detail
    if event.games:
        out["games"] = event.games
    return out


def _article(item: Item, data: RunData) -> dict[str, Any]:
    return {
        "title": item.title,
        "desc": item.desc,
        "published": item.published or "date unknown",
        "stored_at": item.stored_at.isoformat(),
        "news_up_to": data.days[item.ref],
        "week_1_starts": data.week_1.get(item.ref, ""),
    }


def _precision_case(event: Event, data: RunData) -> dict[str, Any]:
    evidence = []
    for cited in event.evidence:
        ref = (cited.seq, cited.item or 0)
        evidence.append({"quote": cited.quote, **_article(data.items[ref], data)})
    return {"claim": _claim(event), "evidence": evidence}


def _runs_of(event: Event, data: RunData) -> list[str]:
    return [run for run, mine in data.by_run.items() if any(e.id == event.id for e in mine)]


def precision_cases(data: RunData, rng: random.Random) -> list[dict[str, Any]]:
    """The sample and the planted mistakes, shuffled and numbered. Only ``case``,
    ``claim`` and ``evidence`` are shown to the judge."""
    sampled = sample_events(data.events, rng)
    chosen = {e.id for e in sampled}
    # plant from events outside the sample first, so the judge rarely sees both
    rest = [e for e in data.events if e.id not in chosen]
    rng.shuffle(rest)
    cases = [
        {
            "planted": "",
            "class": e.event_class.value,
            "runs": _runs_of(e, data),
            **_precision_case(e, data),
        }
        for e in sampled
    ]
    for kind, event in plant([*rest, *sampled], data, rng):
        cases.append(
            {"planted": kind, "class": event.event_class.value, **_precision_case(event, data)}
        )
    rng.shuffle(cases)
    return [{"case": f"p{n:03}", **case} for n, case in enumerate(cases, 1)]


def recall_cases(data: RunData, rng: random.Random, total: int = RECALL) -> list[dict[str, Any]]:
    """``total`` articles no event cites, each with what was recorded about its players
    (an agent reports a happening once, however many articles tell it)."""
    cited = {data.items[(c.seq, c.item or 0)].key for e in data.events for c in e.evidence}
    pool = {i.key: i for ref, i in sorted(data.items.items()) if i.key not in cited}
    keys = rng.sample(sorted(pool), min(total, len(pool)))
    cases = []
    for n, key in enumerate(keys, 1):
        item = pool[key]
        players = [p for g in item.players if (p := data.roster.get(g)) is not None]
        ids, teams = {p.id for p in players}, {p.team for p in players}
        cases.append(
            {
                "case": f"r{n:03}",
                **_article(item, data),
                "players": [{"name": p.name, "team": p.team} for p in players],
                "already_recorded": [
                    _claim(e)
                    for e in data.events
                    if (e.player_id in ids if e.scope is Scope.PLAYER else e.team in teams)
                ],
            }
        )
    return cases
