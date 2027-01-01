"""``POST /api/v1/problems``: someone says "this is wrong" (issue #1162).

The page ``/app/problem/`` sends one report. The route is **open without a key** (the
person who can't sign in has the most to tell), so it is built tightly:

* Same origin only (:func:`~ontheclock.api.security.same_origin`, as the admin forms
  do): a request with another site's ``Origin``, or with none, is refused.
* The body is at most 12 kB (:data:`~ontheclock.api.body_limit.SMALLER`), every field is
  checked and an unknown field is refused. A refusal never repeats what was sent.
* The caller is found from the session cookie or the key when there is one (a wrong key
  just means "signed out" here, and is not counted as a wrong key). Limits are in
  :mod:`ontheclock.problems.store`; per address they live in memory only.
* Nothing is logged but the fact that a report came in: never the text.

``GET /api/v1/problems/mine`` lists a signed-in person's own reports (issue #1362).

``GET /api/v1/problems/about`` gives the page the server's version and whether reports
are switched on, nothing else (``/healthz`` keeps hiding the version).
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Coroutine
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import AfterValidator, Field, StrictBool, StrictInt, StringConstraints

from ontheclock import __version__
from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import Account, AccountStore
from ontheclock.api.security import (
    Caller,
    bearer,
    limit_client,
    request_address,
    require_token,
    same_origin,
)
from ontheclock.connector.oauth import address_block
from ontheclock.domain.models import DomainModel
from ontheclock.problems.names import BROWSERS, KINDS, PAGES, SYSTEMS
from ontheclock.problems.store import (
    MAX_TEXT,
    AddressLimit,
    LimitError,
    NewReport,
    ProblemsOffError,
    ProblemStore,
)
from ontheclock.signin import SESSION_COOKIE
from ontheclock.usage.features import ABOUT, not_counted

OFF_MESSAGE = "Reports are switched off on this server."
ADDRESS_MESSAGE = (
    "Too many reports have come from this address in the last hour. "
    "Please try again later, or sign in."
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def one_of(allowed: tuple[str, ...]) -> Callable[[str], str]:
    def check(value: str) -> str:
        if value not in allowed:
            raise ValueError("not a name this server knows")
        return value

    return check


def _text(value: str) -> str:
    """Line breaks as ``\\n``, other control characters dropped, ends trimmed."""
    return _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _fits(value: str) -> str:
    if not 1 <= len(value) <= MAX_TEXT:
        raise ValueError(f"write between 1 and {MAX_TEXT} characters")
    return value


Short = Annotated[str, StringConstraints(max_length=16, pattern=r"^[0-9A-Za-z.]*$")]


class ProblemIn(DomainModel):
    """What the report page sends: the same object its list "Sent with your report"
    is drawn from."""

    kind: Annotated[str, AfterValidator(one_of(KINDS))]
    text: Annotated[
        str,
        StringConstraints(max_length=MAX_TEXT * 2),
        AfterValidator(_text),
        AfterValidator(_fits),
    ]
    from_page: Annotated[str, AfterValidator(one_of(PAGES))] = Field(alias="from")
    may_email: StrictBool
    version: Annotated[
        str, StringConstraints(min_length=1, max_length=16, pattern=r"^[0-9A-Za-z.]+$")
    ]
    extension: Short = ""
    browser: Annotated[str, AfterValidator(one_of(BROWSERS))]
    browser_version: Annotated[StrictInt, Field(ge=0, le=9999)]
    system: Annotated[str, AfterValidator(one_of(SYSTEMS))]
    width: Annotated[StrictInt, Field(ge=0, le=20000)]
    height: Annotated[StrictInt, Field(ge=0, le=20000)]


class ProblemsAbout(DomainModel):
    version: str
    """The server's version: the first 7 characters of its commit, else its package version."""
    on: bool
    """Whether reports are switched on here."""


class ProblemSent(DomainModel):
    sent: bool


class MyReport(DomainModel):
    at: datetime
    kind: str
    text: str
    """The first 120 characters of what was written."""
    handled_at: datetime | None
    """When it was dealt with; null while it is open."""


class MyReports(DomainModel):
    reports: list[MyReport]


class QuietRoute(APIRoute):
    """A refused body is answered without the input FastAPI would echo back (the text of
    a report is never put in a message)."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError as exc:
                detail = [
                    {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]}
                    for e in exc.errors()
                ]
                return JSONResponse(status_code=422, content={"detail": detail})

        return handler


router = APIRouter(prefix="/api/v1/problems", tags=["problems"], route_class=QuietRoute)


def _store(request: Request) -> ProblemStore | None:
    store: ProblemStore | None = getattr(request.app.state, "problems", None)
    return store


def _version(request: Request) -> str:
    commit = request.app.state.settings.deployed_commit
    return commit[:7] if commit else __version__


@router.get("/about", response_model=ProblemsAbout)
@not_counted(ABOUT)
def about(request: Request) -> ProblemsAbout:
    store = _store(request)
    return ProblemsAbout(version=_version(request), on=store is not None and store.on)


@router.get(
    "/mine", response_model=MyReports, dependencies=[Depends(require_token), Depends(limit_client)]
)
@not_counted(ABOUT)
async def mine(request: Request, response: Response) -> MyReports:
    """The signed-in account's own reports. The account comes from the sign-in only,
    never from the request. The operator's shared token has none."""
    response.headers["Cache-Control"] = "no-store"
    caller: Caller = request.state.caller
    store = _store(request)
    if caller.account is None or store is None:
        return MyReports(reports=[])
    found = await asyncio.to_thread(store.mine, caller.account.id)
    return MyReports(
        reports=[
            MyReport(at=r.at, kind=r.kind, text=r.text, handled_at=r.handled_at) for r in found
        ]
    )


def _account_of(request: Request) -> Account | None:
    """Who is signed in (cookie or key), without counting a wrong key against anyone."""
    accounts: AccountStore | None = request.app.state.accounts
    if accounts is None:
        return None
    for sent in (bearer(request), request.cookies.get(SESSION_COOKIE)):
        if sent and len(sent) <= 512 and (found := accounts.authenticate(sent)) is not None:
            return found
    return None


@router.post("", response_model=ProblemSent, status_code=201)
@not_counted(ABOUT)
async def send(body: ProblemIn, request: Request) -> ProblemSent:
    if not same_origin(request):
        raise HTTPException(status_code=403, detail="Cross-site request refused.")
    store = _store(request)
    if store is None or not store.on:
        raise HTTPException(status_code=503, detail=OFF_MESSAGE)
    account = await asyncio.to_thread(_account_of, request)
    address = address_block(request_address(request))
    limit: AddressLimit = request.app.state.problem_address_limit
    if account is None and not limit.take(address):
        raise HTTPException(
            status_code=429, detail=ADDRESS_MESSAGE, headers={"Retry-After": "3600"}
        )
    report = NewReport(
        kind=body.kind,
        text=body.text,
        page=body.from_page,
        version=body.version,
        extension=body.extension,
        browser=body.browser,
        browser_version=body.browser_version,
        system=body.system,
        width=body.width,
        height=body.height,
        may_email=body.may_email,
    )
    kept = False
    try:
        await asyncio.to_thread(store.add, report, None if account is None else account.id)
        kept = True
    except LimitError as exc:
        status = 503 if exc.full else 429
        raise HTTPException(status_code=status, detail=str(exc)) from None
    except ProblemsOffError:
        raise HTTPException(status_code=503, detail=OFF_MESSAGE) from None
    finally:
        if account is None and not kept:
            limit.give_back(address)
    # An account deleted while this was being stored takes the report with it.
    await forget_if_deleted(request.app, account)
    return ProblemSent(sent=True)
