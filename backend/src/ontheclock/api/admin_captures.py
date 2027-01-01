"""Reading the server's in-season captures: ``/api/v1/admin/captures``.

For the operator (admin token) and the operator's PC (models token): the manifest, the
health, the last run, and each file for download, so captures can be copied off the
volume for a backtest. Read-only: nothing here changes or deletes a capture. The routes
exist only when captures are on and one of those tokens is set, and are left out of the
published schema.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ontheclock.api import placed_by_hand
from ontheclock.api.admin import require_token
from ontheclock.api.security import limit_client
from ontheclock.inseason.service import CaptureLoop
from ontheclock.inseason.store import CaptureError

MAX_LISTED = 2000


def require_captures_access(request: Request) -> None:
    settings = request.app.state.settings
    require_token(request, settings.admin_token, settings.models_token)


router = APIRouter(
    prefix="/api/v1/admin/captures",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_captures_access), Depends(limit_client)],
)


def _loop(request: Request) -> CaptureLoop:
    loop: CaptureLoop | None = getattr(request.app.state, "captures", None)
    if loop is None:
        raise HTTPException(status_code=503, detail="Captures are not running.")
    return loop


Loop = Annotated[CaptureLoop, Depends(_loop)]


@router.get("")
def captures(loop: Loop, since: Annotated[int, Query(ge=0, le=10_000_000)] = 0) -> dict[str, Any]:
    """The manifest from line ``since`` on (at most :data:`MAX_LISTED` lines), with the
    health, the last run, and whether the record's hash chain is whole."""
    try:
        lines = _manifest_lines(loop)
        problems = loop.store.verify()
        head = loop.store.head()
    except (CaptureError, OSError) as exc:
        raise HTTPException(status_code=500, detail=f"cannot read the captures: {exc}") from None
    found = loop.health()
    return {
        "health": {"status": found.status, "note": found.note},
        "lastRunAt": loop.last_run_at.isoformat() if loop.last_run_at else None,
        "lastRun": [outcome.line() for outcome in loop.last_outcomes],
        "chainProblems": problems,
        "head": head,
        "storedBytes": loop.store.stored_bytes(),
        "total": len(lines),
        "since": since,
        "entries": lines[since : since + MAX_LISTED],
    }


def _manifest_lines(loop: CaptureLoop) -> list[dict[str, Any]]:
    return [json.loads(capture.to_json()) for capture in loop.store.entries()]


@router.get("/file")
def capture_file(
    loop: Loop, path: Annotated[str, Query(min_length=1, max_length=200)]
) -> FileResponse:
    """One capture file, gzipped as stored. ``path`` is a manifest line's ``file``."""
    try:
        target = loop.store.path_of(path)
    except CaptureError:
        raise HTTPException(status_code=404, detail="No such capture file.") from None
    if not target.is_file():
        raise HTTPException(status_code=404, detail="No such capture file.")
    return FileResponse(target, media_type="application/gzip", filename=target.name)


INCLUDE = placed_by_hand
