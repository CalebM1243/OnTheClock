"""ESPN's league JSON, parsed leniently.

The browser extension reads the league from ESPN's read API with the user's own login
(``lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/<season>/segments/0/
leagues/<id>?view=mSettings&view=mTeam&view=mDraftDetail``) and sends the server the
parts these models read. Unknown fields are ignored; anything ESPN changes should fail
here, in one place. Fields marked "unverified" have not been checked against a real
league yet.

Account ids (SWIDs: team ``owners``, ``members``, a pick's ``memberId``) are
deliberately not modelled, and the extension strips them before sending. It sends only
whether a team has an owner at all (``hasOwner``) and, per team, an **owner key**: a
SHA-256 of the league id and the team's primary owner, cut to 32 hex characters
(``core/espn.ts``, ``ownerKey``). It names the same person in every season of one league,
so past drafts can be matched to this season's managers, but it can't be turned back
into the account id and doesn't match the same person in another league.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

log = logging.getLogger(__name__)

MAX_TEAMS_SENT = 64
MAX_PICKS_SENT = 64 * 100
MAX_SCORING_ITEMS = 400
MOCK_LOBBY = "MOCKDRAFT_LOBBY"


def _int_or_none(value: Any) -> Any:
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.removeprefix("-").isdecimal() and len(stripped) <= 18:
            return int(stripped)
        return None
    return value


def _text_or_none(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped[:120] or None
    return None


def _flag(value: Any) -> Any:
    """``true`` only for JSON ``true``: anything else is no."""
    return value is True


def _yes(value: Any) -> Any:
    """A yes or no of the draft. Empty or odd is no, as when it is left out; 1 and
    ``"true"`` stay yes, as they always were."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return value == 1


def _group(value: Any) -> Any:
    """A part of the league; empty or odd reads as left out."""
    return value if isinstance(value, (dict, BaseModel)) else {}


def _rows(value: Any) -> Any:
    """A list; empty or odd reads as left out, and so does an empty entry of it."""
    return [row for row in value if row is not None] if isinstance(value, list) else []


def _rules(value: Any) -> Any:
    """The scoring rules, saying so when ESPN left one or all of them empty."""
    rows = _rows(value)
    if value is None or len(rows) != len(value if isinstance(value, list) else rows):
        log.warning("ESPN sent a scoring rule with an empty value: scoringItems")
    return rows


def _pick_order(value: Any) -> Any:
    """A whole order or none: closing the gap of one odd team would move every pick."""
    if not isinstance(value, list):
        return []
    teams = [_int_or_none(team) for team in value]
    return teams if all(isinstance(team, int) for team in teams) else []


def _points(value: Any) -> Any:
    """An empty rule scores nothing, as one with no points does. Text stays, to be
    refused: a league whose scoring we can't read is not one we can advise."""
    if value is None:
        log.warning("ESPN sent a scoring rule with an empty value: points")
        return 0.0
    return value


def _overrides(value: Any) -> Any:
    """Points by lineup slot; an odd entry is dropped and the others stay."""
    given = value if isinstance(value, dict) else {}
    check = _number_or_none(-10_000, 10_000)
    out: dict[str, float] = {}
    for slot, points in given.items():
        try:
            kept = check(float(points) if isinstance(points, str) else points)
        except ValueError:
            kept = None
        if kept is not None:
            out[str(slot)] = kept
    if len(out) != len(given) or not isinstance(value, dict):
        log.warning("ESPN sent a scoring rule with an empty value: pointsOverrides")
    return out


def _count_map(value: Any) -> Any:
    """``{"0": 1, "2": 2}`` with ids as strings; anything that isn't a small whole
    number is dropped."""
    if not isinstance(value, dict):
        return {}
    out: dict[int, int] = {}
    for key, count in list(value.items())[:200]:
        slot, number = _int_or_none(key), _int_or_none(count)
        if isinstance(slot, int) and isinstance(number, int) and 0 <= number <= 100:
            out[slot] = number
    return out


def _rank_map(value: Any) -> Any:
    """``{"PPR": 12, "STANDARD": 10}``: ESPN's draft rank of a player by rank type.
    Anything that isn't a short name and a whole number from 1 to 5,000 is dropped."""
    if not isinstance(value, dict):
        return {}
    out: dict[str, int] = {}
    for key, rank in list(value.items())[:16]:
        number = _int_or_none(rank)
        if (
            isinstance(key, str)
            and 0 < len(key) <= 24
            and key.isascii()
            and key.replace("_", "").isalnum()
            and isinstance(number, int)
            and 1 <= number <= 5000
        ):
            out[key.upper()] = number
    return out


def _number_or_none(low: float, high: float) -> Any:
    """A validator for a finite number between ``low`` and ``high``; anything else
    (a string, a bool, NaN, out of range) is ``None``."""

    def check(value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value) if math.isfinite(value) and low <= value <= high else None

    return check


def _auction_values(value: Any) -> Any:
    """``{"PPR": 40.0}``: ESPN's auction value by rank type; odd entries are dropped."""
    if not isinstance(value, dict):
        return {}
    out: dict[str, float] = {}
    check = _number_or_none(0, 1000)
    for key, worth in list(value.items())[:16]:
        number = check(worth)
        if isinstance(key, str) and re.fullmatch(r"[A-Z_]{1,24}", key) and number is not None:
            out[key] = number
    return out


def _projection(value: Any) -> Any:
    """``{"total": 301.2, "stats": {"53": 90.5}}``: ESPN's whole-season projection for
    the player (stat id ``10<season>``); anything odd is dropped, ``None`` if nothing is
    left."""
    if not isinstance(value, dict):
        return None
    total = _number_or_none(-1000, 10_000)(value.get("total"))
    check = _number_or_none(-10_000, 100_000)
    stats: dict[str, float] = {}
    raw = value.get("stats")
    for key, number in list((raw if isinstance(raw, dict) else {}).items())[:120]:
        kept = check(number)
        if isinstance(key, str) and re.fullmatch(r"\d{1,4}", key) and kept is not None:
            stats[key] = kept
    if total is None and not stats:
        return None
    return {"total": total, "stats": stats}


_OWNER_KEY = re.compile(r"[0-9a-f]{32}")


def _owner_key_or_none(value: Any) -> Any:
    """An owner key as the extension makes it; anything else (a raw SWID above all)
    is dropped, never kept."""
    if isinstance(value, str) and _OWNER_KEY.fullmatch(value):
        return value
    return None


def _bool_or_none(value: Any) -> Any:
    return value if isinstance(value, bool) else None


LooseInt = Annotated[int | None, BeforeValidator(_int_or_none)]
OwnerKey = Annotated[str | None, BeforeValidator(_owner_key_or_none)]
OwnerFlag = Annotated[bool | None, BeforeValidator(_bool_or_none)]
Flag = Annotated[bool, BeforeValidator(_flag)]
Yes = Annotated[bool, BeforeValidator(_yes)]
RankMap = Annotated[dict[str, int], BeforeValidator(_rank_map)]
AuctionValues = Annotated[dict[str, float], BeforeValidator(_auction_values)]
Average = Annotated[float | None, BeforeValidator(_number_or_none(0.01, 5000))]
Projection = Annotated[dict[str, Any] | None, BeforeValidator(_projection)]
Text = Annotated[str | None, BeforeValidator(_text_or_none)]
CountMap = Annotated[dict[int, int], BeforeValidator(_count_map)]


class EspnModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class EspnDraftSettings(EspnModel):
    type: Text = None
    """``SNAKE``, ``AUCTION``, ``OFFLINE`` (seen); ``LINEAR`` assumed possible."""
    pick_order: Annotated[list[int], BeforeValidator(_pick_order)] = Field(
        default_factory=list, alias="pickOrder", max_length=64
    )
    """Team ids in draft-board order (column 1 first). Empty until the order is set."""
    time_per_selection: LooseInt = Field(default=None, alias="timePerSelection")
    auction_budget: LooseInt = Field(default=None, alias="auctionBudget")
    keeper_count: LooseInt = Field(default=None, alias="keeperCount")
    date: LooseInt = None
    """Draft start, epoch milliseconds."""
    league_sub_type: Text = Field(default=None, alias="leagueSubType")
    """``MOCKDRAFT_LOBBY`` in a room of ESPN's mock draft lobby (seen, December 2026);
    not sent by extensions built before it was read."""

    @property
    def is_mock_lobby(self) -> bool:
        return self.league_sub_type == MOCK_LOBBY


class EspnRosterSettings(EspnModel):
    lineup_slot_counts: CountMap = Field(default_factory=dict, alias="lineupSlotCounts")
    position_limits: CountMap = Field(default_factory=dict, alias="positionLimits")
    """By ESPN position id; ``0`` = no limit. Whether the draft room enforces them is
    unverified."""


class EspnScoringItem(EspnModel):
    stat_id: LooseInt = Field(default=None, alias="statId")
    points: Annotated[float, BeforeValidator(_points)] = 0.0
    points_overrides: Annotated[dict[str, float], BeforeValidator(_overrides)] = Field(
        default_factory=dict, alias="pointsOverrides"
    )
    """Points by lineup slot id where they differ (e.g. TE receptions)."""


class EspnScoringSettings(EspnModel):
    scoring_items: Annotated[list[EspnScoringItem], BeforeValidator(_rules)] = Field(
        default_factory=list, alias="scoringItems", max_length=MAX_SCORING_ITEMS
    )
    scoring_enhancement_type: Text = Field(default=None, alias="scoringEnhancementType")
    """``WIN_BONUS_TOP_HALF``: a win for each team in the top half of the week's scores
    (the open-source ``espn-api`` reads it so; unverified)."""


class EspnScheduleSettings(EspnModel):
    """The season's shape (unverified against a real league; the names as the
    open-source ``espn-api`` package reads them)."""

    matchup_period_count: LooseInt = Field(default=None, alias="matchupPeriodCount")
    """Regular-season matchups."""
    matchup_period_length: LooseInt = Field(default=None, alias="matchupPeriodLength")
    """Weeks a regular-season matchup lasts (assumed)."""
    playoff_team_count: LooseInt = Field(default=None, alias="playoffTeamCount")
    playoff_matchup_period_length: LooseInt = Field(
        default=None, alias="playoffMatchupPeriodLength"
    )
    """Weeks each playoff round lasts."""
    variable_playoff_matchup_period_length: Flag = Field(
        default=False, alias="variablePlayoffMatchupPeriodLength"
    )
    playoff_matchup_period_length_by_round: CountMap = Field(
        default_factory=dict, alias="playoffMatchupPeriodLengthByRound"
    )
    """Weeks by round number, when the rounds differ."""
    playoff_reseed: Flag = Field(default=False, alias="playoffReseed")


class EspnSettings(EspnModel):
    name: Text = None
    size: LooseInt = None
    draft_settings: Annotated[EspnDraftSettings, BeforeValidator(_group)] = Field(
        default_factory=EspnDraftSettings, alias="draftSettings"
    )
    roster_settings: Annotated[EspnRosterSettings, BeforeValidator(_group)] = Field(
        default_factory=EspnRosterSettings, alias="rosterSettings"
    )
    scoring_settings: Annotated[EspnScoringSettings, BeforeValidator(_group)] = Field(
        default_factory=EspnScoringSettings, alias="scoringSettings"
    )
    schedule_settings: Annotated[EspnScheduleSettings, BeforeValidator(_group)] = Field(
        default_factory=EspnScheduleSettings, alias="scheduleSettings"
    )


class EspnTeam(EspnModel):
    id: int = Field(ge=1, le=64)
    abbrev: Text = None
    name: Text = None
    location: Text = None
    nickname: Text = None
    division_id: LooseInt = Field(default=None, alias="divisionId")
    """The team's division (from 0; a league without divisions has every team in 0)."""
    has_owner: OwnerFlag = Field(default=None, alias="hasOwner")
    """Whether any account owns the team, as the extension saw it (``owners`` or
    ``primaryOwner`` present); never who. ``None`` from an extension built before
    this was sent. In a mock lobby room the teams nobody joined have no owner (seen:
    eleven of twelve, named "Team N", drafted by ESPN's computer)."""
    owner_key: OwnerKey = Field(default=None, alias="ownerKey")
    """The team's primary owner as an owner key (see the module docstring); ``None``
    if the extension sent none (older extensions) or the team has no owner."""

    @property
    def display_name(self) -> str | None:
        joined = " ".join(part for part in (self.location, self.nickname) if part).strip()
        return self.name or joined or self.abbrev


class EspnDraftPick(EspnModel):
    """A board pick in ``draftDetail.picks``. Before and during a draft ESPN lists
    ``playerId: -1`` (seen); whether the list already holds every pick with its owner
    after trades, and kept players with ``keeper: true``, is unverified."""

    overall_pick_number: LooseInt = Field(default=None, alias="overallPickNumber")
    round_id: LooseInt = Field(default=None, alias="roundId")
    round_pick_number: LooseInt = Field(default=None, alias="roundPickNumber")
    team_id: LooseInt = Field(default=None, alias="teamId")
    player_id: LooseInt = Field(default=None, alias="playerId")
    keeper: Yes = False
    reserved_for_keeper: Yes = Field(default=False, alias="reservedForKeeper")
    bid_amount: LooseInt = Field(default=None, alias="bidAmount")
    auto_draft_type_id: LooseInt = Field(default=None, alias="autoDraftTypeId")
    """How the pick was made, in a finished draft: 0 by the manager; 1, 2 and 3 by
    ESPN's autodraft (seen in a real league, December 2026: on every 0 pick the pick's
    member was the team's owner). ``None`` when not sent."""


class EspnDraftDetail(EspnModel):
    drafted: Yes = False
    in_progress: Yes = Field(default=False, alias="inProgress")
    picks: Annotated[list[EspnDraftPick], BeforeValidator(_rows)] = Field(
        default_factory=list, max_length=MAX_PICKS_SENT
    )


class EspnLeague(EspnModel):
    """The league as the extension sends it."""

    id: LooseInt = None
    season_id: LooseInt = Field(default=None, alias="seasonId")
    settings: Annotated[EspnSettings, BeforeValidator(_group)] = Field(default_factory=EspnSettings)
    teams: list[EspnTeam] = Field(default_factory=list, max_length=MAX_TEAMS_SENT)
    draft_detail: Annotated[EspnDraftDetail, BeforeValidator(_group)] = Field(
        default_factory=EspnDraftDetail, alias="draftDetail"
    )


class EspnPlayer(EspnModel):
    """One entry of the player list the extension sends with the league (from ESPN's
    ``players_wl`` view: unverified which fields it carries in July)."""

    id: int
    full_name: Text = Field(default=None, alias="fullName")
    default_position_id: LooseInt = Field(default=None, alias="defaultPositionId")
    pro_team_id: LooseInt = Field(default=None, alias="proTeamId")
    draft_ranks: RankMap = Field(default_factory=dict, alias="draftRanks")
    """ESPN's own draft rank of the player by rank type (``PPR``, ``STANDARD``,
    ``SUPERFLEX``), from ESPN's public rankings (``kona_player_info``'s
    ``draftRanksByRankType``). It is the order an ESPN draft room lists players in and
    its autodraft drafts from. Empty for a player ESPN doesn't rank."""
    adp: Average = None
    """ESPN's average draft position of the player (``ownership.averageDraftPosition``),
    kept only as a dated copy (:mod:`ontheclock.waivers.espn_numbers`). Never used in
    advice or odds. An older extension leaves it out."""
    auction_average: Average = Field(default=None, alias="auctionAverage")
    """ESPN's average auction price (``ownership.auctionValueAverage``); same use."""
    auction_values: AuctionValues = Field(default_factory=dict, alias="auctionValues")
    """ESPN's auction value beside each rank type; same use."""
    season_projection: Projection = Field(default=None, alias="seasonProjection")
    """ESPN's whole-season projection: ``total`` points in a default league and the
    stat line by ESPN stat id; same use."""
