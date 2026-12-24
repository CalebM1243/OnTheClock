"""``ontheclock news audit``: a second model judges what ``news extract`` said (#425).

An audit lives in ``<out>/audits/<id>/``: ``plan.json`` (every case, fixed when the audit
is first made), ``calls/<name>.json`` (cases asked, raw answers, tokens) and
``report.md``. Running the same command again asks only the cases without an answer.

The calls go through the extraction's runner, under its lock and its caps (:class:`Limits`):
the same guards on sign-in and billing, a stop at the plan's usage limit, two at a time.
The judge gets no tools and nothing but the cases, and nothing here reads how a season went.
"""

from __future__ import annotations

import json
import random
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.snapshots import exclusive_lock
from ontheclock.news import agent, audit, extract
from ontheclock.news.audit_report import report as audit_report
from ontheclock.news.events import EventClass, EventError
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.extract import CHARS_PER_TOKEN, Limits, Outcome

JUDGE_MODEL = "claude-opus-5-6"
AUDITS = "audits"
CASES_PER_CALL = 10
MAX_REASON = 500
PROMPTS = {"precision": "audit_precision_v2", "recall": "audit_recall_v2"}
KEPT_ON = frozenset({EventClass.INJURY, EventClass.SUSPENSION, EventClass.ROLE_CHANGE})
"""The classes the 2026 test's main question rests on: they cannot be switched off."""
VERDICTS = {
    "precision": frozenset({"supported", "not_supported", "unclear"}),
    "recall": frozenset({"missed", "none", "unclear"}),
}
_SHOWN = {
    "precision": ("case", "claim", "evidence"),
    "recall": (
        "case",
        "title",
        "desc",
        "published",
        "stored_at",
        "news_up_to",
        "week_1_starts",
        "players",
        "already_recorded",
    ),
}


@dataclass(frozen=True)
class Request:
    out: Path
    runs: tuple[str, ...]
    agree_with: tuple[str, ...] = ()
    """Runs of a second, independent read: only events both report are audited."""
    model: str = JUDGE_MODEL
    seed: int = audit.SEED
    program: str = "claude"
    limits: Limits = field(default_factory=Limits)
    off: tuple[str, ...] = ()
    """Classes left out of the sample and the final files."""


def class_definitions() -> str:
    """The classes as the extracting agents were told them."""
    text = extract.prompt_text()
    start, end = text.index("Classes (about"), text.index("Give one event per")
    return text[start:end].strip()


def system_text(kind: str) -> str:
    path = resources.files("ontheclock.news") / "prompts" / f"{PROMPTS[kind]}.txt"
    return path.read_text(encoding="utf-8").replace("{CLASSES}", class_definitions())


def render(kind: str, cases: Sequence[Mapping[str, Any]]) -> str:
    """The user message: only what the judge may see (never which cases are planted)."""
    shown = [{k: case[k] for k in _SHOWN[kind]} for case in cases]
    body = json.dumps(shown, ensure_ascii=False, indent=0).replace("<", "\\u003c")
    return f"<data>\n{body}\n</data>\n"


def read_answers(kind: str, text: str, asked: frozenset[str]) -> dict[str, dict[str, str]]:
    """The valid answers in ``text``, by case id; anything else is left unanswered."""
    try:
        raw = json.loads(extract._unfenced(text))
    except ValueError:
        return {}
    out: dict[str, dict[str, str]] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        case, verdict, reason = entry.get("case"), entry.get("verdict"), entry.get("reason")
        if not isinstance(case, str) or case not in asked or case in out:
            continue
        if not isinstance(verdict, str) or verdict not in VERDICTS[kind]:
            continue
        answer = {"verdict": verdict, "reason": str(reason or "")[:MAX_REASON]}
        if verdict == "missed":
            if entry.get("class") not in [c.value for c in EventClass]:
                continue
            answer["class"] = entry["class"]
        out[case] = answer
    return out


# ------------------------------------------------------------------------- the plan


def audit_id(request: Request) -> str:
    fields = [
        sorted(request.runs),
        sorted(request.agree_with),
        request.model,
        request.seed,
        sorted(set(request.off)),
        *(extract._sha(system_text(kind)) for kind in PROMPTS),
    ]
    return f"audit-{extract._sha(json.dumps(fields))[:12]}"


def make_plan(request: Request) -> tuple[Path, dict[str, Any]]:
    """The audit's folder and cases: from ``plan.json`` if it exists, else drawn now.
    Writes nothing."""
    if refused := sorted(set(request.off) & KEPT_ON):
        raise EventError(f"{', '.join(refused)} cannot be switched off: the main question uses it")
    name = audit_id(request)
    folder = request.out / AUDITS / name
    if (saved := extract._read(folder / "plan.json")) is not None:
        return folder, dict(saved)
    store = EvidenceStore(request.out)
    data = audit.read_runs(store, request.runs)
    if request.agree_with:
        data = audit.agreeing(data, audit.read_runs(store, request.agree_with))
    off = sorted(set(request.off))
    checked = audit.without(data, off)
    if request.model in data.models:
        raise EventError(f"the judge must not be the model that extracted ({request.model})")
    if not checked.events:
        raise EventError("these runs hold no events to audit")
    rng = random.Random(request.seed)  # noqa: S311 - a repeatable sample, not a secret
    population: dict[str, int] = {}
    for event in checked.events:
        population[event.event_class.value] = population.get(event.event_class.value, 0) + 1
    return folder, {
        "audit": name,
        "runs": list(request.runs),
        "agree_with": list(request.agree_with),
        "models": sorted(data.models),
        "judge": request.model,
        "seed": request.seed,
        "population": population,
        "unfinished": data.unfinished,
        "off": off,
        "final": {run: [e.to_dict() for e in mine] for run, mine in checked.by_run.items()},
        "precision": audit.precision_cases(checked, rng),
        # recall reads against everything recorded: a class that is off was not missed
        "recall": audit.recall_cases(data, rng),
    }


def _write_final(folder: Path, final: Mapping[str, list[Any]]) -> list[str]:
    """The events that passed, one file per audited run, and each file's SHA-256."""
    lines = []
    for run, events in final.items():
        path = folder / f"final-{run}.json"
        extract._write(path, events)
        lines.append(f"{path}: {len(events)} event(s), sha256 {extract._sha(path.read_bytes())}")
    return lines


def _answers(folder: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for path in sorted((folder / "calls").glob("*.json")):
        record = extract._read(path)
        if record:
            out.update(record["answers"])
    return out


def _calls(plan: Mapping[str, Any], done: Mapping[str, object]) -> list[tuple[str, list[Any]]]:
    """(kind, cases) of every call still to make."""
    out = []
    for kind in PROMPTS:
        left = [c for c in plan[kind] if c["case"] not in done]
        out += [(kind, left[i : i + CASES_PER_CALL]) for i in range(0, len(left), CASES_PER_CALL)]
    return out


def dry_run(request: Request) -> Outcome:
    """What an audit would send, calling nothing and writing nothing."""
    folder, plan = make_plan(request)
    todo = _calls(plan, _answers(folder))
    total = sum(len(system_text(kind)) + len(render(kind, cases)) for kind, cases in todo)
    planted = sum(bool(c["planted"]) for c in plan["precision"])
    return Outcome(
        0,
        [
            f"{plan['audit']}: {len(plan['precision']) - planted} events and {planted} planted "
            f"mistakes, {len(plan['recall'])} items for recall",
            f"{len(todo)} call(s) (up to {len(todo) * request.limits.batch_calls} with retries), "
            f"{total} characters, about {total // CHARS_PER_TOKEN} input tokens",
        ],
    )


# ------------------------------------------------------------------------- the run


def _ask(runner: extract.Run, folder: Path, kind: str, cases: Sequence[Mapping[str, Any]]) -> None:
    """Ask until every case is answered, at most ``batch_calls`` times. What was answered
    is kept even if the run stops."""
    answers: dict[str, dict[str, str]] = {}
    attempts: list[dict[str, Any]] = []
    for _ in range(runner.request.limits.batch_calls):
        left = [c for c in cases if c["case"] not in answers]
        reply = runner._call(render(kind, left)) if left else None
        if reply is None or reply.status in (agent.Status.USAGE_LIMIT, agent.Status.REFUSED):
            break
        attempts.append(
            {
                "status": reply.status.value,
                "model": reply.model,
                "output": reply.text,
                "detail": reply.detail,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "seconds": reply.seconds,
            }
        )
        if reply.status is agent.Status.OK:
            answers |= read_answers(kind, reply.text, frozenset(c["case"] for c in left))
    if attempts:
        name = f"{kind}-{cases[0]['case']}-{datetime.now(UTC):%Y%m%dT%H%M%S%f}"
        extract._write(
            folder / "calls" / f"{name}.json",
            {"kind": kind, "answers": answers, "attempts": attempts},
        )


def _work(runner: extract.Run, folder: Path, todo: Sequence[tuple[str, list[Any]]]) -> None:
    """The first call alone (as extraction does), then the rest of each kind side by side:
    each kind has its own instructions."""
    with ThreadPoolExecutor(max_workers=runner.request.limits.parallel) as pool:
        try:
            for kind in PROMPTS:
                runner.system_file = folder / f"system-{kind}.txt"
                runner.system_file.write_text(system_text(kind), encoding="utf-8")
                mine = [cases for k, cases in todo if k == kind]
                for part in (mine[:1], mine[1:]):
                    list(pool.map(lambda cases, k=kind: _ask(runner, folder, k, cases), part))
        except BaseException:
            runner._halt(1, "interrupted")
            agent.stop_all()
            raise


def run_audit(request: Request, clock: Callable[[], float] = time.monotonic) -> Outcome:
    """Run (or resume) one audit. Exit code 0 passed, 2 finished but did not pass, 1 an
    error or cases left unanswered, 3 the plan's usage limit, 4 a cap."""
    program = agent.find_program(request.program)
    with exclusive_lock(request.out / extract.RUNS, extract.LOCK_NAME, what="news audit"):
        folder, plan = make_plan(request)
        todo = _calls(plan, _answers(folder))
        if todo:
            agent.check_sign_in(program)
        extract._write(folder / "plan.json", plan)
        # the runner of extraction, for its caps and its stop on the usage limit
        shared = extract.Request(
            request.out,
            datetime.now(UTC),
            model=request.model,
            program=request.program,
            limits=request.limits,
        )
        holder = extract.Plan(plan["audit"], folder, [], [], {})
        runner = extract.Run(shared, holder, program, clock)
        _work(runner, folder, todo)
        answers = _answers(folder)
        verdict, page = audit_report(plan, answers)
        (folder / "report.md").write_text(page, encoding="utf-8")
        final = _write_final(folder, plan["final"]) if verdict.ok else []
    left = len(_calls(plan, answers))
    lines = [
        f"{plan['audit']}: {folder / 'report.md'}",
        verdict.text,
        f"this invocation made {runner.calls} call(s)",
        *final,
    ]
    code = 0 if verdict.ok else 1 if left else 2
    if runner.stop is not None:
        code, why = runner.stop
        lines.append(f"stopped: {why}")
    return Outcome(code, lines)
