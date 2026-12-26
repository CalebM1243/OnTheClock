"""Whose turn it is in a check that goes through the accounts one at a time."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator


class Turns:
    """Goes on where the last check stopped. A check that runs out of time (reads that
    hang) would otherwise begin with the same accounts every time, and never reach the
    ones behind them. A restart only starts from the first again."""

    def __init__(self) -> None:
        self._last = -1

    def of(self, accounts: list[int]) -> Iterator[int]:
        """``accounts`` (in rising order), from the one after the last begun."""
        for account in self.order(accounts):
            self.begun(account)
            yield account

    def order(self, accounts: list[int]) -> list[int]:
        """The same for a caller that says itself which it has :meth:`begun`."""
        first = bisect_right(accounts, self._last)
        return [*accounts[first:], *accounts[:first]]

    def begun(self, account: int) -> None:
        self._last = account
