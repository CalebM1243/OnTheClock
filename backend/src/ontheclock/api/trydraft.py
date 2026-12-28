"""The try-draft: two read-only routes for people without an account (#1185).

They hand out bytes made ahead (:mod:`ontheclock.trydraft`): no calculation, no disk
read, no call to anyone, and nothing is written for the visitor. Behind the switch
``try_draft``. At level ``all`` no credential is looked at; below it, only a signed-in
person the feature is on for gets an answer. Off, no pack, an old pack and a wrong path
are all the same 404.

Three daily totals are counted from the answers sent (#1188): see
:func:`ontheclock.api.usage.note_try`.
"""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ontheclock.api import usage
from ontheclock.api.security import (
    Caller,
    Gate,
    bearer,
    limit_client,
    request_address,
)
from ontheclock.features import TRY_DRAFT, Features
from ontheclock.signin import SESSION_COOKIE
from ontheclock.trydraft.answers import Body
from ontheclock.trydraft.keeper import PackKeeper
from ontheclock.trydraft.pack import TURNS
from ontheclock.usage.features import TRY, not_counted

router = APIRouter(prefix="/api/v1/try", tags=["try"], dependencies=[Depends(limit_client)])

FIRST_CACHE: Final = "no-store"
ANSWER_CACHE: Final = "private, max-age=86400"
"""A pack never changes under its id."""


def _not_there() -> HTTPException:
    return HTTPException(status_code=404, detail="Not Found")


def _may_see(request: Request) -> bool:
    features: Features = request.app.state.features
    if features.on_for_stranger(TRY_DRAFT):
        return True
    if features.level(TRY_DRAFT) == "off":
        return False
    gate: Gate = request.app.state.gate
    sent = bearer(request) or request.cookies.get(SESSION_COOKIE)
    if not sent and not gate.is_open:
        return False
    caller = gate.check(sent, request_address(request))
    return isinstance(caller, Caller) and features.on_for(caller.account, TRY_DRAFT)


def _keeper(request: Request) -> PackKeeper:
    keeper: PackKeeper | None = getattr(request.app.state, "try_draft", None)
    if keeper is None or not _may_see(request):
        raise _not_there()
    return keeper


def _send(request: Request, body: Body, cache: str) -> Response:
    headers = {"Cache-Control": cache, "Vary": "Accept-Encoding"}
    accepted = request.headers.get("accept-encoding", "")
    if "gzip" in accepted:
        headers["Content-Encoding"] = "gzip"
        return Response(body.gzipped, media_type="application/json", headers=headers)
    return Response(body.plain, media_type="application/json", headers=headers)


def _count(request: Request, step: str) -> None:
    token = request.cookies.get(SESSION_COOKIE) or bearer(request)
    usage.note_try(request.app, token, step)


@router.get("", response_class=Response)
@not_counted(TRY)
def first(request: Request) -> Response:
    """The newest pack's id, how old its numbers are and its first board."""
    newest = _keeper(request).newest_answers
    if newest is None:
        raise _not_there()
    _count(request, "opened")
    return _send(request, newest.first, FIRST_CACHE)


@router.get("/{pack}/{path}", response_class=Response)
@not_counted(TRY)
def answer(pack: str, path: str, request: Request) -> Response:
    """The board or the ending at ``path`` (1 to 4 of the digits 0 to 3)."""
    answers = _keeper(request).answers.get(pack)
    body = None if answers is None else answers.by_path.get(path)
    if body is None:
        raise _not_there()
    # The page marks the endings it reads only to compare with (``?compare=1``).
    compared = request.query_params.get("compare") == "1"
    if len(path) in (1, TURNS) and not compared:  # after a first pick, or an ending
        _count(request, "started" if len(path) == 1 else "finished")
    return _send(request, body, ANSWER_CACHE)
