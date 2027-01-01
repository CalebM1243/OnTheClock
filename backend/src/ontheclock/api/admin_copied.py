"""``POST /api/v1/admin/captures/copied``: the PC says a complete copy has finished
(:mod:`ontheclock.inseason.copied`). The models token may call it: it sets one time and
nothing else, takes no body and changes no data."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.api import placed_by_hand
from ontheclock.api.admin_captures import require_captures_access
from ontheclock.api.security import limit_client
from ontheclock.inseason.copied import CopyMarker

router = APIRouter(
    prefix="/api/v1/admin/captures",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_captures_access), Depends(limit_client)],
)


@router.post("/copied")
def copied(request: Request) -> dict[str, str]:
    marker: CopyMarker | None = getattr(request.app.state, "copy_marker", None)
    if marker is None:
        raise HTTPException(status_code=503, detail="Captures are not running.")
    try:
        return {"copiedAt": marker.mark()}
    except OSError:
        raise HTTPException(status_code=500, detail="The time could not be kept.") from None


INCLUDE = placed_by_hand
