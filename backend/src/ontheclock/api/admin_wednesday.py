"""Reading the Wednesday forecast's dated files: ``/api/v1/admin/wednesday``
(docs/CAPTURES.md). Their sources overwrite them each week, so the copies on the volume
are the only record. Only the three kinds the forecast saves are listed or sent; the
expert ranks are for the owner's personal use, so only behind the admin or models token,
as for the captures. Read-only, and left out of the published schema."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ontheclock.api import placed_by_hand
from ontheclock.api.admin_captures import require_captures_access
from ontheclock.api.security import limit_client
from ontheclock.waivers.wednesday.files import FILE_NAME

NAME = FILE_NAME
"""The only names listed or sent."""
LARGEST_FILE = 20_000_000

router = APIRouter(
    prefix="/api/v1/admin/wednesday",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_captures_access), Depends(limit_client)],
)


@dataclass(frozen=True)
class Kept:
    file: str
    size: int
    sha256: str


def _root(request: Request) -> Path:
    root: Path | None = request.app.state.settings.own_week_dir
    if root is None:
        raise HTTPException(status_code=503, detail="The Wednesday files are not being kept.")
    return root


Root = Annotated[Path, Depends(_root)]


def files(root: Path) -> list[Kept]:
    found = []
    if root.is_dir():
        for path in sorted(root.iterdir()):
            if NAME.fullmatch(path.name) and path.is_file() and path.stat().st_size <= LARGEST_FILE:
                found.append(
                    Kept(
                        path.name,
                        path.stat().st_size,
                        hashlib.sha256(path.read_bytes()).hexdigest(),
                    )
                )
    return found


@router.get("")
def wednesday_files(root: Root) -> dict[str, Any]:
    """Every kept file, with its size and SHA-256."""
    try:
        found = files(root)
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=f"cannot read the files ({type(exc).__name__})"
        ) from None
    return {"total": len(found), "files": [asdict(kept) for kept in found]}


@router.get("/file")
def wednesday_file(
    root: Root, path: Annotated[str, Query(min_length=1, max_length=60)]
) -> FileResponse:
    """One file as stored. ``path`` is a listed ``file``; nothing else matches."""
    if not NAME.fullmatch(path) or not (root / path).is_file():
        raise HTTPException(status_code=404, detail="No such file.")
    return FileResponse(root / path, media_type="application/json", filename=path)


INCLUDE = placed_by_hand
