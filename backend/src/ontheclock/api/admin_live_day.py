"""Reading the kept Sundays of live scores: ``/api/v1/admin/live-day``
(docs/CAPTURES.md). Sleeper's data, so only behind the admin or models token, as the
captures. Read-only, and left out of the published schema."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ontheclock.api import placed_by_hand
from ontheclock.api.admin_captures import require_captures_access
from ontheclock.api.security import limit_client
from ontheclock.inseason.live_day import FOLDER, SUFFIX
from ontheclock.inseason.live_day import MAX_DAY_BYTES as LARGEST_FILE

NAME = re.compile(r"\d{4}-\d{2}-\d{2}" + re.escape(SUFFIX))
"""The only names listed or sent."""

router = APIRouter(
    prefix="/api/v1/admin/live-day",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_captures_access), Depends(limit_client)],
)


def _root(request: Request) -> Path:
    root: Path | None = request.app.state.settings.captures_dir
    if root is None:
        raise HTTPException(status_code=503, detail="Captures are not running.")
    return root / FOLDER


Root = Annotated[Path, Depends(_root)]


@router.get("")
def live_days(root: Root) -> dict[str, Any]:
    """Every kept day, with its size and SHA-256."""
    found = []
    try:
        for path in sorted(root.iterdir()) if root.is_dir() else []:
            if NAME.fullmatch(path.name) and path.stat().st_size <= LARGEST_FILE:
                data = path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                found.append({"file": path.name, "size": len(data), "sha256": digest})
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=f"cannot read the files ({type(exc).__name__})"
        ) from None
    return {"total": len(found), "files": found}


@router.get("/file")
def live_day_file(
    root: Root, path: Annotated[str, Query(min_length=1, max_length=60)]
) -> FileResponse:
    """One day as stored. ``path`` is a listed ``file``; nothing else matches."""
    if not NAME.fullmatch(path) or not (root / path).is_file():
        raise HTTPException(status_code=404, detail="No such file.")
    return FileResponse(root / path, media_type="application/gzip", filename=path)


INCLUDE = placed_by_hand
