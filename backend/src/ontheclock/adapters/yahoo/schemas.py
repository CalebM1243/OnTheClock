"""What the browser extension sends to start following a Yahoo draft.

The extension reads the league in the user's own browser (so their login stays there)
and sends the parts these models read. Unknown fields are ignored, so an extension newer
than the server still works. Nothing here names a person: no manager account ids, only
Yahoo's team ids and team names.

The field names follow the way Yahoo's fantasy pages name things (league settings:
``num_teams``, ``draft_type``, ``roster_positions``, ``stat_categories``,
``stat_modifiers``); how a football league fills each is checked by the recording in
#1133. A rule that can't be understood is never guessed: it is reported
(``scoringNotRead``) and left out of pick advice.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from ontheclock.adapters.espn.schemas import Average, Flag, LooseInt, Text

MAX_TEAMS_SENT = 64
MAX_SCORING_ITEMS = 400
MAX_PLAYERS_SENT = 6000


def _points(value: Any) -> Any:
    """Points as a finite number: a number, or a decimal string (Yahoo sends both)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if isinstance(value, int | float) and abs(value) <= 10_000 and value == value:
        return float(value)
    return None


def _code(value: Any) -> Any:
    """A short label such as ``W/R/T`` or ``BN``."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped[:24] or None
    return None


Points = Annotated[float | None, BeforeValidator(_points)]
Code = Annotated[str | None, BeforeValidator(_code)]


class YahooModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class YahooRosterSlot(YahooModel):
    position: Code = None
    """Yahoo's label: ``QB``, ``RB``, ``WR``, ``TE``, ``W/R/T``, ``W/T``, ``Q/W/R/T``,
    ``K``, ``DEF``, ``BN``, ``IR``..."""
    count: LooseInt = None


class YahooBonus(YahooModel):
    target: Points = None
    points: Points = None


class YahooStatRule(YahooModel):
    """One scoring rule: a stat category and what a unit of it is worth."""

    stat_id: LooseInt = None
    """Yahoo's id for the category, kept to say which rule could not be read."""
    name: Text = None
    """Yahoo's name (``Passing Yards``) or its short name (``Pass Yds``)."""
    display_name: Text = None
    position_type: Code = None
    """Who scores it: ``O`` an offensive player, ``K`` a kicker, ``DT`` a team defense,
    ``D`` a defensive player."""
    value: Points = None
    """Points per unit (a decimal like ``0.04`` per yard, or ``1`` per catch)."""
    bonuses: list[YahooBonus] = Field(default_factory=list, max_length=20)
    """Extra points for reaching a number of the stat in a game (300 passing yards)."""


class YahooTeam(YahooModel):
    team_id: LooseInt = None
    name: Text = None
    draft_position: LooseInt = None
    """The draft slot Yahoo gave the team, once it has set the order (about 30 minutes
    before the draft). ``None`` until then."""


class YahooDraftSettings(YahooModel):
    draft_type: Code = None
    """``live`` for a draft in a room; ``offline`` has no room to follow."""
    is_auction: Flag = False
    status: Code = None
    """``predraft``, ``drafting`` or ``postdraft``."""
    pick_seconds: LooseInt = None
    draft_time: LooseInt = None
    """When the draft starts: seconds since 1970 (UTC)."""


class YahooLeague(YahooModel):
    """The league as the extension sends it."""

    name: Text = None
    num_teams: LooseInt = None
    """Teams that have joined so far: a league still filling counts fewer than it will
    have, which is why the room's ``R`` frame decides the size."""
    draft: YahooDraftSettings = Field(default_factory=YahooDraftSettings)
    roster_positions: list[YahooRosterSlot] = Field(default_factory=list, max_length=40)
    scoring: list[YahooStatRule] = Field(default_factory=list, max_length=MAX_SCORING_ITEMS)
    teams: list[YahooTeam] = Field(default_factory=list, max_length=MAX_TEAMS_SENT)
    keeper_count: LooseInt = None
    """More than zero: a keeper league."""
    max_roster_size: LooseInt = None


class YahooPlayer(YahooModel):
    """One entry of the player list the extension sends with the league."""

    id: int
    name: Text = None
    position: Code = None
    """Yahoo's eligible positions, space or comma separated (``WR``, ``RB,WR``)."""
    team: Code = None
    """The NFL team's abbreviation as Yahoo shows it."""
    rank: Average = None
    """Yahoo's own overall rank in its draft room's list."""
    adp: Average = None
    """Yahoo's average draft position."""
