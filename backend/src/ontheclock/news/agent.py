"""One ``claude -p`` call on the owner's subscription, and the guards around it.

The project pays for no model use, so a call must never be billed to an API key or a
cloud account. Three things hold that: the child's environment has every ``ANTHROPIC_*``,
``CLAUDE*`` and ``AWS_*`` variable removed except the few that only locate the
subscription sign-in (:data:`KEEP`); :func:`check_sign_in` refuses to start unless the
CLI says it is signed in with the plan; and every answer is checked again (the key source,
the tools, and whether the plan's paid extra usage was being drawn).

The news text is untrusted, so the agent gets no tools, no MCP servers, no settings files,
no ``CLAUDE.md`` and no saved session, and runs in an empty folder.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

KEEP = frozenset({"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH"})
_DROP = ("ANTHROPIC_", "CLAUDE", "AWS_")
SUBSCRIPTION_AUTH = frozenset({"claude.ai", "oauth_token"})
AUTH_TIMEOUT = 60.0
KILL_WAIT = 30.0
MAX_OUTPUT = 5_000_000
_LIMIT_TEXT = re.compile(r"(usage|session|weekly|5-hour) limit|hit your[\w\s-]*limit", re.I)


class AgentError(Exception):
    """The run must not start, or must stop (the text says why)."""


class Status(StrEnum):
    OK = "ok"
    TIMEOUT = "timeout"
    ERROR = "error"  # this call failed; another may work
    USAGE_LIMIT = "usage_limit"  # stop the run
    REFUSED = "refused"  # stop the run: sign-in, billing or tools are not as required


@dataclass(frozen=True)
class Reply:
    status: Status
    text: str = ""
    detail: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    limit: dict[str, Any] = field(default_factory=dict)
    """The CLI's last report of the plan's limits, as it came."""


_LIVE: set[subprocess.Popen[str]] = set()
_LIVE_LOCK = threading.Lock()


def stop_all() -> None:
    """Kill every call under way (the run was interrupted)."""
    with _LIVE_LOCK:
        for process in list(_LIVE):
            _stop_tree(process)


def _let_go(process: subprocess.Popen[str]) -> None:
    """Reap the killed child and close its pipes."""
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=KILL_WAIT)
    for pipe in (process.stdin, process.stdout, process.stderr):
        if pipe is not None:
            with contextlib.suppress(OSError):
                pipe.close()


def child_env(environ: Mapping[str, str]) -> dict[str, str]:
    """``environ`` without anything that could select a key, a provider or another
    account (names compared without case, as Windows does)."""
    env = {
        name: value
        for name, value in environ.items()
        if name.upper() in KEEP or not name.upper().startswith(_DROP)
    }
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


def find_program(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise AgentError(f"{name!r} was not found: install Claude Code or give --claude PATH")
    return str(Path(found).resolve())


def _stop_tree(process: subprocess.Popen[str]) -> None:
    """Kill the child and everything it started."""
    if sys.platform == "win32":  # pragma: no cover - the CI runner is Linux
        subprocess.run(  # noqa: S603 - fixed system tool
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],  # noqa: S607
            capture_output=True,
            check=False,
            timeout=30,
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()


def _run(argv: list[str], stdin: str, cwd: str, timeout: float) -> tuple[int, str, str] | None:
    """(exit code, stdout, stderr), or None when the time ran out."""
    process = subprocess.Popen(  # noqa: S603 - the claude program, arguments built here
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=child_env(os.environ),
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=sys.platform != "win32",
    )
    with _LIVE_LOCK:
        _LIVE.add(process)
    try:
        out, err = process.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_tree(process)
        # something outside the tree may still hold the pipes: do not wait on it for ever
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.communicate(timeout=KILL_WAIT)
        _let_go(process)
        return None
    except BaseException:
        _stop_tree(process)
        raise
    finally:
        with _LIVE_LOCK:
            _LIVE.discard(process)
    return process.returncode, out[:MAX_OUTPUT], err[:MAX_OUTPUT]


def check_sign_in(program: str) -> str:
    """The sign-in method, when it is the subscription's; :class:`AgentError` otherwise."""
    with tempfile.TemporaryDirectory() as empty:
        done = _run(
            [program, "--setting-sources", "", "auth", "status", "--json"], "", empty, AUTH_TIMEOUT
        )
    if done is None:
        raise AgentError("`claude auth status` did not answer")
    try:
        status = json.loads(done[1])
        signed_in = status["loggedIn"] is True
        method, provider = str(status["authMethod"]), str(status["apiProvider"])
    except (ValueError, KeyError, TypeError):
        raise AgentError("`claude auth status` gave no readable answer") from None
    if not signed_in:
        raise AgentError("Claude Code is not signed in: run `claude auth login` with the plan")
    if method not in SUBSCRIPTION_AUTH or provider != "firstParty":
        raise AgentError(
            f"refusing to run: signed in by {method!r} ({provider}), not the subscription"
        )
    return method


def _events_of(out: str) -> list[dict[str, Any]]:
    events = []
    for line in out.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def _count(usage: object, *names: str) -> int:
    if not isinstance(usage, dict):
        return 0
    return sum(v for name in names if isinstance(v := usage.get(name), int))


def _unsafe(init: dict[str, Any] | None, limits: list[dict[str, Any]], answered: bool) -> str:
    """Why the whole run must stop, judged on what the CLI said about itself. What it does
    not say counts against it: a renamed field must not switch a guard off."""
    if init is None:
        return "the CLI did not say how it was set up" if answered else ""
    if init.get("apiKeySource") != "none":
        return f"the CLI used or did not rule out an API key ({init.get('apiKeySource')})"
    if init.get("tools") != [] or init.get("mcp_servers") != []:
        return "the agent was given tools, or the CLI did not say it had none"
    if any(i.get("isUsingOverage") for i in limits):
        return "the plan's paid extra usage is being drawn"
    if any(i.get("overageStatus") in ("allowed", "allowed_warning") for i in limits):
        return "paid extra usage is available on the account: turn it off first"
    return ""


def read_reply(code: int, out: str, err: str) -> Reply:
    """What a ``--output-format stream-json`` run said."""
    events = _events_of(out)
    init = next((e for e in events if e.get("subtype") == "init"), None)
    limits = [
        info
        for e in events
        if e.get("type") == "rate_limit_event"
        and isinstance(info := e.get("rate_limit_info"), dict)
    ]
    limit = limits[-1] if limits else {}
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    unsafe = _unsafe(init, limits, result is not None)
    if unsafe:
        return Reply(Status.REFUSED, detail=unsafe, limit=limit)
    if result is None:
        return Reply(Status.ERROR, detail=f"no result (exit {code}): {err.strip()[-300:]}")
    usage = result.get("usage")
    text = result.get("result")
    reply = Reply(
        Status.OK,
        text=text if isinstance(text, str) else "",
        model=str((init or {}).get("model", "")),
        input_tokens=_count(
            usage, "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"
        ),
        output_tokens=_count(usage, "output_tokens"),
        limit=limit,
    )
    if not result.get("is_error") and code == 0:
        return reply
    return _failure(reply, result, events, code)


def _failure(
    reply: Reply, result: dict[str, Any], events: list[dict[str, Any]], code: int
) -> Reply:
    errors = {str(e.get("error")) for e in events if e.get("error")}
    http = result.get("api_error_status")
    detail = f"{reply.text[:300] or result.get('subtype')} (exit {code})"
    status = Status.ERROR
    if (
        result.get("api_error") == "usage_limit_reached"
        or reply.limit.get("status") == "rejected"
        or http == 429
        or "rate_limit" in errors
        or _LIMIT_TEXT.search(reply.text)
    ):
        status = Status.USAGE_LIMIT
    elif http in (401, 403) or errors & {"authentication_failed", "billing_error"}:
        status = Status.REFUSED
    return Reply(
        status,
        detail=detail,
        model=reply.model,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        limit=reply.limit,
    )


def call(program: str, model: str, system_file: Path, prompt: str, timeout: float) -> Reply:
    """One turn: ``prompt`` on standard input, the answer back. Never raises for a failed
    call; see :class:`Status`."""
    argv = [
        program,
        "--print",
        "--model",
        model,
        "--tools",
        "",
        "--strict-mcp-config",
        "--setting-sources",
        "",
        "--safe-mode",
        "--permission-mode",
        "dontAsk",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--system-prompt-file",
        str(system_file.resolve()),
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    began = time.monotonic()
    with tempfile.TemporaryDirectory() as empty:
        done = _run(argv, prompt, empty, timeout)
    seconds = round(time.monotonic() - began, 1)
    if done is None:
        return Reply(Status.TIMEOUT, detail=f"no answer in {timeout:.0f} s", seconds=seconds)
    reply = read_reply(*done)
    return Reply(**{**reply.__dict__, "seconds": seconds})
