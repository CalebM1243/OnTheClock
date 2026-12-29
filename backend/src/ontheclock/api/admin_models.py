"""Replacing a running server's models: ``/api/v1/admin/models``.

Only the operator's PC uses these (``ontheclock admin models ...``, and the promote task
``deploy/model-promote-task.ps1`` runs), with ``ONTHECLOCK_MODELS_TOKEN`` or the admin
token. The routes exist only when the models folder is the one kept on the volume
(``ONTHECLOCK_MODEL_UPLOADS``, set by the image's entrypoint) and one of those tokens is
set, and are left out of the published schema. The work is in
:mod:`ontheclock.model_upload`.
"""

from __future__ import annotations

import asyncio
import tempfile
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.api import placed_by_hand
from ontheclock.api.admin import require_token
from ontheclock.api.security import limit_client
from ontheclock.model_upload import MAX_UPLOAD_BYTES, ModelSwapper, UploadRejectedError

READ_SECONDS = 120.0
"""For receiving the body (a real models zip is about 1 MB)."""
_SPOOL_BYTES = 8 * 1024 * 1024


def require_models_access(request: Request) -> None:
    settings = request.app.state.settings
    require_token(request, settings.models_token, settings.admin_token)


router = APIRouter(
    prefix="/api/v1/admin/models",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_models_access), Depends(limit_client)],
)


def _swapper(request: Request) -> ModelSwapper:
    swapper: ModelSwapper | None = getattr(request.app.state, "model_swapper", None)
    if swapper is None:
        raise HTTPException(status_code=503, detail="The server is starting; try again.")
    return swapper


Swapper = Annotated[ModelSwapper, Depends(_swapper)]


def _models_answer(request: Request, info: dict[str, object] | None) -> dict[str, object]:
    return {"status": request.app.state.models_status or "unknown", "models": info}


@router.get("")
def models_info(request: Request, swapper: Swapper) -> dict[str, object]:
    info = swapper.info()
    return _models_answer(request, info.as_dict() if info else None)


@router.post("")
async def upload_models(request: Request, swapper: Swapper) -> dict[str, object]:
    """The body is the zip (``Content-Type: application/zip``)."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/zip":
        raise HTTPException(status_code=415, detail="Send the models folder as application/zip.")
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdecimal() or int(declared) > MAX_UPLOAD_BYTES):
        raise HTTPException(status_code=413, detail="The upload is too large.")
    with tempfile.SpooledTemporaryFile(max_size=_SPOOL_BYTES) as body:
        try:
            async with asyncio.timeout(READ_SECONDS):
                size = 0
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="The upload is too large.")
                    body.write(chunk)
        except TimeoutError as exc:
            raise HTTPException(status_code=408, detail="The upload took too long.") from exc
        body.seek(0)
        # Not timed out: unpacking and the load check are bounded by the size limits,
        # and a swap must never go on after the caller was told it failed.
        try:
            info = await asyncio.to_thread(swapper.upload, body)
        except UploadRejectedError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    request.app.state.models_status = "present"
    return _models_answer(request, info.as_dict())


@router.post("/rollback")
async def rollback_models(request: Request, swapper: Swapper) -> dict[str, object]:
    try:
        info = await asyncio.to_thread(swapper.rollback)
    except UploadRejectedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    request.app.state.models_status = "present"
    return _models_answer(request, info.as_dict())


INCLUDE = placed_by_hand
