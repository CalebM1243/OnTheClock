"""Raw Sleeper API payloads, parsed leniently.

These mirror Sleeper's JSON closely and live only inside the Sleeper adapter. They are
deliberately tolerant: unknown fields are ignored, ids may arrive as numbers or strings,
and optional blocks may be ``null``. Anything Sleeper changes should fail here, loudly
and in one place, rather than deep inside the draft engine.

Reference: https://docs.sleeper.com/ and the project's "Sleeper draft API reference" doc.
Fields marked "unverified" have not yet been checked against a live draft.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _id_to_str(value: Any) -> Any:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return _id_to_str(value)


def _to_int_or_none(value: Any) -> Any:
    """Sleeper sends some numbers as strings (``"amount": "45"``) and blanks as ``""``."""
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return int(float(stripped))
        except (ValueError, OverflowError):  # "abc", or "1e400" (infinity has no int)
            return value
    return value


def _dict_or_none(value: Any) -> Any:
    if not isinstance(value, dict):
        return None
    label = value.get("scoring_type")
    return {"scoring_type": label if isinstance(label, str) else None}


def _size_hints(value: Any) -> Any:
    """The board size from a draft list entry's ``settings``, when it is there and
    reads as whole numbers; anything else reads as "not given"."""
    if not isinstance(value, dict):
        return None
    hints: dict[str, int] = {}
    for key in ("teams", "rounds"):
        number = _to_int_or_none(value.get(key))
        if isinstance(number, int) and not isinstance(number, bool):
            hints[key] = number
    return hints


def _whole_number(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        return int(number) if number.is_integer() else None
    return None


def _slot_map(value: Any) -> Any:
    """``slot_to_roster_id`` with the entries we can't read left out. A real crawl met
    drafts (about 1 in 200) whose map has a key that is not a slot number; failing the
    whole draft for it lost the draft. A column left out reads as "roster not known",
    which every user of the map already handles (the pick's own ``draft_slot``)."""
    if not isinstance(value, dict):
        return value
    readable: dict[int, int | None] = {}
    for key, roster in value.items():
        slot = _whole_number(key)
        if slot is None:
            continue
        readable[slot] = None if roster is None else _whole_number(roster)
    return readable


def _text_or_nothing(value: Any) -> str | None:
    """Text as given (a number id as text); a blank or anything else as nothing."""
    value = _blank_to_none(value)
    return value if isinstance(value, str) else None


SleeperId = Annotated[str, BeforeValidator(_id_to_str)]
"""Ids are strings in Sleeper's docs, but treat numeric ids the same way."""
OptionalSleeperId = Annotated[str | None, BeforeValidator(_blank_to_none)]
LooseInt = Annotated[int | None, BeforeValidator(_to_int_or_none)]
LenientInt = Annotated[int | None, BeforeValidator(_whole_number)]
"""A whole number, or nothing for anything else: for fields that must never stop a
draft from being read."""
LenientText = Annotated[str | None, BeforeValidator(_text_or_nothing)]


class SleeperModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


# --------------------------------------------------------------------------- league


class SleeperLeagueSettings(SleeperModel):
    """Fields read only for the draft report's season are :data:`LenientInt`: a value
    that makes no sense there must not stop the draft from being read."""

    num_teams: LooseInt = None
    type: LooseInt = None
    """0 redraft, 1 keeper, 2 dynasty."""
    draft_rounds: LooseInt = None
    reserve_slots: LooseInt = None
    taxi_slots: LooseInt = None
    best_ball: LooseInt = None
    """1 for a best-ball league (unverified)."""
    start_week: LenientInt = None
    """The NFL week the league's season starts."""
    playoff_week_start: LenientInt = None
    """The NFL week of the first playoff round."""
    playoff_teams: LenientInt = None
    playoff_round_type: LenientInt = None
    """0 one week a round, 1 a two-week final, 2 two weeks every round (as the community
    documents it; unverified)."""
    playoff_seed_type: LenientInt = None
    """1 re-seeds after each round, 0 keeps the bracket (unverified)."""
    league_average_match: LenientInt = None
    """1: each team also plays the league median every week."""
    divisions: LenientInt = None
    """How many divisions the league has (0 or missing: none)."""
    max_keepers: LenientInt = None
    """How many players each team may keep (keeper and dynasty leagues; Sleeper's
    league settings, unverified on a real keeper league)."""


class SleeperLeague(SleeperModel):
    league_id: SleeperId
    name: str | None = None
    season: str
    status: LenientText = None
    sport: str | None = None
    total_rosters: LooseInt = None
    draft_id: OptionalSleeperId = None
    previous_league_id: OptionalSleeperId = None
    roster_positions: list[str] = Field(default_factory=list)
    scoring_settings: dict[str, float] = Field(default_factory=dict)
    settings: SleeperLeagueSettings = Field(default_factory=SleeperLeagueSettings)


class SleeperUserMetadata(SleeperModel):
    team_name: str | None = None


class SleeperUser(SleeperModel):
    user_id: SleeperId
    username: str | None = None
    display_name: str | None = None
    metadata: SleeperUserMetadata | None = None
    is_owner: bool | None = None


class SleeperRosterSettings(SleeperModel):
    division: LenientInt = None
    """The team's division, counted from 1, in a league with divisions (unverified)."""


def _settings_or_none(value: Any) -> Any:
    """A roster's settings block, or nothing when it isn't one: only the division is
    read from it, which must never stop a draft from being read."""
    return value if isinstance(value, dict) else None


class SleeperRoster(SleeperModel):
    roster_id: int
    owner_id: OptionalSleeperId = None
    co_owners: list[SleeperId] | None = None
    players: list[SleeperId] | None = None
    keepers: list[SleeperId] | None = None
    settings: Annotated[SleeperRosterSettings | None, BeforeValidator(_settings_or_none)] = None


# ---------------------------------------------------------------------------- draft


class SleeperDraftSettings(SleeperModel):
    teams: int
    rounds: int
    pick_timer: LooseInt = None
    reversal_round: LooseInt = None
    player_type: LooseInt = None
    """Who the draft room offers, as Sleeper numbers it: 0 every player (unverified
    for the others: 1 rookies only, 2 veterans only). Kept raw in the corpus so the
    meaning can be checked against the players actually picked."""
    budget: LooseInt = None
    """Auction budget per team (unverified)."""
    nomination_timer: LooseInt = None
    # Per-position slot counts. Sleeper repeats the roster here; we only need them for
    # mock drafts, which have no league ``roster_positions``.
    slots_qb: LooseInt = None
    slots_rb: LooseInt = None
    slots_wr: LooseInt = None
    slots_te: LooseInt = None
    slots_flex: LooseInt = None
    slots_wrrb_flex: LooseInt = None
    slots_rec_flex: LooseInt = None
    slots_super_flex: LooseInt = None
    slots_k: LooseInt = None
    slots_def: LooseInt = None
    slots_dl: LooseInt = None
    slots_lb: LooseInt = None
    slots_db: LooseInt = None
    slots_idp_flex: LooseInt = None
    slots_bn: LooseInt = None
    enforce_position_limits: LooseInt = None
    """1 when the draft room refuses a pick past a position limit (Sleeper's default
    when a league sets limits)."""
    # The most players of a position one team may hold. Only the positions the league
    # set a limit for are sent.
    position_limit_qb: LooseInt = None
    position_limit_rb: LooseInt = None
    position_limit_wr: LooseInt = None
    position_limit_te: LooseInt = None
    position_limit_k: LooseInt = None
    position_limit_def: LooseInt = None
    position_limit_dl: LooseInt = None
    position_limit_lb: LooseInt = None
    position_limit_db: LooseInt = None


class SleeperDraftMetadata(SleeperModel):
    scoring_type: str | None = None
    """e.g. ``std``, ``half_ppr``, ``ppr``, ``2qb``, ``idp``, ``dynasty_ppr``."""
    name: str | None = None
    # Auctions: who is up for bids (recorded from a live auction mock, December 2026;
    # Sleeper sends the numbers as strings). Read leniently: an odd value here must
    # not stop the draft from being read, it only means nothing is known of the block.
    nominated_player_id: LenientText = None
    """The player up for bids; absent or blank between a sale and the next one."""
    highest_offer: LenientInt = None
    """The high bid, in dollars."""
    offering_slot: LenientInt = None
    """The draft slot of the team holding the high bid."""
    nominating_slot: LenientInt = None
    """The draft slot of the team that put him up (or is to put someone up)."""
    timer_end_at: LenientText = None
    """When bidding ends, ISO 8601 UTC."""
    last_action_at: LenientInt = None
    """When the last thing happened in the room (a nomination, a bid, a sale, a
    hover), Unix epoch milliseconds."""


class SleeperDraft(SleeperModel):
    draft_id: SleeperId
    league_id: OptionalSleeperId = None
    type: str
    status: str
    season: str
    sport: str | None = None
    start_time: LooseInt = None
    """Unix epoch milliseconds."""
    last_picked: LooseInt = None
    """When the latest pick was made, Unix epoch milliseconds (Sleeper's docs show it;
    absent before the first pick)."""
    settings: SleeperDraftSettings
    metadata: SleeperDraftMetadata | None = None
    draft_order: dict[SleeperId, int] | None = None
    """user_id -> draft slot. ``null`` until the order is set."""
    slot_to_roster_id: Annotated[dict[int, int | None] | None, BeforeValidator(_slot_map)] = None
    """draft slot -> roster_id. ``null`` for mock drafts."""


class SleeperDraftSizeHints(SleeperModel):
    teams: int | None = None
    rounds: int | None = None


class SleeperDraftSummary(SleeperModel):
    """A draft as listed under a user (``/user/<id>/drafts/nfl/<season>``).

    Only the fields needed to decide whether to fetch the full draft are required; the
    list may omit settings, so the crawler fetches ``/draft/<id>`` for every draft it
    keeps and checks it again there.
    """

    draft_id: SleeperId
    league_id: OptionalSleeperId = None
    type: str | None = None
    status: str | None = None
    season: str | None = None
    sport: str | None = None
    start_time: LooseInt = None
    """Unix epoch milliseconds, when the list carries it."""
    metadata: Annotated[SleeperDraftMetadata | None, BeforeValidator(_dict_or_none)] = None
    """The draft's labels (scoring type), when the list carries them. Only a hint for
    skipping early, so anything unexpected here reads as "not given"."""
    settings: Annotated[SleeperDraftSizeHints | None, BeforeValidator(_size_hints)] = None
    """Teams and rounds, when the list carries them. Also only a hint for skipping
    early: a draft the hint lets through is still checked on its own full settings."""


class SleeperPickMetadata(SleeperModel):
    first_name: str | None = None
    last_name: str | None = None
    position: str | None = None
    team: str | None = None
    status: LenientText = None
    injury_status: LenientText = None
    """The player's injury tag as it stood when he was picked (``PUP``, ``IR``,
    ``Questionable``...); blank for a healthy player."""
    news_updated: LenientInt = None
    """When the player's news last changed, Unix epoch milliseconds."""
    amount: LooseInt = None
    """Auction price (unverified)."""


class SleeperPick(SleeperModel):
    draft_id: SleeperId
    pick_no: int
    round: int
    draft_slot: int
    roster_id: LooseInt = None
    picked_by: OptionalSleeperId = None
    player_id: SleeperId
    is_keeper: bool | None = None
    metadata: SleeperPickMetadata = Field(default_factory=SleeperPickMetadata)


class SleeperTradedPick(SleeperModel):
    season: str
    round: int
    roster_id: int
    """Original owner: the roster whose draft slot the pick sits in."""
    owner_id: int
    """Current owner (a roster_id, despite the name)."""
    previous_owner_id: int | None = None
