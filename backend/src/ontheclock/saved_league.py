"""The league a person follows, kept with their account so a second device knows it
(issue #1319). One small row per account in the accounts file: the platform, the league's
number and, for Sleeper, the username. It is sealed with the data key when the server has
one, goes with the account, and only that account reads it."""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import Field, model_validator

from ontheclock.accounts import AccountStore
from ontheclock.domain.models import DomainModel

SLEEPER_LEAGUE = r"^[0-9]{6,25}$"
ESPN_LEAGUE = r"^[0-9]{1,20}$"
USERNAME = r"^[A-Za-z0-9_]{1,40}$"
"""The League page's own checks (``clients/src/league/load.ts``)."""


class LeagueChoice(DomainModel):
    platform: Literal["sleeper", "espn"]
    league_id: str = Field(max_length=25)
    username: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _as_the_page_checks_it(self) -> LeagueChoice:
        sleeper = self.platform == "sleeper"
        number = SLEEPER_LEAGUE if sleeper else ESPN_LEAGUE
        if not re.fullmatch(number, self.league_id):
            raise ValueError("not a league number")
        if sleeper != (self.username is not None):
            raise ValueError("a Sleeper league has a username, an ESPN league none")
        if self.username is not None and not re.fullmatch(USERNAME, self.username):
            raise ValueError("not a Sleeper username")
        return self


class SavedLeagues:
    """The rows, as the routes and account deletion use them."""

    def __init__(self, accounts: AccountStore) -> None:
        self._accounts = accounts

    def get(self, account_id: int) -> LeagueChoice | None:
        text = self._accounts.saved_league(account_id)
        if text is None:
            return None
        try:
            return LeagueChoice.model_validate(json.loads(text))
        except ValueError:
            return None  # not something this version wrote

    def save(self, account_id: int, choice: LeagueChoice) -> None:
        self._accounts.save_league(account_id, choice.model_dump_json(by_alias=True))

    def count(self, account_id: int) -> int:
        return 0 if self._accounts.saved_league(account_id) is None else 1

    def forget(self, account_id: int) -> int:
        return self._accounts.forget_saved_league(account_id)
