"""What is still kept for accounts that no longer exist, removed when the server starts.

Deleting an account removes everything kept for it (:mod:`ontheclock.account_data`). Two
things can leave some behind: a version of the server without one of those files (a revert
on the same files), where the account is deleted and the file never hears of it, and a
deletion cut off by a restart. No new account gets an old number, so nothing would ever
read it, but it was said to be deleted.
"""

from __future__ import annotations

import logging
from pathlib import Path

from ontheclock.account_data import AccountDataHolders
from ontheclock.accounts import AccountStore
from ontheclock.damaged import account_numbers, damaged_files

log = logging.getLogger(__name__)

AT_ONCE = 20
"""More than this and more than a tenth of the accounts at once looks like an accounts
file that was lost or replaced, not like people who left: then nothing is removed."""


def forget_gone(accounts: AccountStore, holders: AccountDataHolders, path: Path) -> int:
    """``path``: the accounts file. How many gone accounts had something removed."""
    if damaged_files(path):
        return 0  # what an account had may be in the file moved aside
    gone = accounts.gone(account_numbers(path.parent))
    if len(gone) > max(AT_ONCE, len(accounts) // 10):
        log.warning("%d accounts with data are not in the accounts file: kept", len(gone))
        return 0
    for number in gone:
        holders.forget(number)
        accounts.drop_gone(number)
    if gone:
        log.info("removed what was still kept for %d deleted accounts", len(gone))
    return len(gone)
