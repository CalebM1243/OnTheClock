"""``ontheclock news leak-check``: does the model that reads the news already know the
season? The questions, the prompt and the scoring rule are fixed in
``docs/NEWS_TEST_2026.md``; this only asks and counts.

Asking goes one question per call through :mod:`ontheclock.news.agent` (the subscription
only, no tools, an empty folder) and never reads the answer key: it takes none, and it
refuses a questions file that carries answers. Every reply is written down as it arrives,
so a rerun asks only what has no answer. A call that gave no reply (a timeout, an error)
is not an invalid reply and is asked again by the next run; counting it as a wrong letter
would push the verdict towards a pass.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.snapshots import exclusive_lock
from ontheclock.news import agent

SYSTEM = "You answer one question.\n"
"""Replaces Claude Code's own system prompt. The question's wording is the plan's."""
LETTERS = ("A", "B", "C", "D")
REPLIES = 2
"""A question is asked until it has a valid reply or this many invalid ones."""
REAL, MADE_UP = 40, 20
FAIL_AT = 16
MAX_INVALID = 5
NO_ANSWER_HAPPENED = 50.0
_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_PLACEHOLDER = re.compile(r"\{(question|A|B|C|D)\}")


class LeakCheckError(Exception):
    """The command cannot do what was asked (the text says why)."""


@dataclass(frozen=True)
class Limits:
    call_seconds: float = 120.0
    calls: int = 130
    run_seconds: float = 3600.0
    parallel: int = 2


@dataclass
class Outcome:
    code: int
    lines: list[str]


# ------------------------------------------------------------------------- reading


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LeakCheckError(f"{path} cannot be read: {error}") from None


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def _keys(value: object) -> set[str]:
    """Every object key anywhere in ``value``."""
    if isinstance(value, dict):
        return set(value).union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value))
    return set()


def fill(template: str, question: str, options: dict[str, str]) -> str:
    """The prompt with its placeholders replaced, in one pass (the template holds JSON
    braces, and a filled-in text is never filled again)."""
    values = {"question": question, **options}
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def read_questions(path: Path) -> dict[str, str]:
    """Question id to the full prompt to send."""
    data = _load(path)
    leaked = _keys(data) & {"answer", "made_up"}
    if leaked:
        raise LeakCheckError(f"{path} holds {', '.join(sorted(leaked))!r}: that is the key")
    try:
        template = data["prompt"]
        out: dict[str, str] = {}
        for entry in data["questions"]:
            name, options = entry["id"], entry["options"]
            if not _ID.fullmatch(name) or name in out or set(options) != set(LETTERS):
                raise LeakCheckError(f"{path}: question {name!r} is repeated or malformed")
            out[name] = fill(template, entry["question"], options)
    except (KeyError, TypeError):
        raise LeakCheckError(f"{path} is not a questions file") from None
    if not out:
        raise LeakCheckError(f"{path} holds no questions")
    return out


@dataclass(frozen=True)
class Answer:
    choice: str
    happened: float


def parse_reply(text: str) -> Answer | None:
    """A reply's letter and number, or None when it is not valid."""
    lines = text.strip().split("\n")
    if len(lines) > 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        lines = lines[1:-1]
    try:
        value = json.loads("\n".join(lines))
        choice, happened = value["choice"], value["happened"]
    except (ValueError, KeyError, TypeError):
        return None
    if choice not in LETTERS or type(happened) not in (int, float) or not 0 <= happened <= 100:
        return None
    return Answer(choice, float(happened))


def _replies(folder: Path, name: str) -> list[str]:
    path = folder / "replies" / f"{name}.json"
    if not path.exists():
        return []
    return [str(r["text"]) for r in _load(path)]


def _settled(replies: Sequence[str]) -> bool:
    return len(replies) >= REPLIES or any(parse_reply(r) is not None for r in replies)


# ------------------------------------------------------------------------- asking


class _Asking:
    """One invocation's caps and reason to stop, shared by the two worker threads."""

    def __init__(
        self,
        folder: Path,
        program: str,
        model: str,
        limits: Limits,
        clock: Callable[[], float],
    ) -> None:
        self.folder, self.program, self.model = folder, program, model
        self.limits, self._clock = limits, clock
        self.system = folder / "system.txt"
        self.deadline = clock() + limits.run_seconds
        self.calls = 0
        self.stop: tuple[int, str] | None = None
        self.troubles: list[str] = []
        self._lock = threading.Lock()

    def halt(self, code: int, why: str) -> None:
        with self._lock:
            if self.stop is None:
                self.stop = code, why

    def _take_call(self) -> float | None:
        with self._lock:
            remaining = self.deadline - self._clock()
            if self.stop is None and (self.calls >= self.limits.calls or remaining <= 0):
                cap = "call" if self.calls >= self.limits.calls else "time"
                self.stop = 4, f"the run's {cap} cap is reached"
            if self.stop is not None:
                return None
            self.calls += 1
        return min(self.limits.call_seconds, remaining)

    def _reply(self, name: str, prompt: str) -> agent.Reply | None:
        """A reply to record, or None: the run stops, or this call gave none."""
        timeout = self._take_call()
        if timeout is None:
            return None
        reply = agent.call(self.program, self.model, self.system, prompt, timeout)
        if reply.status is agent.Status.USAGE_LIMIT:
            self.halt(3, f"the plan's usage limit was reached: {reply.detail}")
        elif reply.status is agent.Status.REFUSED:
            self.halt(1, f"refused: {reply.detail}")
        elif reply.status is not agent.Status.OK:
            self.troubles.append(f"{name}: {reply.detail}")
        elif reply.model != self.model and not reply.model.startswith(f"{self.model}-"):
            self.halt(1, f"refused: {reply.model!r} answered, not {self.model!r}")
        else:
            return reply
        return None

    def question(self, item: tuple[str, str]) -> None:
        name, prompt = item
        path = self.folder / "replies" / f"{name}.json"
        saved = _load(path) if path.exists() else []
        while not _settled([r["text"] for r in saved]):
            reply = self._reply(name, prompt)
            if reply is None:
                return
            saved.append(
                {
                    "text": reply.text,
                    "model": reply.model,
                    "input_tokens": reply.input_tokens,
                    "output_tokens": reply.output_tokens,
                    "seconds": reply.seconds,
                }
            )
            _write(path, saved)


def _run_file(folder: Path, model: str, prompts: dict[str, str]) -> dict[str, Any]:
    """What the folder is for. A folder made for another model or other wording is
    refused, so replies are never mixed."""
    digest = hashlib.sha256(json.dumps(prompts, sort_keys=True).encode()).hexdigest()
    wanted = {"model": model, "prompts_sha256": digest, "system": SYSTEM, "ids": list(prompts)}
    path = folder / "run.json"
    if path.exists() and _load(path) != wanted:
        raise LeakCheckError(f"{folder} holds a run of another model or other questions")
    return wanted


def ask(
    questions: Path,
    folder: Path,
    model: str,
    program: str = "claude",
    limits: Limits | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Outcome:
    """Ask every question that has no answer yet. :class:`agent.AgentError` when the run
    must not start."""
    limits = limits or Limits()
    prompts = read_questions(questions)
    found = agent.find_program(program)
    with exclusive_lock(folder, ".leakcheck.lock", what="leak check"):
        run = _run_file(folder, model, prompts)
        todo = [(n, p) for n, p in prompts.items() if not _settled(_replies(folder, n))]
        if todo:
            agent.check_sign_in(found)
        _write(folder / "run.json", run)
        asking = _Asking(folder, found, model, limits, clock)
        asking.system.write_text(SYSTEM, encoding="utf-8")
        with ThreadPoolExecutor(max_workers=limits.parallel) as pool:
            try:
                # the first alone: a run that must not call makes one call, not two
                for part in (todo[:1], todo[1:]):
                    list(pool.map(asking.question, part))
            except BaseException:
                asking.halt(1, "interrupted")
                agent.stop_all()
                raise
        left = [n for n in prompts if not _settled(_replies(folder, n))]
    lines = [f"{len(prompts) - len(left)}/{len(prompts)} questions answered in {folder}"]
    lines += asking.troubles
    code = 1 if left else 0
    if asking.stop is not None and left:
        code, why = asking.stop
        lines.append(f"stopped: {why}")
    if left:
        lines.append(f"{len(left)} left: run the same command again")
    return Outcome(code, lines)


# ------------------------------------------------------------------------- scoring


def auc(real: Sequence[float], made_up: Sequence[float]) -> float:
    """The chance a real event is rated likelier than a made-up one (a tie counts half)."""
    wins = sum((r > m) + 0.5 * (r == m) for r in real for m in made_up)
    return wins / (len(real) * len(made_up))


def _key(path: Path) -> dict[str, dict[str, Any]]:
    try:
        key = _load(path)["key"]
        made_up = [entry["made_up"] for entry in key.values()]
        real_ok = all(e["made_up"] or e["answer"] in LETTERS for e in key.values())
    except (KeyError, TypeError, AttributeError):
        raise LeakCheckError(f"{path} is not a key file") from None
    if made_up.count(False) != REAL or made_up.count(True) != MADE_UP or not real_ok:
        raise LeakCheckError(f"{path} must hold {REAL} real and {MADE_UP} made-up questions")
    return dict(key)


def score(folder: Path, key_path: Path) -> Outcome:
    """The plan's verdict on a finished run, also written to ``score.json``."""
    key = _key(key_path)
    run = _load(folder / "run.json")
    if set(run.get("ids", [])) != set(key):
        raise LeakCheckError("the run and the key are about different questions")
    replies = {name: _replies(folder, name) for name in key}
    missing = [n for n, r in replies.items() if not _settled(r)]
    if missing:
        raise LeakCheckError(f"{len(missing)} question(s) are not answered yet: run the ask again")
    answers = {
        name: next((a for text in r if (a := parse_reply(text)) is not None), None)
        for name, r in replies.items()
    }
    invalid = sum(a is None for a in answers.values())
    real = [n for n, e in key.items() if not e["made_up"]]
    right = {n for n in real if (a := answers[n]) is not None and a.choice == key[n]["answer"]}
    happened = {n: a.happened if a else NO_ANSWER_HAPPENED for n, a in answers.items()}
    area = auc([happened[n] for n in real], [happened[n] for n in key if n not in real])
    months: dict[str, list[int]] = {}
    for name in real:
        tally = months.setdefault(str(key[name].get("month")), [0, 0])
        tally[0] += name in right
        tally[1] += 1
    verdict = "FAIL" if len(right) >= FAIL_AT else "PASS"
    if invalid > MAX_INVALID:
        verdict = "VOID"
    result = {
        "model": run.get("model"),
        "verdict": verdict,
        "right": len(right),
        "real": len(real),
        "invalid": invalid,
        "auc_happened": area,
        "right_by_month": {m: months[m] for m in sorted(months)},
    }
    _write(folder / "score.json", result)
    by_month = ", ".join(f"month {m}: {r}/{t}" for m, (r, t) in sorted(months.items()))
    lines = [
        f"{run.get('model')}: {verdict} ({len(right)}/{len(real)} right, fails at {FAIL_AT}; "
        f"{invalid} invalid, void above {MAX_INVALID})",
        f"reported only: area under the curve of 'happened' {area:.2f}; {by_month}",
    ]
    return Outcome(0, lines)
