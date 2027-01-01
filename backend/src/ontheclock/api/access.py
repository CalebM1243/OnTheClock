"""``GET /api/v1/access``: whether the key a client sends works, before any draft.

The extension's settings page and its first-run check call it so a new person learns
that their key or sign-in is wrong on the settings page, not in a draft room on the
clock. It is closed like the rest of the API (:func:`require_token`), so a wrong key
gets the same 401 (and, past the wrong-key limit, the same 429) as anywhere else,
and it counts against the per-client request limit.

It says only what the caller already holds: the name of the account the key belongs
to (``None`` for the operator's shared token or a local server without keys) and
the server's version.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ontheclock import __version__
from ontheclock.api import placed_by_hand
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import ACCOUNT, not_counted

router = APIRouter(prefix="/api/v1", tags=["access"])


class Access(DomainModel):
    """The caller is let in."""

    account: str | None
    """The account's name, or ``None`` for the shared token or an open local server."""
    version: str
    """The server's version."""


@router.get(
    "/access",
    response_model=Access,
    dependencies=[Depends(require_token), Depends(limit_client)],
)
@not_counted(ACCOUNT)
def access(request: Request) -> Access:
    """Answer 200 when the key (or the signed-in browser's cookie) is let in."""
    caller: Caller = request.state.caller
    return Access(
        account=caller.account.name if caller.account is not None else None,
        version=__version__,
    )


INCLUDE = placed_by_hand
