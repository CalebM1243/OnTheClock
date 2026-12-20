"""``ontheclock admin models``: putting new models on the deployed server without a
deploy (docs/DEPLOY.md, "New models without a deploy").

    ontheclock admin models status                 what the server has (and whether a
                                                   folder to roll back to is kept)
    ontheclock admin models push FOLDER            check FOLDER here, then upload it
    ontheclock admin models rollback               back to the folder the last push replaced
    ontheclock admin models promote --data DIR     push what the requests in DIR\\promote ask
                                                   for (the PC's promote task runs this)
    ontheclock admin models rewind DIR --season S  upload a draft-rewind pack (docs/REWIND.md)

They talk to ``--server https://...`` (or ``ONTHECLOCK_SERVER``) with
``ONTHECLOCK_MODELS_TOKEN`` (or the admin token) from the environment, never from the
command line.

A promote request is a small JSON file a Claude session writes into
``<data>/promote/``, naming one folder ``ontheclock predict train --out`` wrote under
the data folder::

    {"id": "promote-big-2026", "models": "models-big-2026", "note": "who and why"}

Nothing in it is trusted: the folder must be a direct child of the data folder named
``models-...``, hold the model files and load here before anything is sent. Each
request ends up in ``promote/done/<id>.json`` with what happened; one the server could
not be reached for stays where it is and is tried again on the next run.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from ontheclock.model_upload import (
    MAX_UPLOAD_BYTES,
    REQUIRED,
    UploadRejectedError,
    check_loads,
    folder_digest,
    model_files,
)
from ontheclock.rewind.cli import push_pack

TIMEOUT_SECONDS = 180.0
ACTIONS = ("status", "push", "rollback", "promote", "rewind")
PROMOTE_FOLDER = "promote"
REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MODELS_NAME = re.compile(r"^models-[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")
MAX_REQUEST_BYTES = 4096
MAX_REQUESTS_PER_RUN = 5


class RequestRejectedError(ValueError):
    """A promote request this PC will not act on."""


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    models = commands.add_parser("models", help="put new models on the server, no deploy")
    models.add_argument("action", choices=ACTIONS)
    models.add_argument("folder", nargs="?", type=Path, help="the models folder (push)")
    models.add_argument("--server", help="the server's https address (or ONTHECLOCK_SERVER)")
    models.add_argument("--data", type=Path, help="the data folder (promote)")
    models.add_argument("--season", help="the season of a draft-rewind pack (rewind)")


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
        return push(server, args.folder)
    if args.data is None:
        raise SystemExit("`models promote` needs --data (the data folder)")
    return promote(server, args.data)


class Server:
    """The server's models routes."""

    def __init__(self, base: str, token: str) -> None:
        self.health_url = f"{base}/healthz"
        self.url = f"{base}/api/v1/admin/models"
        self.headers = {"Authorization": f"Bearer {token}"}

    def drafts_under_way(self) -> int | None:
        """How many drafts the server is following now (its /healthz ``liveDrafts``);
        ``None``: it could not be asked, or didn't say (a server that shows its details
        only with a token, and didn't take this one): the promote then waits (#225).
        The models token is sent; /healthz takes it as a status token."""
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = client.get(self.health_url, headers=self.headers)
            count = response.json().get("liveDrafts") if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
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


def push(server: Server, folder: Path) -> int:
    """Checks ``folder`` here, skips it if the server already has it, else uploads it."""
    try:
        outcome = push_folder(server, folder)
    except RequestRejectedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(outcome["message"])
    return 0 if outcome["status"] in ("pushed", "already-live") else 1


def push_folder(server: Server, folder: Path) -> dict[str, Any]:
    """What happened, as a promote result: status is ``pushed``, ``already-live``,
    ``rejected`` (the server said no) or ``unreachable``."""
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
    content = zip_folder(folder)
    if len(content) > MAX_UPLOAD_BYTES:
        raise RequestRejectedError(f"{folder.name} is larger than the server takes")
    status, answer = server.call("POST", "", content)
    if status == 0:
        return {"status": "unreachable", "message": str(answer)}
    if status != 200 or not isinstance(answer, dict):
        return {"status": "rejected", "message": f"server ({status}): {answer}"}
    if (answer.get("models") or {}).get("digest") != digest:
        return {"status": "rejected", "message": "the server holds different files than sent"}
    return {"status": "pushed", "message": f"{folder.name} is live on the server", "digest": digest}


# --------------------------------------------------------------------- promote


def read_request(path: Path, data: Path) -> tuple[str, Path]:
    """The request's id and the models folder it names, both checked."""
    if path.stat().st_size > MAX_REQUEST_BYTES:
        raise RequestRejectedError("the request file is too large")
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise RequestRejectedError("the request is not JSON") from exc
    if not isinstance(body, dict):
        raise RequestRejectedError("the request must be a JSON object")
    unknown = set(body) - {"id", "models", "note"}
    if unknown:
        raise RequestRejectedError(f"unknown fields: {', '.join(sorted(unknown))[:100]}")
    request_id, name = body.get("id"), body.get("models")
    if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
        raise RequestRejectedError("id must be letters, digits, '.', '_' or '-'")
    if request_id != path.stem:
        raise RequestRejectedError("the file must be named <id>.json")
    if not isinstance(name, str) or not MODELS_NAME.fullmatch(name):
        raise RequestRejectedError("models must name a folder models-... in the data folder")
    folder = data / name
    root = data.resolve()
    if folder.is_symlink() or folder.resolve().parent != root:
        raise RequestRejectedError(f"{name} must be a folder directly in the data folder")
    return request_id, folder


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
    for path in requests[:MAX_REQUESTS_PER_RUN]:
        outcome = _promote_one(server, path, data)
        print(f"{path.name}: {outcome['status']}: {outcome['message']}")
        if outcome["status"] == "unreachable":
            # Left in place: tried again on the next run.
            return 1
        failed += outcome["status"] not in ("pushed", "already-live")
        _file_away(path, inbox, outcome)
    return 1 if failed else 0


def _promote_one(server: Server, path: Path, data: Path) -> dict[str, Any]:
    try:
        request_id, folder = read_request(path, data)
        return {"id": request_id, "models": folder.name, **push_folder(server, folder)}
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
