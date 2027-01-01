"""``ontheclock admin models``: putting new models on the deployed server without a
deploy (docs/DEPLOY.md, "New models without a deploy").

    ontheclock admin models status                 what the server has (and whether a
                                                   folder to roll back to is kept)
    ontheclock admin models push FOLDER            check FOLDER here, then upload it
    ontheclock admin models rollback               back to the folder the last push replaced
    ontheclock admin models promote --data DIR     push what the requests in DIR\\promote ask
                                                   for (the PC's promote task runs this)
    ontheclock admin models resend --data DIR      send the last folder again if the server
                                                   lost its models (the PC's task, hourly)
    ontheclock admin models replay FOLDER          the same made-up drafts with FOLDER and with
                                                   the live folder; sends nothing
    ontheclock admin models replay FOLDER --proof  a large run (--drafts N) that writes the
                                                   results file a promote may ask for
    ontheclock admin models rewind DIR --season S  upload a draft-rewind pack (docs/REWIND.md)

They talk to ``--server https://...`` (or ``ONTHECLOCK_SERVER``) with
``ONTHECLOCK_MODELS_TOKEN`` (or the admin token) from the environment, never from the
command line.

A promote request is a small JSON file a Claude session writes into
``<data>/promote/``, naming one folder ``ontheclock predict train --out`` wrote under
the data folder::

    {"id": "promote-big-2026", "models": "models-big-2026", "note": "who and why"}

A folder whose newest average-pick tables are too short for a draft, or much shorter than
in the folder sent before it, is refused (:mod:`ontheclock.prediction.tablecheck`). To
send it all the same, add ``"short_tables": true`` to the request, or
``--allow-short-tables`` to a push.

A folder that is more than a retrain of the live one needs the results of a large run
beside it (:mod:`ontheclock.model_proof`): a repair of the average-pick tables, named in
the request's ``"repairs"`` (``--repairs``), or a new recipe.

Then the same made-up drafts are played with the folder and with the live one, a few
minutes' work here (:mod:`ontheclock.model_replay`). They only find a broken folder: one
whose advice is clearly worse, or puts kickers or defenses first early, is refused, and so
is one the drafts could not be played with. To send it all the same: ``"skip_replay": true``
with a ``"note"`` that says why, or ``--skip-replay --note WHY``.

Nothing in it is trusted: the folder must be a direct child of the data folder named
``models-...``, hold the model files and load here before anything is sent. Each
request ends up in ``promote/done/<id>.json`` with what happened; one the server could
not be reached for stays where it is and is tried again on the next run.

After each send that worked, ``promote/state/last-sent.json`` remembers the folder and its
hash. ``resend`` uses it when a server starts again on an empty disk (``/healthz`` says
``models: missing``): it sends that folder once more, if it is unchanged, no draft is
under way, and none was tried today (docs/DEPLOY.md, "A server that lost its models").
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from ontheclock.model_proof import ProofError, require_proof
from ontheclock.model_upload import (
    MAX_UPLOAD_BYTES,
    REQUIRED,
    UploadRejectedError,
    check_loads,
    folder_digest,
    model_files,
)
from ontheclock.prediction.live import PredictionUnavailableError, load_book
from ontheclock.prediction.tablecheck import short_tables
from ontheclock.rewind.cli import push_pack

if TYPE_CHECKING:
    from ontheclock.model_replay import Verdict

TIMEOUT_SECONDS = 180.0
ACTIONS = ("status", "push", "rollback", "promote", "resend", "replay", "rewind")
PROMOTE_FOLDER = "promote"
REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MODELS_NAME = re.compile(r"^models-[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")
MAX_REQUEST_BYTES = 4096
MAX_REQUESTS_PER_RUN = 5
MORE_REQUESTS_SECONDS = 60.0  # after a replay (minutes) no other request is started
STATE_FOLDER = "state"  # inside promote/, so the request glob never sees it
REMEMBER_HINT = (
    'To start remembering, once: Set-Content "{inbox}\\again.json" '
    '\'{{"id": "again", "models": "models-<name>"}}\' '
    "(the models folder the server uses now; the next task run sees it is already live "
    "and remembers it)"
)
LAST_SENT_FILE = "last-sent.json"
RESEND_FILE = "resend.json"
FILES_REFUSED = (400, 413, 415, 422)  # the server says the files are no good


class RequestRejectedError(ValueError):
    """A promote request this PC will not act on."""


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    models = commands.add_parser("models", help="put new models on the server, no deploy")
    models.add_argument("action", choices=ACTIONS)
    models.add_argument("folder", nargs="?", type=Path, help="the models folder (push, replay)")
    models.add_argument("--server", help="the server's https address (or ONTHECLOCK_SERVER)")
    models.add_argument("--data", type=Path, help="the data folder (promote)")
    models.add_argument("--season", help="the season of a draft-rewind pack (rewind)")
    models.add_argument(
        "--allow-short-tables",
        action="store_true",
        help="send a folder whose average-pick tables are too short for a draft (push)",
    )
    models.add_argument(
        "--skip-replay",
        action="store_true",
        help="send a folder without replaying drafts with it first (push)",
    )
    models.add_argument("--note", help="why --skip-replay is used (push)")
    models.add_argument(
        "--repairs", help="the fault in the average-pick tables that the folder repairs (push)"
    )
    models.add_argument(
        "--proof",
        action="store_true",
        help="play a large run and write its results file into FOLDER (replay)",
    )
    models.add_argument(
        "--drafts", type=int, help="how many drafts the large run plays (replay --proof)"
    )
    models.add_argument(
        "--against",
        type=Path,
        help="the folder to compare with (replay; default: the live one, looked for next "
        "to FOLDER)",
    )


def run(args: argparse.Namespace, base: str) -> int:
    token = (
        os.environ.get("ONTHECLOCK_MODELS_TOKEN", "").strip()
        or os.environ.get("ONTHECLOCK_ADMIN_TOKEN", "").strip()
    )
    if not token:
        raise SystemExit(
            "set ONTHECLOCK_MODELS_TOKEN (or ONTHECLOCK_ADMIN_TOKEN) first (PowerShell: "
            "$env:ONTHECLOCK_MODELS_TOKEN = Read-Host 'models token')"
        )
    server = Server(base, token)
    if args.action == "status":
        return _print_answer(server.call("GET", ""))
    if args.action == "rollback":
        return _print_answer(server.call("POST", "/rollback"))
    if args.action == "rewind":
        if args.folder is None or args.season is None:
            raise SystemExit("`models rewind` needs the pack FOLDER and --season")
        return push_pack(base, token, args.folder, args.season)
    if args.action == "push":
        if args.folder is None:
            raise SystemExit("`models push` needs the models FOLDER")
        if args.skip_replay and not (args.note or "").strip():
            raise SystemExit("--skip-replay needs --note with the reason")
        return push(
            server,
            args.folder,
            allow_short=args.allow_short_tables,
            skip_replay=args.skip_replay,
            repairs=args.repairs or "",
        )
    if args.action == "replay":
        if args.folder is None:
            raise SystemExit("`models replay` needs the models FOLDER")
        if args.drafts is not None and not args.proof:
            raise SystemExit("--drafts goes with --proof")
        return replay(server, args.folder, args.against, proof=args.proof, drafts=args.drafts)
    if args.data is None:
        raise SystemExit(f"`models {args.action}` needs --data (the data folder)")
    if args.action == "resend":
        return resend(server, args.data)
    return promote(server, args.data)


class Server:
    """The server's models routes."""

    def __init__(self, base: str, token: str) -> None:
        self.health_url = f"{base}/healthz"
        self.url = f"{base}/api/v1/admin/models"
        self.headers = {"Authorization": f"Bearer {token}"}

    def health(self) -> dict[str, Any] | None:
        """The server's /healthz details, read with the models token (it takes it as a
        status token); ``None``: it could not be asked or gave no JSON object."""
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = client.get(self.health_url, headers=self.headers)
            body = response.json() if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None
        return body if isinstance(body, dict) else None

    def drafts_under_way(self) -> int | None:
        """How many drafts the server is following now (its /healthz ``liveDrafts``);
        ``None``: it could not be asked, or didn't say (a server that shows its details
        only with a token, and didn't take this one): the promote then waits (#225)."""
        health = self.health()
        count = health.get("liveDrafts") if health else None
        ok = isinstance(count, int) and not isinstance(count, bool) and count >= 0
        return count if ok else None

    def call(
        self, method: str, path: str, content: bytes | None = None
    ) -> tuple[int, dict[str, Any] | str]:
        """The status and the answer (its JSON, or the reason it could not be read).
        Status 0: the server could not be reached."""
        headers = dict(self.headers)
        if content is not None:
            headers["Content-Type"] = "application/zip"
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = client.request(method, self.url + path, headers=headers, content=content)
        except httpx.HTTPError as exc:
            return 0, f"could not reach the server ({type(exc).__name__})"
        if response.status_code == 404:
            return 404, (
                "the server has no models routes: it needs ONTHECLOCK_MODELS_TOKEN set and "
                "its models on the volume (docs/DEPLOY.md, 'New models without a deploy')"
            )
        try:
            data = response.json()
        except ValueError:
            return response.status_code, response.text[:200]
        if response.status_code >= 400:
            detail = data.get("detail", data) if isinstance(data, dict) else data
            return response.status_code, str(detail)
        return response.status_code, data if isinstance(data, dict) else str(data)


def _print_answer(answer: tuple[int, dict[str, Any] | str]) -> int:
    status, data = answer
    if status != 200 or not isinstance(data, dict):
        print(f"error ({status}): {data}", file=sys.stderr)
        return 1
    print(json.dumps(data, indent=1))
    return 0


def zip_folder(folder: Path) -> bytes:
    """The folder's model files as a zip."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in model_files(folder):
            bundle.write(path, arcname=path.name)
    return buffer.getvalue()


def check_folder(folder: Path) -> str:
    """Checks a models folder here before anything is sent; returns its digest (the one
    the server reports for the same files)."""
    if not folder.is_dir():
        raise RequestRejectedError(f"{folder.name} is not a folder")
    missing = [name for name in REQUIRED if not (folder / name).is_file()]
    if missing:
        raise RequestRejectedError(f"{folder.name} has no {', '.join(missing)}")
    try:
        check_loads(folder)
    except UploadRejectedError as exc:
        raise RequestRejectedError(f"{folder.name}: {exc}") from exc
    return folder_digest(folder)[1]


def refuse_short_tables(folder: Path) -> None:
    """Raises :class:`RequestRejectedError` when ``folder``'s newest average-pick tables
    are too short for a draft, or much shorter than in the folder sent last (when that
    one is still next to it)."""
    data = folder.resolve().parent
    sent = remembered_send(data)
    before = None
    if sent is not None and sent[0] != folder.name:
        try:
            before = load_book(data / sent[0])
        except (
            OSError,
            ValueError,
            PredictionUnavailableError,
        ):  # gone or damaged: judged on its own
            before = None
    said = short_tables(load_book(folder), before)
    if said:
        raise RequestRejectedError(
            f"{folder.name}: average-pick tables too short ({'; '.join(said)}). See "
            "docs/DEPLOY.md, 'New models without a deploy'"
        )


def folder_with(data: Path, digest: object) -> Path | None:
    """The models-* folder in ``data`` that holds exactly the files with this digest."""
    if not isinstance(digest, str) or not digest:
        return None
    for folder in sorted(data.glob("models-*")):
        if folder.is_symlink() or not folder.is_dir() or not MODELS_NAME.fullmatch(folder.name):
            continue
        try:
            if folder_digest(folder)[1] == digest:
                return folder
        except (OSError, UploadRejectedError):
            continue
    return None


def replayed(folder: Path, live: Path | None) -> Verdict:
    """The made-up drafts with ``folder`` and with ``live``, printed as they go."""
    from ontheclock.model_replay import ReplayError, compare  # the whole draft engine

    against = "no live folder here" if live is None else f"against {live.name}"
    print(f"replaying drafts with {folder.name}, {against}: takes a few minutes", flush=True)
    try:
        return compare(folder, live, progress=lambda text: print(text, flush=True))
    except ReplayError as exc:
        raise RequestRejectedError(
            f"{folder.name}: no drafts could be replayed with it ({exc}). See "
            "docs/DEPLOY.md, 'New models without a deploy'"
        ) from exc


def refuse_worse_drafts(folder: Path, live: Path | None) -> str:
    """Raises :class:`RequestRejectedError` when the replayed drafts speak against
    ``folder``; else what they came to."""
    verdict = replayed(folder, live)
    if verdict.stop:
        raise RequestRejectedError(
            f"{folder.name}: {'; '.join(verdict.stop)}. See docs/DEPLOY.md, "
            "'New models without a deploy'"
        )
    return verdict.summary


def large_run(folder: Path, against: Path, drafts: int | None) -> int:
    """The results file of a large run (:func:`ontheclock.model_replay.prove`)."""
    from ontheclock.model_replay import PROOF_DRAFTS, ReplayError, prove

    drafts = PROOF_DRAFTS if drafts is None else drafts
    print(
        f"playing {drafts} drafts with {folder.name} and {against.name}: takes hours; "
        "run it again to go on after a stop",
        flush=True,
    )
    try:
        proof = prove(folder, against, drafts=drafts, progress=lambda text: print(text, flush=True))
    except ReplayError as exc:
        print(f"error: no results file written ({exc})", file=sys.stderr)
        return 1
    print(
        f"{proof.drafts} drafts: {proof.mean:+.1f} season points a draft, range "
        f"{proof.low:+.1f} to {proof.high:+.1f}; early kickers or defenses in "
        f"{proof.early_new}, {proof.early_against} with {against.name}. Written into "
        f"{folder.name}"
    )
    return 0


def replay(
    server: Server,
    folder: Path,
    against: Path | None,
    *,
    proof: bool = False,
    drafts: int | None = None,
) -> int:
    """Only the drafts: sends nothing. Exit 1 when they speak against ``folder``, or,
    for a large run, when no results file could be written."""
    try:
        check_folder(folder)
        if against is not None:
            check_folder(against)
        else:
            status, current = server.call("GET", "")
            if status != 200 or not isinstance(current, dict):
                print(f"error: server ({status}): {current}", file=sys.stderr)
                return 1
            live = (current.get("models") or {}).get("digest")
            against = folder_with(folder.resolve().parent, live)
        if proof:
            if against is None:
                raise RequestRejectedError(
                    "the live models are in no models-* folder here: name one with --against"
                )
            return large_run(folder, against, drafts)
        verdict = replayed(folder, against)
    except RequestRejectedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(verdict.summary)
    for why in verdict.stop:
        print(f"should not go live: {why}")
    return 1 if verdict.stop else 0


def push(
    server: Server,
    folder: Path,
    *,
    allow_short: bool = False,
    skip_replay: bool = False,
    repairs: str = "",
) -> int:
    """Checks ``folder`` here, skips it if the server already has it, else uploads it."""
    try:
        outcome = push_folder(
            server, folder, allow_short=allow_short, skip_replay=skip_replay, repairs=repairs
        )
    except RequestRejectedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(outcome["message"])
    if outcome["status"] in ("pushed", "already-live"):
        # Remembered for `resend` when the folder sits in a data folder of its own.
        if MODELS_NAME.fullmatch(folder.resolve().name):
            _remember_sent(folder.resolve().parent, folder.resolve().name, outcome["digest"])
        return 0
    return 1


def push_folder(
    server: Server,
    folder: Path,
    *,
    allow_short: bool = False,
    skip_replay: bool = False,
    repairs: str = "",
    wait_for_drafts: bool = False,
) -> dict[str, Any]:
    """What happened, as a promote result: status is ``pushed``, ``already-live``,
    ``rejected`` (the server said no), ``unreachable`` or, with ``wait_for_drafts``,
    ``waiting`` (a draft began during the replay). A folder the server doesn't have is
    refused for short tables unless ``allow_short``; and, unless ``skip_replay``, for a
    results file it lacks (:func:`~ontheclock.model_proof.require_proof`, asked only when
    the server has other models) and for what the replayed drafts show. A rollback does
    not come here, and a resend skips the replay."""
    digest = check_folder(folder)
    status, current = server.call("GET", "")
    if status == 0:
        return {"status": "unreachable", "message": str(current)}
    if status != 200 or not isinstance(current, dict):
        return {"status": "rejected", "message": f"server ({status}): {current}"}
    live = (current.get("models") or {}).get("digest")
    if live == digest and current.get("status") == "present":
        return {
            "status": "already-live",
            "message": f"the server already has {folder.name}",
            "digest": digest,
        }
    if not allow_short:
        refuse_short_tables(folder)
    said = ""
    if not skip_replay:
        live_folder = folder_with(folder.resolve().parent, live)
        proven = ""
        if isinstance(live, str) and live and live != digest:
            try:
                proven = "; " + require_proof(folder, live_folder, digest, live, repairs)
            except ProofError as exc:
                raise RequestRejectedError(
                    f"{folder.name}: {exc}. See docs/DEPLOY.md, 'New models without a deploy'"
                ) from exc
        said = f" ({refuse_worse_drafts(folder, live_folder)}{proven})"
        # Minutes have passed: neither the folder nor the server may have moved on.
        if folder_digest(folder)[1] != digest:
            raise RequestRejectedError(f"{folder.name} changed while it was being checked")
        if wait_for_drafts and server.drafts_under_way() != 0:
            return {
                "status": "waiting",
                "message": "a draft began, or the server could not be asked, during the replay",
            }
    content = zip_folder(folder)
    if len(content) > MAX_UPLOAD_BYTES:
        raise RequestRejectedError(f"{folder.name} is larger than the server takes")
    status, answer = server.call("POST", "", content)
    if status == 0:
        return {"status": "unreachable", "message": str(answer)}
    if status != 200 or not isinstance(answer, dict):
        return {"status": "rejected", "message": f"server ({status}): {answer}", "http": status}
    if (answer.get("models") or {}).get("digest") != digest:
        return {"status": "rejected", "message": "the server holds different files than sent"}
    return {
        "status": "pushed",
        "message": f"{folder.name} is live on the server{said}",
        "digest": digest,
    }


# --------------------------------------------------------------------- promote


@dataclass(frozen=True)
class PromoteRequest:
    id: str
    folder: Path
    short_tables: bool
    """Send short average-pick tables all the same."""
    skip_replay: bool
    """Send the folder without replaying drafts with it, or asking for a results file."""
    repairs: str = ""
    """The fault in the average-pick tables that the folder repairs."""


def read_request(path: Path, data: Path) -> PromoteRequest:
    """The request, with its id and the models folder it names checked."""
    if path.stat().st_size > MAX_REQUEST_BYTES:
        raise RequestRejectedError("the request file is too large")
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise RequestRejectedError("the request is not JSON") from exc
    if not isinstance(body, dict):
        raise RequestRejectedError("the request must be a JSON object")
    unknown = set(body) - {"id", "models", "note", "short_tables", "skip_replay", "repairs"}
    if unknown:
        raise RequestRejectedError(f"unknown fields: {', '.join(sorted(unknown))[:100]}")
    request_id, name = body.get("id"), body.get("models")
    if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
        raise RequestRejectedError("id must be letters, digits, '.', '_' or '-'")
    if request_id != path.stem:
        raise RequestRejectedError("the file must be named <id>.json")
    if not isinstance(name, str) or not MODELS_NAME.fullmatch(name):
        raise RequestRejectedError("models must name a folder models-... in the data folder")
    allow_short, skip_replay = body.get("short_tables", False), body.get("skip_replay", False)
    if not isinstance(allow_short, bool) or not isinstance(skip_replay, bool):
        raise RequestRejectedError("short_tables and skip_replay must be true or false")
    note, repairs = body.get("note", ""), body.get("repairs", "")
    if not isinstance(repairs, str):
        raise RequestRejectedError("repairs must say which fault is repaired, in words")
    if skip_replay and not (isinstance(note, str) and note.strip()):
        raise RequestRejectedError('skip_replay needs a "note" that says why')
    folder = data / name
    root = data.resolve()
    if folder.is_symlink() or folder.resolve().parent != root:
        raise RequestRejectedError(f"{name} must be a folder directly in the data folder")
    return PromoteRequest(request_id, folder, allow_short, skip_replay, repairs)


def promote(server: Server, data: Path) -> int:
    """Acts on up to :data:`MAX_REQUESTS_PER_RUN` requests in ``<data>/promote``,
    oldest first. Exit 0 unless a request failed."""
    inbox = data / PROMOTE_FOLDER
    if not inbox.is_dir():
        print(f"no promote requests ({inbox} does not exist)")
        return 0
    requests = sorted(
        (path for path in inbox.glob("*.json") if path.is_file() and not path.is_symlink()),
        key=lambda path: path.stat().st_mtime,
    )
    if not requests:
        print("no promote requests")
        return 0
    # Like an automatic deploy (deploy/ci-deploy.sh), new models wait until no draft is
    # under way: predictions must not change in the middle of someone's draft.
    drafts = server.drafts_under_way()
    if drafts is None:
        print("waiting: could not ask the server how many drafts are under way")
        return 1
    if drafts:
        print(f"waiting: {drafts} draft(s) under way; the requests stay for the next run")
        return 0
    failed = 0
    started = time.monotonic()
    for path in requests[:MAX_REQUESTS_PER_RUN]:
        if time.monotonic() - started > MORE_REQUESTS_SECONDS:
            print("the other requests wait for the next run")  # it is ended after 20 minutes
            break
        outcome = _promote_one(server, path, data)
        print(f"{path.name}: {outcome['status']}: {outcome['message']}")
        if outcome["status"] == "unreachable":
            # Left in place: tried again on the next run.
            return 1
        if outcome["status"] == "waiting":
            return 0
        failed += outcome["status"] not in ("pushed", "already-live")
        if outcome["status"] in ("pushed", "already-live"):
            _remember_sent(data, outcome["models"], outcome["digest"])
        _file_away(path, inbox, outcome)
    return 1 if failed else 0


def _promote_one(server: Server, path: Path, data: Path) -> dict[str, Any]:
    try:
        asked = read_request(path, data)
        outcome = push_folder(
            server,
            asked.folder,
            allow_short=asked.short_tables,
            skip_replay=asked.skip_replay,
            repairs=asked.repairs,
            wait_for_drafts=True,
        )
        return {"id": asked.id, "models": asked.folder.name, **outcome}
    except RequestRejectedError as exc:
        return {"status": "refused", "message": str(exc)}
    except OSError as exc:
        return {"status": "refused", "message": f"could not read it ({type(exc).__name__})"}


def _file_away(path: Path, inbox: Path, outcome: dict[str, Any]) -> None:
    """Moves the request to ``done/`` with what happened, so it is not acted on twice."""
    done = inbox / "done"
    done.mkdir(exist_ok=True)
    try:
        request = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        request = None
    record = {
        "request": request if isinstance(request, dict) else None,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **outcome,
    }
    target = done / path.name
    if target.exists():
        target = done / f"{path.stem}-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    target.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    path.unlink()


# ---------------------------------------------------------------------- resend


def _write_json(path: Path, body: dict[str, Any]) -> None:
    """Written whole or not at all: a stop halfway leaves the old file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    temporary.replace(path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None


def _remember_sent(data: Path, name: str, digest: str, now: datetime | None = None) -> None:
    """Remembers the folder (by name) and hash the server now has, for :func:`resend`.
    A failure to write it never fails the send."""
    when = now or datetime.now(UTC)
    try:
        # A send that went through is proof the server takes these files: a "turned down"
        # note from an earlier try no longer holds.
        resend_file = data / PROMOTE_FOLDER / STATE_FOLDER / RESEND_FILE
        earlier = _read_json(resend_file)
        if earlier is not None and "rejected" in earlier:
            _write_json(resend_file, {k: v for k, v in earlier.items() if k != "rejected"})
        _write_json(
            data / PROMOTE_FOLDER / STATE_FOLDER / LAST_SENT_FILE,
            {"models": name, "digest": digest, "sent_at": when.isoformat(timespec="seconds")},
        )
    except OSError as exc:
        print(f"could not remember what was sent ({type(exc).__name__})", file=sys.stderr)


def remembered_send(data: Path) -> tuple[str, str] | None:
    """The (folder name, hash) of the last send that worked, or ``None``."""
    body = _read_json(data / PROMOTE_FOLDER / STATE_FOLDER / LAST_SENT_FILE)
    if body is None:
        return None
    name, digest = body.get("models"), body.get("digest")
    if not (isinstance(name, str) and MODELS_NAME.fullmatch(name)):
        return None
    if not (isinstance(digest, str) and digest):
        return None
    return name, digest


def _follow_server(server: Server, data: Path, name: str, digest: str) -> None:
    """The server has models: if they are not the remembered ones (a rollback, or a send
    from another folder or computer), remember the folder here that holds them, or forget
    the memory when there is none, so that a lost disk never brings back a model the owner
    took off."""
    status, answer = server.call("GET", "")
    if status != 200 or not isinstance(answer, dict):
        return
    live = (answer.get("models") or {}).get("digest")
    if not isinstance(live, str) or not live or live == digest:
        return
    folder = folder_with(data, live)
    if folder is not None:
        _remember_sent(data, folder.name, live)
        print(f"the server now has {folder.name} (not {name}): remembered that one")
        return
    try:
        (data / PROMOTE_FOLDER / STATE_FOLDER / LAST_SENT_FILE).unlink()
    except OSError:
        return
    print(
        f"the server has models that are in no models-* folder here (not {name}): forgot "
        "what was remembered, so nothing is sent until the next send"
    )


def resend(server: Server, data: Path, now: datetime | None = None) -> int:
    """Sends the remembered folder again when the server has lost its models. Exit 0
    when nothing was needed or allowed, 1 when a send was tried and did not work.

    Only when ``/healthz`` says exactly ``models: missing`` (no answer, "unknown" or an
    older server that says nothing: nothing is sent), no draft is under way, the folder
    is still the one that was sent, nothing was tried today, and the server has not
    already turned this folder down."""
    now = now or datetime.now(UTC)
    remembered = remembered_send(data)
    if remembered is None:
        print(
            "nothing remembered: no models folder was sent from here since this was added, "
            "so a server that lost its models can't be refilled. "
            + REMEMBER_HINT.format(inbox=data / PROMOTE_FOLDER)
        )
        return 0
    name, digest = remembered
    health = server.health()
    if health is None:
        print("not sent: the server did not answer /healthz")
        return 0
    if health.get("models") == "present":
        _follow_server(server, data, name, digest)
        print("nothing to send: the server's models are 'present'")
        return 0
    if health.get("models") != "missing":
        print(f"nothing to send: the server's models are {health.get('models')!r}")
        return 0
    drafts = health.get("liveDrafts")
    if not isinstance(drafts, int) or isinstance(drafts, bool) or drafts != 0:
        print("not sent: a draft is under way, or the server did not say how many")
        return 0
    folder = data / name
    if folder.is_symlink() or not folder.is_dir():
        print(f"not sent: {name} is gone; it was the last folder sent, so nothing is sent")
        return 0
    try:
        current = check_folder(folder)
    except RequestRejectedError as exc:
        print(f"not sent: {exc}")
        return 0
    if current != digest:
        print(f"not sent: {name} has changed since it was sent; nothing is sent")
        return 0
    state = _read_json(data / PROMOTE_FOLDER / STATE_FOLDER / RESEND_FILE) or {}
    if state.get("rejected") == digest:
        print(f"not sent: the server turned {name} down; it is not sent again")
        return 0
    today = now.date().isoformat()
    if state.get("tried_on") == today:
        print("not sent: one try a day, and one was made today")
        return 0
    # Written before the send: a run killed halfway still counts as today's try.
    state = {"tried_on": today, "digest": digest}
    try:
        _write_json(data / PROMOTE_FOLDER / STATE_FOLDER / RESEND_FILE, state)
    except OSError as exc:
        print(f"not sent: could not write the day's note ({type(exc).__name__})")
        return 1
    try:
        # It was live before: having it back beats having no models at all.
        outcome = push_folder(server, folder, allow_short=True, skip_replay=True)
    except RequestRejectedError as exc:
        print(f"not sent: {exc}")
        return 1
    # Turned down for good only by an answer that is about these files; a wrong token,
    # a busy or a starting server is tried again tomorrow.
    if outcome.get("http") in FILES_REFUSED:
        _write_json(
            data / PROMOTE_FOLDER / STATE_FOLDER / RESEND_FILE, {**state, "rejected": digest}
        )
    print(f"resend {name}: {outcome['status']}: {outcome['message']}")
    return 0 if outcome["status"] in ("pushed", "already-live") else 1
