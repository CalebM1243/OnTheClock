"""What a page tells the server by itself when it breaks, kept as totals only.

``POST /api/v1/page-errors`` (#1345): a page or the draft panel broke. It is **open
without a key** (a stranger's page breaks too), so it is built like the problem form:

* one of this server's own pages (same origin), or a right key (the extension, whose
  requests come from its own origin);
* every field is from a fixed list or has a fixed shape, anything else is a 422 that
  never repeats what was sent. No message, address, league, player or name has a field;
* at most :data:`PER_ADDRESS_HOUR` an hour from one address (in memory only), under the
  five that raise the ``pages`` alert, at most :data:`MOST_ADDRESSES` addresses
  remembered at once, and a ceiling on different rows a day.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import AfterValidator, Field, StringConstraints

from ontheclock import __version__
from ontheclock.api.problems import QuietRoute, one_of
from ontheclock.api.security import (
    Gate,
    bearer,
    request_address,
    same_origin,
)
from ontheclock.connector.oauth import address_block
from ontheclock.domain.models import DomainModel
from ontheclock.problems.names import PAGES
from ontheclock.problems.store import AddressLimit
from ontheclock.usage.store import BrokenPage, UsageStore

PER_ADDRESS_HOUR = 4
MOST_ADDRESSES = 1_000
TOO_MANY = "Too many reports have come from this address."

ERROR_TYPES = (
    "Error",
    "TypeError",
    "RangeError",
    "ReferenceError",
    "SyntaxError",
    "URIError",
    "EvalError",
    "AggregateError",
    "DOMException",
    "other",
)
Place = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,80}\.js:\d{1,7}:\d{1,7}$")]
Version = Annotated[str, StringConstraints(max_length=16, pattern=r"^[0-9.]*$")]


class PageErrorIn(DomainModel):
    page: Annotated[str, AfterValidator(one_of(PAGES))]
    type: Annotated[str, AfterValidator(one_of(ERROR_TYPES))]
    places: Annotated[list[Place], Field(max_length=2)]
    device: Literal["phone", "computer"]
    extension: Version = ""
    """The extension's version, when the panel broke; a page of the site sends none."""


router = APIRouter(prefix="/api/v1", tags=["counts"], route_class=QuietRoute)


def _store(request: Request) -> UsageStore | None:
    store: UsageStore | None = getattr(request.app.state, "usage", None)
    return store


def _build(request: Request, extension: str) -> str:
    if extension:
        return f"ext-{extension}"
    commit = request.app.state.settings.deployed_commit
    return commit[:7] if commit else __version__


@router.post("/page-errors", status_code=204)
async def page_error(body: PageErrorIn, request: Request) -> None:
    gate: Gate = request.app.state.gate
    if not (same_origin(request) or gate.knows(bearer(request))):
        raise HTTPException(status_code=403, detail="Cross-site request refused.")
    address = address_block(request_address(request))
    limit: AddressLimit = request.app.state.page_error_limit
    if not limit.take(address):
        raise HTTPException(status_code=429, detail=TOO_MANY, headers={"Retry-After": "3600"})
    request.app.state.monitor.page_broke()
    if (store := _store(request)) is not None:
        store.page_broke(
            BrokenPage(
                page=body.page,
                type=body.type,
                place=" ".join(body.places),
                build=_build(request, body.extension),
                device=body.device,
            )
        )
