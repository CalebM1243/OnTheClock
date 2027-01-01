"""Reading the weekly copies of ESPN's numbers: ``/api/v1/admin/espn-numbers``
(docs/CAPTURES.md). The operator (admin token) and the operator's PC (models token),
as for the in-season captures; read-only, and left out of the published schema."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ontheclock.api import placed_by_hand
from ontheclock.api.admin_captures import require_captures_access
from ontheclock.api.security import limit_client
from ontheclock.waivers.espn_numbers import EspnNumbers

router = APIRouter(
    prefix="/api/v1/admin/espn-numbers",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_captures_access), Depends(limit_client)],
)


def _store(request: Request) -> EspnNumbers:
    store: EspnNumbers | None = getattr(request.app.state, "espn_numbers", None)
    if store is None:
        raise HTTPException(status_code=503, detail="ESPN numbers are not being kept.")
    return store


Store = Annotated[EspnNumbers, Depends(_store)]


@router.get("")
def espn_numbers(request: Request, store: Store) -> dict[str, Any]:
    """Every kept copy, with its size and SHA-256, the numbers of the accounts that
    exist (so the PC drops the copies of an account that was deleted), and the accounts
    file's random id (another one means the numbers started again, #1296)."""
    try:
        files = store.files()
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=f"cannot read the copies ({type(exc).__name__})"
        ) from None
    accounts = getattr(request.app.state, "accounts", None)
    return {
        "total": len(files),
        "files": [asdict(kept) for kept in files],
        "accounts": None if accounts is None else sorted(a.id for a in accounts.accounts()),
        "accountsFile": None if accounts is None else accounts.file_id,
    }


@router.get("/file")
def espn_numbers_file(
    store: Store, path: Annotated[str, Query(min_length=1, max_length=60)]
) -> FileResponse:
    """One copy, gzipped as stored. ``path`` is a listed ``file``."""
    target = store.path_of(path)
    if target is None:
        raise HTTPException(status_code=404, detail="No such file.")
    return FileResponse(target, media_type="application/gzip", filename=target.name)


INCLUDE = placed_by_hand
