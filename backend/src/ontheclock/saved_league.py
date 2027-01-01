"""The league a person follows, kept with their account so a second device knows it
(issue #1319). One small row per account in the accounts file: the platform, the league's
number and, for Sleeper, the username. It is sealed with the data key when the server has
one, goes with the account, and only that account reads it.

One league is kept at a time, so a person with leagues on two sites would lose their Sleeper
name by picking the other one, and Your career reads it: the row keeps it beside an ESPN or
Yahoo league."""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import Field, model_validator

from ontheclock.accounts import AccountStore
from ontheclock.domain.models import DomainModel

SLEEPER_LEAGUE = r"^[0-9]{6,25}$"
ESPN_LEAGUE = r"^[0-9]{1,20}$"
YAHOO_LEAGUE = r"^[0-9]{10,13}$"
USERNAME = r"^[A-Za-z0-9_]{1,40}$"
"""The League page's own checks (``clients/src/league/load.ts``)."""
_NAME_KEPT = "sleeperName"


class LeagueChoice(DomainModel):
    platform: Literal["sleeper", "espn", "yahoo"]
    league_id: str = Field(max_length=25)
    username: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _as_the_page_checks_it(self) -> LeagueChoice:
        sleeper = self.platform == "sleeper"
        number = {"sleeper": SLEEPER_LEAGUE, "espn": ESPN_LEAGUE, "yahoo": YAHOO_LEAGUE}
        if not re.fullmatch(number[self.platform], self.league_id):
            raise ValueError("not a league number")
        if sleeper != (self.username is not None):
            raise ValueError("a Sleeper league has a username, the others none")
        if self.username is not None and not re.fullmatch(USERNAME, self.username):
            raise ValueError("not a Sleeper username")
        return self


class SavedLeagues:
    """The rows, as the routes and account deletion use them."""

    def __init__(self, accounts: AccountStore) -> None:
        self._accounts = accounts

    def _row(self, account_id: int) -> dict[str, object]:
        text = self._accounts.saved_league(account_id)
        if text is None:
            return {}
        try:
            row = json.loads(text)
        except ValueError:
            return {}
        return row if isinstance(row, dict) else {}

    def get(self, account_id: int) -> LeagueChoice | None:
        row = self._row(account_id)
        row.pop(_NAME_KEPT, None)
        try:
            return LeagueChoice.model_validate(row) if row else None
        except ValueError:
            return None  # not something this version wrote

    def sleeper_name(self, account_id: int) -> str | None:
        """The Sleeper username of the last Sleeper league kept, whichever league is now."""
        row = self._row(account_id)
        name = row.get("username") or row.get(_NAME_KEPT)
        return name if isinstance(name, str) and re.fullmatch(USERNAME, name) else None

    def save(self, account_id: int, choice: LeagueChoice) -> None:
        row = choice.model_dump(mode="json", by_alias=True)
        name = None if choice.username else self.sleeper_name(account_id)
        if name is not None:
            row[_NAME_KEPT] = name
        self._accounts.save_league(account_id, json.dumps(row, separators=(",", ":")))

    def forget_platform(self, account_id: int, platform: str) -> None:
        """Forget the kept league if it is one of ``platform``'s."""
        choice = self.get(account_id)
        if choice is not None and choice.platform == platform:
            self.forget(account_id)

    def count(self, account_id: int) -> int:
        return 0 if self._accounts.saved_league(account_id) is None else 1

    def forget(self, account_id: int) -> int:
        return self._accounts.forget_saved_league(account_id)
