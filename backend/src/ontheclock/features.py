"""Feature switches: a finished feature that is not public yet can be on for the
operator, for accounts the operator picks, or for everyone, without a deploy.

The list of features is in code (:data:`FEATURES`); each one says the most it may ever be
opened to (``widest``). The level of each is set by ``ONTHECLOCK_FEATURES`` (for example
``stand_in=off``) and, for ``chosen``, by a tick per account on the admin
page (table ``account_features``). One rule answers every question
(:meth:`Features.on_for`); routes ask through :func:`feature_on` and background work
through :func:`feature_on_for`. ``off`` always wins: it is the kill switch.

The server's check is what protects a feature. What ``/auth/me`` tells the page
(:meth:`Features.names_on`) only decides what to show.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal, get_args

if TYPE_CHECKING:
    from fastapi import Request

    from ontheclock.accounts import Account, AccountStore

Level = Literal["off", "owner", "chosen", "all"]
LEVELS: Final = get_args(Level)
_WIDTH: Final[dict[str, int]] = {"off": 0, "owner": 1, "chosen": 2, "all": 3}
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_SETTING_LENGTH = 2000
"""The most characters ``ONTHECLOCK_FEATURES`` may have."""


class FeatureSettingError(ValueError):
    """``ONTHECLOCK_FEATURES`` (or a request) names something that is not allowed."""


@dataclass(frozen=True)
class Feature:
    name: str
    description: str
    widest: Level
    """The most this feature may ever be opened to: ``owner``, ``chosen`` or ``all``."""
    default: Level = "off"
    """The level when ``ONTHECLOCK_FEATURES`` does not name it."""
    strangers: bool = False
    """Meant for people with no account: at ``all`` it is on for someone signed out too
    (:meth:`Features.on_for_stranger`). Every other feature is for accounts only."""

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError(f"bad feature name {self.name!r}")
        if self.widest == "off" or _WIDTH[self.default] > _WIDTH[self.widest]:
            raise ValueError(f"{self.name}: default is wider than the widest")


STAND_IN: Final = "stand_in"
EXPERT_MIX: Final = "expert_mix"
GAME_CLOCK: Final = "game_clock"
STAT_LINES: Final = "stat_lines"
ESPN_COUNT: Final = "espn_count"
TRY_DRAFT: Final = "try_draft"
RECAP_AI: Final = "recap_ai"
YAHOO_LEAGUES: Final = "yahoo_leagues"
RECAP_LINK: Final = "recap_link"
GRADE_DRAFT: Final = "grade_draft"
SITE_AVERAGE_PICKS: Final = "site_average_picks"
HEADLINES: Final = "headlines"
ESPN_LINEUP_WRITE: Final = "espn_lineup_write"
ESPN_LINEUP_PHONE: Final = "espn_lineup_phone"

FEATURES: Final[dict[str, Feature]] = {
    feature.name: feature
    for feature in (
        Feature(
            STAND_IN,
            "Stand-in weekly numbers and the Wednesday forecast, which use preseason ranks "
            "meant for the owner's personal use.",
            widest="owner",
            default="owner",
        ),
        Feature(
            EXPERT_MIX,
            "FantasyPros' expert ranks mixed into draft advice (#1111). They are for personal "
            "use only: never past the owner (the server never mixes them in for another "
            "account). ONTHECLOCK_ADVICE_CONSENSUS must also let it "
            "through; ``off`` here stops the mix for everyone, whatever that says.",
            widest="owner",
            default="owner",
        ),
        Feature(
            GAME_CLOCK,
            "The real score and game clock beside players whose game is on (#1501).",
            widest="all",
            default="all",
        ),
        Feature(
            STAT_LINES,
            "What each player has done in his game so far, in words, on his row of a Sleeper "
            "league's lineups.",
            widest="all",
            default="all",
        ),
        Feature(
            ESPN_COUNT,
            "An ESPN league's scores between two reads of ESPN, counted from the week's live "
            "stats in the league's own scoring, and said to be our count.",
            widest="all",
            default="all",
        ),
        Feature(
            TRY_DRAFT,
            "A four-pick practice draft anyone can try without an account (saved "
            "answers, made ahead).",
            widest="all",
            default="off",
            strangers=True,
        ),
        Feature(
            RECAP_AI,
            "Week recaps written by a model, in two voices (costs money; also needs "
            "ONTHECLOCK_STORY_AI).",
            widest="all",
            default="owner",
        ),
        Feature(
            YAHOO_LEAGUES,
            "League pages for a Yahoo league, read through Yahoo's API with the person's own "
            "Yahoo sign-in. Off until Yahoo has approved the app (#1139).",
            widest="all",
            default="off",
        ),
        Feature(
            RECAP_LINK,
            "Send a week recap as a link anyone can read without an account (#2151). It puts "
            "a league's team names on the open web, so only the owner switches it on.",
            widest="all",
            default="off",
            strangers=True,
        ),
        Feature(
            SITE_AVERAGE_PICKS,
            "Sleeper's average picks, shown on the Board, cheat sheet, Rookies and the other "
            "lists (#2918). Everyone this is off for is shown Fantasy Football Calculator's, "
            "which may be shown to anyone.",
            widest="all",
            default="owner",
        ),
        Feature(
            HEADLINES,
            "News headlines about players, each opening the story on its own site, found in "
            "the GDELT Article List (#3107). Off: the list isn't read either.",
            widest="all",
            default="all",
        ),
        Feature(
            ESPN_LINEUP_WRITE,
            "Set an ESPN lineup from the Lineup page, through the person's own browser, each "
            "change tapped and confirmed (#2010). ``off`` stops it at once: the extension asks "
            "for leave right before each change. Opens to the owner first; docs/LINEUP.md lists "
            "what must be done before anyone else.",
            widest="all",
            default="off",
        ),
        Feature(
            ESPN_LINEUP_PHONE,
            "Order an ESPN lineup change from a phone, for one league or several; the person's "
            "computer comes for it and makes it (#2011). Needs ``espn_lineup_write`` too, and "
            "never opens wider than it. ``off`` also stops an order a computer hasn't started.",
            widest="all",
            default="off",
        ),
        Feature(
            GRADE_DRAFT,
            "Grade any finished Sleeper draft from its link, without an account (#2108).",
            widest="all",
            default="off",
            strangers=True,
        ),
    )
}
"""Every feature that can be switched. Delete an entry, and the code that asks for it,
once the feature is public for good (or gone): an unlisted name in the setting then stops
the server from starting, so a stale setting is noticed."""


def parse_levels(text: str, catalog: Mapping[str, Feature] | None = None) -> dict[str, Level]:
    """The level of every feature in ``catalog`` from a setting such as
    ``stand_in=off``. Raises :class:`FeatureSettingError` for an unknown
    name or level, a name given twice, or a level wider than the feature's ``widest``."""
    known = FEATURES if catalog is None else catalog
    if len(text) > MAX_SETTING_LENGTH:
        raise FeatureSettingError("ONTHECLOCK_FEATURES is too long")
    levels: dict[str, Level] = {name: feature.default for name, feature in known.items()}
    seen: set[str] = set()
    for part in text.split(","):
        if not part.strip():
            continue
        name, equals, level = (piece.strip().lower() for piece in part.partition("="))
        if not equals:
            raise FeatureSettingError(f"ONTHECLOCK_FEATURES: {part.strip()!r} needs name=level")
        if name not in known:
            raise FeatureSettingError(
                f"ONTHECLOCK_FEATURES: no feature called {name[:40]!r} "
                f"(known: {', '.join(sorted(known)) or 'none'})"
            )
        if name in seen:
            raise FeatureSettingError(f"ONTHECLOCK_FEATURES: {name} is named twice")
        seen.add(name)
        if level not in LEVELS:
            raise FeatureSettingError(
                f"ONTHECLOCK_FEATURES: {name} level {level[:20]!r} is not one of "
                f"{', '.join(LEVELS)}"
            )
        if _WIDTH[level] > _WIDTH[known[name].widest]:
            raise FeatureSettingError(
                f"ONTHECLOCK_FEATURES: {name} may be opened to {known[name].widest} at most, "
                f"not {level}"
            )
        levels[name] = level  # type: ignore[assignment]  # checked against LEVELS above
    return levels


class Features:
    """The levels, and the one rule that says whether a feature is on for someone."""

    def __init__(
        self,
        levels: Mapping[str, Level],
        admin_emails: frozenset[str],
        accounts: Callable[[], AccountStore | None],
        catalog: Mapping[str, Feature] | None = None,
    ) -> None:
        self.catalog = FEATURES if catalog is None else catalog
        missing = set(self.catalog) - set(levels)
        if missing:
            raise ValueError(f"no level for {sorted(missing)}")
        for name, level in levels.items():
            feature = self.catalog.get(name)
            if feature is None or level not in LEVELS:
                raise ValueError(f"bad feature level {name}={level}")
            if _WIDTH[level] > _WIDTH[feature.widest]:
                raise ValueError(f"{name} may be opened to {feature.widest} at most, not {level}")
        self._levels = dict(levels)
        self._admins = admin_emails
        self._accounts = accounts

    def level(self, name: str) -> Level:
        """A feature's level. A name not on the list is a mistake in the code."""
        try:
            return self._levels[name]
        except KeyError:
            raise KeyError(f"{name!r} is not a listed feature") from None

    def is_owner(self, account: Account | None) -> bool:
        """The operator: no account (the shared token, a local server), or an account
        signed in with an admin email."""
        return account is None or (account.email is not None and account.email in self._admins)

    def on_for(self, account: Account | None, name: str) -> bool:
        """Whether ``name`` is on for this account (``None``: the operator)."""
        level = self.level(name)
        if level == "off":
            return False
        if account is None:
            return True
        if account.disabled:
            return False
        if self.is_owner(account):
            return True
        if level == "all":
            return True
        if level == "chosen":
            store = self._accounts()
            return store is not None and store.has_feature(account.id, name)
        return False

    def on_for_stranger(self, name: str) -> bool:
        """Whether ``name`` is on for someone who is not signed in: only for a feature
        marked as meant for strangers, at level ``all``. (``on_for(None, ...)`` means
        the operator, never a stranger.)"""
        return self.level(name) == "all" and self.catalog[name].strangers

    def names_for_strangers(self) -> list[str]:
        return sorted(name for name in self._levels if self.on_for_stranger(name))

    def on_for_id(self, account_id: int, name: str) -> bool:
        """The same for an account that is known by its number only (background work).
        An account that no longer exists has nothing on."""
        self.level(name)  # a wrong name is a mistake whoever asks
        store = self._accounts()
        account = None if store is None else store.account_by_id(account_id)
        return account is not None and self.on_for(account, name)

    def on_for_caller(self, caller: object, name: str) -> bool:
        """Whether ``name`` is on for a request's caller. Anything but a caller let in
        by the gate has nothing on."""
        from ontheclock.api.security import Caller  # not at the top: config imports this module

        if not isinstance(caller, Caller):
            self.level(name)
            return False
        return self.on_for(caller.account, name)

    def names_on(self, account: Account | None) -> list[str]:
        """The features that are on for this account, sorted."""
        return sorted(name for name in self._levels if self.on_for(account, name))


def feature_on(request: Request, name: str) -> bool:
    """Whether feature ``name`` is on for the caller of this request."""
    features: Features = request.app.state.features
    return features.on_for_caller(getattr(request.state, "caller", None), name)


def feature_on_for(features: Features, account_id: int, name: str) -> bool:
    """Whether feature ``name`` is on for an account, for work that has an account number
    and no request (the alert loop)."""
    return features.on_for_id(account_id, name)
