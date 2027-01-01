"""Everything the server keeps for one account, outside the accounts file.

Deleting an account (the person themselves, ``DELETE /api/v1/account``, or the
operator) must remove what other parts of the server hold for it too. Each such part
registers here once, when the app is made, with a ``forget`` that drops the account's
data and says how much it dropped. A part added later (a new per-account store) only
has to register, and both kinds of deletion cover it; ``test_account_api.py`` lists the
holders a server is expected to have, so a new one is not forgotten silently.
The method name is the contract: a class that removes one account's data names the
method ``forget``, ``delete_account`` or ``end_client``, and
``test_account_data_registry.py`` fails on any such class that has no holder here.

The holders: ESPN waiver advice and live ESPN drafts (in memory), the saved ESPN reads
(:mod:`ontheclock.league_copies`), and imported
league drafts (``imports.sqlite3``, :mod:`ontheclock.imports`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ontheclock.accounts import Account

log = logging.getLogger(__name__)

Forget = Callable[[int], int]
"""Drop what is kept for the account with this id; how many items were dropped."""
Count = Callable[[int], int]
"""How many items are kept for the account with this id."""


@dataclass(frozen=True)
class Holder:
    label: str
    """What it keeps, in words a person reads on their account page."""
    count: Count
    forget: Forget


@dataclass(frozen=True)
class Forgotten:
    counts: dict[str, int]
    """Items dropped, per holder that holds anything for the account."""
    failed: tuple[str, ...]
    """Holders that raised: their data may still be there."""


class AccountDataHolders:
    def __init__(self) -> None:
        self._holders: dict[str, Holder] = {}

    def register(self, name: str, label: str, *, count: Count, forget: Forget) -> None:
        if name in self._holders:
            raise ValueError(f"{name!r} is already registered")
        self._holders[name] = Holder(label, count, forget)

    def label(self, name: str) -> str:
        return self._holders[name].label

    def count(self, name: str, account_id: int) -> int:
        """Items kept by one holder; raises if it can't be asked."""
        return self._holders[name].count(account_id)

    def counts(self, account_id: int) -> dict[str, int]:
        """Items kept per holder (every holder, zero included). A holder that can't
        count says -1 rather than hiding that it may hold something."""
        counts: dict[str, int] = {}
        for name in self.names:
            try:
                counts[name] = self._holders[name].count(account_id)
            except Exception:
                log.exception("could not count an account's data in %s", name)
                counts[name] = -1
        return counts

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._holders))

    def forget(self, account_id: int) -> Forgotten:
        """Ask every holder to drop the account's data. One that fails doesn't stop the
        others; the caller decides what a failure means (the account itself is kept,
        so the person can try again)."""
        counts: dict[str, int] = {}
        failed: list[str] = []
        for name in self.names:
            try:
                dropped = self._holders[name].forget(account_id)
            except Exception:
                # The account id is not personal; the holder's message might be.
                log.exception("could not delete an account's data from %s", name)
                failed.append(name)
                continue
            if dropped:
                counts[name] = dropped
        return Forgotten(counts=counts, failed=tuple(failed))


async def forget_if_deleted(app: Any, account: Account | None) -> bool:
    """After a write for ``account``: if the account was deleted meanwhile, forget what
    every holder keeps for it again, and say so (security review, issue #226).

    A request let in just before ``DELETE`` can write after the delete's last forget.
    Writers call this once their write is done: either the write finished before that
    last forget (which removed it) or the account was already gone before this check
    (which removes it here), so nothing stays behind. On the event loop, like the
    delete itself (a holder ends live ESPN feeds); the accounts file in a thread."""
    accounts = getattr(app.state, "accounts", None)
    holders: AccountDataHolders | None = getattr(app.state, "account_data", None)
    if account is None or accounts is None or holders is None:
        return False
    if await asyncio.to_thread(accounts.account_by_id, account.id) is not None:
        return False
    holders.forget(account.id)
    log.info("forgot data written for an account deleted meanwhile")
    return True


def caller_key(account_id: int) -> str:
    """The key per-account stores use for an account (``Caller.key``)."""
    return f"account:{account_id}"
