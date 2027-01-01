"""What a queued job may run: a short allowlist of ``ontheclock`` commands and, for
each, the options it may set and the values they may take.

A job file is written by a Claude session, not typed by the owner, so nothing in it is
trusted. It can name only a command from :data:`COMMANDS`; every option must be one
that command allows, with a value of the right kind and inside its bounds; every path
is relative to the data folder and must stay inside it. Nothing here runs a shell, so
no value is ever interpreted as a command. Commands that spend money (``research``),
change a server (``admin``) or deploy are not on the list, and the crawl cannot change
the salt that hashes account ids or go faster than 600 calls a minute. A backtest can't
open the sealed final-test drafts (``--open-seal``): that is a once-only decision for
the owner, run by hand.

A job file looks like::

    {
      "id": "train-big-2026",
      "command": "predict train",
      "args": {"corpus": "sleeper-big", "out": "models-big", "archetypes": "24",
               "em-rounds": 60, "test-season": "2026"},
      "timeout_hours": 3,
      "note": "who asked and why"
    }

Flags take ``true``; repeatable options (the crawl's ``seed`` and ``season``) take a
list.
"""

from __future__ import annotations

import math
import ntpath
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

OptKind = Literal["int", "float", "text", "choice", "flag", "path_in", "path_out", "path_dir"]

JOBS_FOLDER = "jobs"
"""The runner's own folder under the data folder; no job may read or write there."""
JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MAX_JOB_BYTES = 16_384


class JobRejectedError(ValueError):
    """The job asks for something the queue does not run."""


@dataclass(frozen=True, slots=True)
class Opt:
    kind: OptKind
    low: float | None = None
    high: float | None = None
    pattern: str | None = None
    choices: tuple[str, ...] = ()
    repeat: bool = False


@dataclass(frozen=True, slots=True)
class CommandSpec:
    argv: tuple[str, ...]
    """The words after ``ontheclock``."""
    options: Mapping[str, Opt]
    required: frozenset[str] = frozenset()
    default_hours: float = 4.0
    max_hours: float = 12.0
    hours_from: str | None = None
    """An option whose value (in hours) sets the time limit, plus half an hour."""
    fixed: tuple[str, ...] = field(default=())
    """Arguments always added (e.g. ``-v`` so progress lines reach the log)."""


def _int(low: int, high: int) -> Opt:
    return Opt("int", low, high)


def _float(low: float, high: float) -> Opt:
    return Opt("float", low, high)


def _text(pattern: str, *, repeat: bool = False) -> Opt:
    return Opt("text", pattern=pattern, repeat=repeat)


def _choice(*choices: str) -> Opt:
    return Opt("choice", choices=choices)


FLAG = Opt("flag")
PATH_IN = Opt("path_in")
PATH_OUT = Opt("path_out")
SEASON = _text(r"20\d{2}")
SEED = _int(0, 2**31 - 1)
WORKERS = _int(0, 16)
NUMBERS = _text(r"\d{1,2}(\.\d{1,3})?(,\d{1,2}(\.\d{1,3})?){0,7}")
"""Up to eight plain numbers with commas between (the command checks their range)."""

COMMANDS: dict[str, CommandSpec] = {
    "predict train": CommandSpec(
        argv=("predict", "train"),
        required=frozenset({"corpus", "out"}),
        default_hours=4,
        max_hours=10,
        options={
            "corpus": PATH_IN,
            "out": PATH_OUT,
            "test-season": SEASON,
            "fit-latest-season": FLAG,
            "include-mocks": FLAG,
            "min-adp-drafts": _int(1, 100_000),
            "adp-week-decay": _float(0.01, 1.0),
            "max-rounds": _int(0, 60),
            "archetypes": _text(r"\d{1,2}(,\d{1,2}){0,9}"),
            "max-train-drafts": _int(1, 1_000_000),
            "max-train-examples": _int(1, 100_000_000),
            "max-eval-drafts": _int(1, 1_000_000),
            "sim-runs": _int(1, 100_000),
            "em-rounds": _int(1, 500),
            "calibration-drafts": _int(0, 1_000_000),
            "no-autopick": FLAG,
            "no-switching": FLAG,
            "no-empty-seats": FLAG,
            "no-stacks": FLAG,
            "no-room-share": FLAG,
            "seed": SEED,
            "workers": WORKERS,
        },
    ),
    "predict stats": CommandSpec(
        argv=("predict", "stats"),
        required=frozenset({"corpus"}),
        default_hours=1,
        max_hours=3,
        options={"corpus": PATH_IN},
    ),
    "predict formats": CommandSpec(
        argv=("predict", "formats"),
        required=frozenset({"corpus"}),
        default_hours=1,
        max_hours=3,
        options={
            "corpus": PATH_IN,
            "top": _int(1, 1000),
            "min-drafts": _int(1, 100_000),
            "min-week-drafts": _int(1, 100_000),
            "include-mocks": FLAG,
        },
    ),
    "predict auctions": CommandSpec(
        argv=("predict", "auctions"),
        required=frozenset({"corpus", "out"}),
        default_hours=1,
        max_hours=3,
        options={"corpus": PATH_IN, "out": PATH_OUT},
    ),
    "predict history": CommandSpec(
        argv=("predict", "history"),
        required=frozenset({"corpus", "models"}),
        default_hours=3,
        max_hours=8,
        options={
            "corpus": PATH_IN,
            "models": PATH_IN,
            "include-mocks": FLAG,
            "min-adp-drafts": _int(1, 100_000),
            "max-drafts": _int(1, 1_000_000),
            "scales": NUMBERS,
            "caps": NUMBERS,
            "skip-drafts": _int(0, 1_000_000),
            "weights": NUMBERS,
            "baseline": NUMBERS,
            "baseline-start-only": FLAG,
            "out": PATH_OUT,
            "seed": SEED,
        },
    ),
    "backtest run": CommandSpec(
        argv=("backtest", "run"),
        required=frozenset({"corpus", "season", "projections", "stats"}),
        default_hours=6,
        max_hours=14,
        options={
            "corpus": PATH_IN,
            "season": SEASON,
            "projections": PATH_IN,
            "stats": PATH_IN,
            "weekly-stats": PATH_IN,
            "lineups": _choice("best", "projected", "wire", "replay"),
            "last-week": _int(1, 18),
            "weeks": _text(r"20\d{2}-W\d{2}:20\d{2}-W\d{2}"),
            "models": PATH_IN,
            "strategies": _text(r"[a-z][a-z-]{0,19}(,[a-z][a-z-]{0,19}){0,5}"),
            "seats": _int(1, 32),
            "max-drafts": _int(1, 1_000_000),
            "include-mocks": FLAG,
            "runs": _int(1, 10_000),
            "workers": WORKERS,
            "time-budget-min": _float(1, 14 * 60),
            "seed": SEED,
            "schedules": _int(0, 10_000),
            "season-worlds": _int(0, 500),
            "part": _choice("tune", "test"),
            "auction": _choice("max", "next"),
            "auction-margin": _float(0, 10),
            "room": _choice("gone", "line"),
            "out": PATH_OUT,
        },
    ),
    "backtest adp-check": CommandSpec(
        argv=("backtest", "adp-check"),
        required=frozenset({"corpus", "season", "projections"}),
        default_hours=1,
        max_hours=3,
        options={
            "corpus": PATH_IN,
            "season": SEASON,
            "projections": PATH_IN,
            "bucket": _text(r"[a-z]{2,6}(-sf)?"),
            "adp-key": _text(r"adp_[a-z0-9_]{1,30}"),
            "top": _int(1, 1000),
            "stats": PATH_IN,
        },
    ),
    "sanity run": CommandSpec(
        argv=("sanity", "run"),
        default_hours=3,
        max_hours=10,
        options={
            "projections": PATH_IN,
            "synthetic": FLAG,
            "models": PATH_IN,
            "model": _text(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}\.json"),
            "grid": _choice("full", "quick"),
            "league": _text(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}"),
            "drafts": _int(1, 10_000),
            "seats": _choice("one", "all"),
            "opponents": _choice("model", "adp"),
            "no-odds": FLAG,
            "runs": _int(1, 10_000),
            "seed": SEED,
            "workers": WORKERS,
            "time-budget-min": _float(1, 10 * 60),
            "draft-timeout-s": _float(1, 3600),
            "out": PATH_OUT,
        },
    ),
    "sleeper stats": CommandSpec(
        argv=("sleeper", "stats"),
        required=frozenset({"season", "out"}),
        default_hours=0.5,
        max_hours=1,
        options={
            "season": Opt("text", pattern=r"20\d{2}", repeat=True),
            "out": Opt("path_dir"),
        },
    ),
    "sleeper weekly": CommandSpec(
        argv=("sleeper", "weekly"),
        required=frozenset({"kind", "season", "week", "out"}),
        default_hours=0.5,
        max_hours=1,
        options={
            "kind": _choice("stats", "projections"),
            "season": Opt("text", pattern=r"20\d{2}", repeat=True),
            "week": Opt("int", 1, 18, repeat=True),
            "out": Opt("path_dir"),
            "again": FLAG,
        },
    ),
    "sleeper leak-check": CommandSpec(
        argv=("sleeper", "leak-check"),
        required=frozenset({"captures", "season", "week"}),
        default_hours=0.5,
        max_hours=1,
        options={
            "captures": PATH_IN,
            "season": SEASON,
            "week": Opt("int", 1, 18, repeat=True),
            "out": PATH_OUT,
        },
    ),
    "sleeper crawl": CommandSpec(
        argv=("sleeper", "crawl"),
        required=frozenset({"seed", "season", "out", "max-hours"}),
        hours_from="max-hours",
        max_hours=14.5,
        fixed=("-v",),
        options={
            "seed": _text(r"[A-Za-z0-9_]{1,40}", repeat=True),
            "season": Opt("text", pattern=r"20\d{2}", repeat=True),
            "out": Opt("path_dir"),
            "max-drafts": _int(1, 1_000_000),
            "max-requests": _int(1, 2_000_000),
            "max-hours": _float(0.01, 14),
            "per-minute": _float(1, 600),
            "min-teams": _int(2, 32),
            "max-teams": _int(2, 32),
            "max-rounds": _int(0, 60),
            "from-day": Opt("text", pattern=r"[01]\d-[0-3]\d"),
            "to-day": Opt("text", pattern=r"[01]\d-[0-3]\d"),
            "include-mocks": FLAG,
            "include-dynasty": FLAG,
            "only-dynasty": FLAG,
            "no-league": FLAG,
        },
    ),
    "sleeper seasons": CommandSpec(
        argv=("sleeper", "seasons"),
        required=frozenset({"seed", "season", "out", "max-hours"}),
        hours_from="max-hours",
        max_hours=14.5,
        fixed=("-v",),
        options={
            "seed": _text(r"[A-Za-z0-9_]{1,40}", repeat=True),
            "season": Opt("text", pattern=r"20\d{2}", repeat=True),
            "out": Opt("path_dir"),
            "seed-draft-season": Opt("text", pattern=r"20\d{2}", repeat=True),
            "max-seasons": _int(1, 1_000_000),
            "max-requests": _int(1, 2_000_000),
            "max-hours": _float(0.01, 14),
            "per-minute": _float(1, 600),
            "min-teams": _int(2, 32),
            "max-teams": _int(2, 32),
            "max-week": _int(1, 18),
            "kinds": _text(r"redraft|keeper|dynasty|guillotine", repeat=True),
            "include-dynasty": FLAG,
            "include-best-ball": FLAG,
        },
    ),
}
"""Everything the queue runs. ``fixed`` arguments go before the command words."""


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    command: str
    args: Mapping[str, bool | int | float | str | list[str] | list[StrictInt]] = Field(
        default_factory=dict
    )
    timeout_hours: float | None = None
    note: str | None = Field(default=None, max_length=500)


@dataclass(frozen=True, slots=True)
class PlannedJob:
    job: Job
    argv: tuple[str, ...]
    """What follows the program (``python -m ontheclock.cli``)."""
    timeout_s: float
    outputs: tuple[Path, ...]


def parse_job(text: str) -> Job:
    if len(text.encode("utf-8")) > MAX_JOB_BYTES:
        raise JobRejectedError(f"job file is over {MAX_JOB_BYTES} bytes")
    try:
        job = Job.model_validate_json(text)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "job"
        raise JobRejectedError(f"not a job file: {where}: {first['msg']}") from None
    # The id names files on the PC (running/<id>.json, results/<id>/), so it must also
    # be a name Windows keeps: not a device such as NUL or COM1, no trailing dot.
    if not JOB_ID.match(job.id) or ntpath.isreserved(job.id):
        raise JobRejectedError(
            "id must be 1-64 letters, digits, '.', '_' or '-', not end in '.', and not be"
            " a Windows device name (CON, NUL, COM1...)"
        )
    return job


def plan(job: Job, root: Path) -> PlannedJob:
    """The arguments to run ``job`` with, or :class:`JobRejectedError` saying why not.
    ``root`` is the data folder every path is relative to."""
    spec = COMMANDS.get(job.command)
    if spec is None:
        raise JobRejectedError(f"command {job.command!r} is not one the queue runs")
    missing = sorted(spec.required - job.args.keys())
    if missing:
        raise JobRejectedError(f"missing {', '.join(missing)}")
    root = root.resolve()
    argv: list[str] = [*spec.fixed, *spec.argv]
    outputs: list[Path] = []
    for name in sorted(job.args):
        opt = spec.options.get(name)
        if opt is None:
            raise JobRejectedError(f"{job.command} has no option {name!r} the queue allows")
        value = job.args[name]
        if opt.kind == "flag":
            if value is not True:
                raise JobRejectedError(f"{name} is a flag: give true or leave it out")
            argv.append(f"--{name}")
            continue
        values = value if isinstance(value, list) else [value]
        if isinstance(value, list) and not opt.repeat:
            raise JobRejectedError(f"{name} takes one value")
        if not values or len(values) > 20:
            raise JobRejectedError(f"{name} needs 1 to 20 values")
        for one in values:
            text, path = _value(name, opt, one, root)
            if path is not None and opt.kind in ("path_out", "path_dir"):
                outputs.append(path)
            argv.append(f"--{name}={text}")
    if len(set(outputs)) != len(outputs):
        raise JobRejectedError("two outputs name the same path")
    return PlannedJob(job, tuple(argv), _timeout_s(job, spec), tuple(outputs))


def _timeout_s(job: Job, spec: CommandSpec) -> float:
    hours = spec.default_hours
    if spec.hours_from is not None:
        hours = float(job.args[spec.hours_from]) + 0.5  # type: ignore[arg-type]
    if job.timeout_hours is not None:
        if not 0 < job.timeout_hours <= spec.max_hours:
            raise JobRejectedError(
                f"timeout_hours must be above 0 and at most {spec.max_hours} for {job.command}"
            )
        hours = job.timeout_hours
    return min(hours, spec.max_hours) * 3600


def _value(name: str, opt: Opt, value: object, root: Path) -> tuple[str, Path | None]:
    if isinstance(value, bool):
        raise JobRejectedError(f"{name} takes a value, not true/false")
    if opt.kind == "int":
        if not isinstance(value, int) or not _within(value, opt):
            raise JobRejectedError(
                f"{name} must be a whole number from {opt.low:g} to {opt.high:g}"
            )
        return str(value), None
    if opt.kind == "float":
        if (
            not isinstance(value, int | float)
            or not math.isfinite(value)
            or not _within(value, opt)
        ):
            raise JobRejectedError(f"{name} must be a number from {opt.low:g} to {opt.high:g}")
        return repr(float(value)), None
    if not isinstance(value, str):
        raise JobRejectedError(f"{name} takes text")
    if opt.kind == "text":
        if not re.fullmatch(opt.pattern or "", value):
            raise JobRejectedError(f"{name} {value[:40]!r} is not in the allowed form")
        return value, None
    if opt.kind == "choice":
        if value not in opt.choices:
            raise JobRejectedError(f"{name} must be one of {', '.join(opt.choices)}")
        return value, None
    path = inside(root, value, name)
    if opt.kind == "path_in" and not path.exists():
        raise JobRejectedError(f"{name} {value!r} does not exist in the data folder")
    if opt.kind == "path_out" and path.exists():
        raise JobRejectedError(f"{name} {value!r} already exists; outputs must be new")
    if opt.kind == "path_dir" and path.exists() and not path.is_dir():
        raise JobRejectedError(f"{name} {value!r} is not a folder")
    return str(path), path


def _within(value: float, opt: Opt) -> bool:
    low = -math.inf if opt.low is None else opt.low
    high = math.inf if opt.high is None else opt.high
    return low <= value <= high


SAFE_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()-]{0,99}$")


def inside(root: Path, relative: str, name: str = "path") -> Path:
    """``relative`` under ``root``, refusing anything that could reach outside it:
    absolute paths, drive letters, ``..``, odd characters, or a link that leads out."""
    parts = _parts(relative)
    if not parts or not all(SAFE_PART.match(part) for part in parts):
        raise JobRejectedError(f"{name} must be a plain path inside the data folder")
    if any(ntpath.isreserved(part) for part in parts):
        # A trailing dot or space (Windows drops it), or a device name such as NUL.
        raise JobRejectedError(f"{name} has a part Windows can't use as a file name")
    path = root.joinpath(*parts)
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        raise JobRejectedError(f"{name} leads outside the data folder")
    jobs = root / JOBS_FOLDER
    if resolved == jobs or jobs in resolved.parents:
        # The queue's own folder: a job must not stop the runner, queue another job or
        # read a file someone planted next to the queue.
        raise JobRejectedError(f"{name} may not point into the {JOBS_FOLDER} folder")
    return resolved


def _parts(relative: str) -> Sequence[str]:
    if PureWindowsPath(relative).anchor or PurePosixPath(relative).anchor or ":" in relative:
        return []
    return [part for part in re.split(r"[\\/]", relative) if part]
