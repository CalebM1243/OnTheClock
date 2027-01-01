"""The audit's one page: what passed, and every doubtful case with its text."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.news.audit import PLANTED

PASS_ALL = 0.95
PASS_CLASS = 0.90
JUDGE_CATCHES = 27
_Z = 1.959964


def wilson(hits: int, n: int) -> tuple[float, float]:
    """The 95% Wilson interval of a share."""
    if n == 0:
        return 0.0, 1.0
    share = hits / n
    scale = 1 + _Z**2 / n
    middle = (share + _Z**2 / (2 * n)) / scale
    half = _Z / scale * math.sqrt(share * (1 - share) / n + _Z**2 / (4 * n * n))
    return max(0.0, middle - half), min(1.0, middle + half)


def _share(hits: int, n: int) -> str:
    if n == 0:
        return "no cases"
    low, high = wilson(hits, n)
    return f"{hits}/{n} = {hits / n:.1%} (95% interval {low:.1%} to {high:.1%})"


@dataclass(frozen=True)
class Verdict:
    ok: bool
    """The audit is complete, the judge counts and precision passes."""
    text: str


def _line(text: object) -> str:
    """News text on one line, unable to start a heading or a list of its own."""
    return " ".join(str(text).split()).replace("<", "&lt;").replace("`", "'")


def _case_lines(case: Mapping[str, Any], answer: Mapping[str, Any]) -> list[str]:
    claim = case.get("claim")
    said = ", ".join(f"{k}: {v}" for k, v in claim.items()) if claim else ""
    head = f"- **{case['case']}** {answer.get('verdict')}"
    if said:
        head += f" · claim: {_line(said)}"
    if answer.get("class"):
        head += f" · missed: {_line(answer['class'])}"
    out = [head, f"  - judge: {_line(answer.get('reason', ''))}"]
    for article in case.get("evidence", [case]):
        if "quote" in article:
            out.append(f"  - quote: {_line(article['quote'])}")
        out.append(f"  - title: {_line(article['title'])}")
        out.append(f"  - summary: {_line(article['desc'])} ({_line(article['published'])})")
    return out


def _by_class(
    sample: Sequence[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
    population: Mapping[str, int],
) -> tuple[list[str], list[str], float]:
    """(table lines, classes under the bar, the share weighted to all events)."""
    lines = ["| class | events | sampled | supported (95% interval) |", "|---|---|---|---|"]
    weak, weighted, weight = [], 0.0, 0
    for name, events in sorted(population.items()):
        mine = [c for c in sample if c["class"] == name and c["case"] in answers]
        hits = sum(answers[c["case"]]["verdict"] == "supported" for c in mine)
        lines.append(f"| {name} | {events} | {len(mine)} | {_share(hits, len(mine))} |")
        if mine:
            weighted += events * hits / len(mine)
            weight += events
            if hits / len(mine) < PASS_CLASS:
                weak.append(name)
    return lines, weak, weighted / weight if weight else 0.0


def _by_run(
    runs: Sequence[str],
    sample: Sequence[Mapping[str, Any]],
    answers: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    """Each run's own supported share. No pass mark: it shows whether one run's news did
    better than another's."""
    lines = ["| run | supported (95% interval) |", "|---|---|"]
    for run in runs:
        mine = [c for c in sample if run in c.get("runs", ()) and c["case"] in answers]
        hits = sum(answers[c["case"]]["verdict"] == "supported" for c in mine)
        lines.append(f"| {run} | {_share(hits, len(mine))} |")
    return lines


def report(
    plan: Mapping[str, Any], answers: Mapping[str, Mapping[str, Any]]
) -> tuple[Verdict, str]:
    cases = plan["precision"]
    sample = [c for c in cases if not c["planted"]]
    planted = [c for c in cases if c["planted"]]
    recall = plan["recall"]
    missing = sum(c["case"] not in answers for c in [*cases, *recall])
    asked = [c for c in planted if c["case"] in answers]
    caught = sum(answers[c["case"]]["verdict"] != "supported" for c in asked)
    judged = [c for c in sample if c["case"] in answers]
    hits = sum(answers[c["case"]]["verdict"] == "supported" for c in judged)
    table, weak, weighted = _by_class(sample, answers, plan["population"])
    judge_counts = len(planted) == PLANTED and caught >= JUDGE_CATCHES
    if missing:
        text, ok = f"INCOMPLETE: {missing} case(s) have no answer yet", False
    elif not judge_counts:
        text = (
            f"DOES NOT COUNT: the judge caught {caught} of {len(planted)} planted mistakes "
            f"(it needs {JUDGE_CATCHES} of {PLANTED}); fix its prompt before reading on"
        )
        ok = False
    else:
        # both: the sample as #425 words it, and every event, since small classes are
        # over-sampled and could otherwise hide a weak large one
        enough = bool(judged) and hits >= PASS_ALL * len(judged)
        ok = enough and weighted >= PASS_ALL - 1e-9 and not weak
        text = (
            f"{'PASS' if ok else 'FAIL'}: {_share(hits, len(judged))} of sampled events "
            f"supported, {weighted:.1%} weighted to every event (both need {PASS_ALL:.0%})"
        )
        if weak:
            text += f"; under {PASS_CLASS:.0%}, tighten or switch off: {', '.join(weak)}"
    read = [c for c in recall if c["case"] in answers]
    missed = [c for c in read if answers[c["case"]]["verdict"] == "missed"]
    unsure = sum(answers[c["case"]]["verdict"] == "unclear" for c in read)
    lines = [
        "# News extraction audit",
        "",
        f"**{text}**",
        "",
        f"Runs {', '.join(plan['runs'])}; extracted by {', '.join(plan['models'])}, "
        f"judged by {plan['judge']}; seed {plan['seed']}.",
        f"Judge check: caught {caught} of {len(asked)} planted mistakes.",
        f"Precision over the sample: {_share(hits, len(judged))} (unclear counts against).",
        f"Weighted to every event by class: {weighted:.1%}.",
        f"Items with a missed event: {_share(len(missed), len(read))}; {unsure} unclear.",
        "",
        *table,
        "",
        *_by_run(plan["runs"], sample, answers),
    ]
    if plan.get("off"):
        lines[4:4] = [
            f"**Switched off, neither sampled nor in the final files: {', '.join(plan['off'])}.**",
            "",
        ]
    if plan.get("unfinished"):
        lines[4:4] = [
            f"**{plan['unfinished']} batch(es) of these runs are unfinished and not audited.**",
            "",
        ]
    doubted = [c for c in judged if answers[c["case"]]["verdict"] != "supported"]
    through = [c for c in asked if answers[c["case"]]["verdict"] == "supported"]
    for title, chosen in (
        ("Sampled events not supported", doubted),
        ("Missed events", missed),
        ("Planted mistakes the judge let through", through),
    ):
        lines += ["", f"## {title} ({len(chosen)})", ""]
        for case in chosen:
            lines += _case_lines(case, answers[case["case"]])
    return Verdict(ok, text), "\n".join(lines) + "\n"
