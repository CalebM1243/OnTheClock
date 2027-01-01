"""Pure functions from a Yahoo league, as the extension sends it, to the shared
:class:`DraftContext`.

Yahoo's scoring is translated into Sleeper's stat keys (the projections behind pick advice
are Sleeper's) **by the names Yahoo gives each category**, not by number: the extension
sends each rule with its name and short name from Yahoo's own stat list, and the names
below are the ones Yahoo's help page "Scoring categories and abbreviations in Yahoo
Fantasy Football" uses. Distances and point bands (``Field Goals 40-49``, ``Points
Allowed 7-13``) are read as numbers and matched to the Sleeper keys they cover exactly.
A rule that no key can say is **never guessed**: it is reported in the list of stat ids
that could not be read, and kept in ``raw`` as ``yahoo_stat_<id>`` so that advice can say
what it leaves out.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from functools import cache
from itertools import pairwise

from pydantic import ValidationError

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.yahoo.schemas import YahooLeague, YahooStatRule
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform
from ontheclock.domain.enums import RosterSlot as Slot
from ontheclock.domain.models import (
    MAX_ROUNDS,
    DraftContext,
    DraftSettings,
    Manager,
    RosterRequirements,
    ScoringSettings,
    TradedPick,
)

log = logging.getLogger(__name__)

UNREAD_PREFIX = "yahoo_stat_"

# ------------------------------------------------------------------------- roster

LINEUP_SLOTS: Mapping[str, Slot] = {
    "QB": Slot.QB,
    "RB": Slot.RB,
    "WR": Slot.WR,
    "TE": Slot.TE,
    "K": Slot.K,
    "DEF": Slot.DEF,
    "W/R/T": Slot.FLEX,
    "W/T": Slot.REC_FLEX,
    "W/R": Slot.WRRB_FLEX,
    "Q/W/R/T": Slot.SUPER_FLEX,
    "DL": Slot.DL,
    "DT": Slot.DL,
    "DE": Slot.DL,
    "LB": Slot.LB,
    "DB": Slot.DB,
    "CB": Slot.DB,
    "S": Slot.DB,
    "D": Slot.IDP_FLEX,
    "BN": Slot.BENCH,
}
"""Yahoo's lineup label -> our slot. A label not listed (a punter, a head coach) is a bench
spot: it is drafted, and counting it keeps the number of rounds right."""

RESERVE_SLOTS = frozenset({"IR", "IR+", "NA"})
"""On the roster, not drafted."""


def _label(text: str | None) -> str:
    return re.sub(r"\s+", "", (text or "")).upper()


def map_roster(league: YahooLeague) -> RosterRequirements:
    slots: dict[Slot, int] = {}
    reserve = 0
    for entry in league.roster_positions:
        count = entry.count or 0
        label = _label(entry.position)
        if not label or not 0 < count <= 100:
            continue
        if label in RESERVE_SLOTS:
            reserve += count
            continue
        slot = LINEUP_SLOTS.get(label, Slot.BENCH)
        slots[slot] = slots.get(slot, 0) + count
    if not slots:
        raise UnexpectedPayloadError("the Yahoo league has no roster slots")
    return RosterRequirements(slots=slots, reserve_slots=reserve)


# ------------------------------------------------------------------------ scoring

_OFFENSE: Mapping[str, tuple[tuple[str, float], ...]] = {
    "passing yards": (("pass_yd", 1.0),),
    "pass yds": (("pass_yd", 1.0),),
    "passing touchdowns": (("pass_td", 1.0),),
    "pass td": (("pass_td", 1.0),),
    "passing attempts": (("pass_att", 1.0),),
    "pass att": (("pass_att", 1.0),),
    "completions": (("pass_cmp", 1.0),),
    "comp": (("pass_cmp", 1.0),),
    "incomplete passes": (("pass_inc", 1.0),),
    "inc": (("pass_inc", 1.0),),
    "interceptions thrown": (("pass_int", 1.0),),
    "int": (("pass_int", 1.0),),
    "times sacked": (("pass_sack", 1.0),),
    "sack": (("pass_sack", 1.0),),
    "rushing attempts": (("rush_att", 1.0),),
    "rush att": (("rush_att", 1.0),),
    "rushing yards": (("rush_yd", 1.0),),
    "rush yds": (("rush_yd", 1.0),),
    "rushing touchdowns": (("rush_td", 1.0),),
    "rush td": (("rush_td", 1.0),),
    "receptions": (("rec", 1.0),),
    "rec": (("rec", 1.0),),
    "receiving yards": (("rec_yd", 1.0),),
    "rec yds": (("rec_yd", 1.0),),
    "receiving touchdowns": (("rec_td", 1.0),),
    "rec td": (("rec_td", 1.0),),
    "return yards": (("kr_yd", 1.0), ("pr_yd", 1.0)),
    "ret yds": (("kr_yd", 1.0), ("pr_yd", 1.0)),
    "return touchdowns": (("st_td", 1.0),),
    "ret td": (("st_td", 1.0),),
    "2-point conversion": (("pass_2pt", 1.0), ("rush_2pt", 1.0), ("rec_2pt", 1.0)),
    "2-pt": (("pass_2pt", 1.0), ("rush_2pt", 1.0), ("rec_2pt", 1.0)),
    "fumble": (("fum", 1.0),),
    "fumb": (("fum", 1.0),),
    "fumble lost": (("fum_lost", 1.0),),
    "fumb lost": (("fum_lost", 1.0),),
    "offensive fumble return touchdowns": (("fum_rec_td", 1.0),),
    "off fum ret td": (("fum_rec_td", 1.0),),
    "40+ yard passing touchdowns": (("pass_td_40p", 1.0),),
    "passing 40 yd td": (("pass_td_40p", 1.0),),
    "40+ yard reception touchdowns": (("rec_td_40p", 1.0),),
    "receiving 40 yd td": (("rec_td_40p", 1.0),),
}
"""Offensive players' categories: lower-case name or short name -> Sleeper keys."""

_KICKER: Mapping[str, tuple[tuple[str, float], ...]] = {
    "field goal": (("fgm", 1.0),),
    "fg": (("fgm", 1.0),),
    "field goal missed": (("fgmiss", 1.0),),
    "fgm": (("fgmiss", 1.0),),
    "point after attempt made": (("xpm", 1.0),),
    "pat made": (("xpm", 1.0),),
    "point after attempt missed": (("xpmiss", 1.0),),
    "pat miss": (("xpmiss", 1.0),),
}

_TEAM_DEFENSE: Mapping[str, tuple[tuple[str, float], ...]] = {
    "sacks recorded": (("sack", 1.0),),
    "sack": (("sack", 1.0),),
    "interceptions made": (("int", 1.0),),
    "int": (("int", 1.0),),
    "fumbles recovered": (("fum_rec", 1.0),),
    "fumb rec": (("fum_rec", 1.0),),
    "safeties": (("safe", 1.0),),
    "safe": (("safe", 1.0),),
    "touchdowns": (("def_td", 1.0),),
    "td": (("def_td", 1.0),),
    "blocked kicks": (("blk_kick", 1.0),),
    "blk kick": (("blk_kick", 1.0),),
    "return touchdowns": (("def_st_td", 1.0),),
    "ret tds": (("def_st_td", 1.0),),
    "return yards": (("def_kr_yd", 1.0), ("def_pr_yd", 1.0)),
    "ret yds": (("def_kr_yd", 1.0), ("def_pr_yd", 1.0)),
    "points allowed": (("pts_allow", 1.0),),
    "pts allow": (("pts_allow", 1.0),),
    "defensive yards allowed": (("yds_allow", 1.0),),
    "yds allow": (("yds_allow", 1.0),),
}

_GROUPS: Mapping[str, Mapping[str, tuple[tuple[str, float], ...]]] = {
    "O": _OFFENSE,
    "K": _KICKER,
    "DT": _TEAM_DEFENSE,
}
"""Who scores it (Yahoo's ``position_type``) -> the categories read. A defensive player's
(``D``) are left out: pick advice has no use for them."""

FIELD_GOAL_BANDS: Mapping[str, tuple[int, float]] = {
    "0_19": (0, 19), "20_29": (20, 29), "30_39": (30, 39), "40_49": (40, 49),
    "50p": (50, math.inf),
}  # fmt: skip
FIELD_GOAL_NARROW: Mapping[str, tuple[int, float]] = {"50_59": (50, 59), "60p": (60, math.inf)}
"""Sleeper's two finer bands past 50 yards overlap its ``50p``: they are used only for a
Yahoo band that is exactly one of them."""
POINTS_ALLOWED_BANDS: Mapping[str, tuple[int, float]] = {
    "0": (0, 0), "1_6": (1, 6), "7_13": (7, 13), "14_20": (14, 20), "21_27": (21, 27),
    "28_34": (28, 34), "35p": (35, math.inf),
}  # fmt: skip
YARDS_ALLOWED_BANDS: Mapping[str, tuple[int, float]] = {
    "0_100": (0, 99), "100_199": (100, 199), "200_299": (200, 299), "300_349": (300, 349),
    "350_399": (350, 399), "400_449": (400, 449), "450_499": (450, 499),
    "500_549": (500, 549), "550p": (550, math.inf),
}  # fmt: skip
"""Sleeper's bands, as the first and last value each covers. ``0_100`` is under 100 yards."""

_RANGE = re.compile(r"(\d+)\s*(?:-|\u2013|to)\s*(\d+)")
_OPEN = re.compile(r"(\d+)\s*(?:\+|plus\b|or more\b)")
_BELOW = re.compile(r"(?:less than|under|fewer than)\s*(\d+)")
_ONE = re.compile(r"(?:allow|made|missed?)\s*(\d+)(?:\s*pts)?\s*$")


def _band(name: str) -> tuple[int, float] | None:
    """The numbers a band's name covers: ``Points Allowed 7-13`` -> (7, 13)."""
    if (m := _RANGE.search(name)) is not None:
        low, high = int(m.group(1)), int(m.group(2))
        return (low, high) if low <= high else None
    if (m := _OPEN.search(name)) is not None:
        return int(m.group(1)), math.inf
    if (m := _BELOW.search(name)) is not None:
        return 0, int(m.group(1)) - 1
    if (m := _ONE.search(name)) is not None:
        return int(m.group(1)), int(m.group(1))
    return None


def _covering(
    bands: Mapping[str, tuple[int, float]],
    span: tuple[int, float],
    exact: Mapping[str, tuple[int, float]] | None = None,
) -> list[str]:
    """The band keys that together cover exactly ``span``, or none if they can't."""
    for key, only in (exact or {}).items():
        if only == span:
            return [key]
    inside = sorted((b for b in bands.items() if span[0] <= b[1][0] and b[1][1] <= span[1]),
                    key=lambda b: b[1][0])  # fmt: skip
    if not inside or inside[0][1][0] != span[0] or inside[-1][1][1] != span[1]:
        return []
    for (_, before), (_, after) in pairwise(inside):
        if before[1] + 1 != after[0]:
            return []
    return [key for key, _ in inside]


def _banded(group: str, name: str) -> tuple[tuple[str, float], ...] | None:
    """A category named for a band of distance, points or yards: its Sleeper keys."""
    span = _band(name)
    if span is None:
        return None
    if group == "K" and ("field goal" in name or name.startswith("fg")):
        # Yahoo's short name for a missed kick is "FGM", as a made one is "FG".
        prefix = "fgmiss_" if "miss" in name or name.startswith("fgm") else "fgm_"
        return tuple(
            (prefix + key, 1.0) for key in _covering(FIELD_GOAL_BANDS, span, FIELD_GOAL_NARROW)
        )
    if group == "DT" and "pts allow" in name:
        return tuple(("pts_allow_" + key, 1.0) for key in _covering(POINTS_ALLOWED_BANDS, span))
    if group == "DT" and "yds allow" in name:
        return tuple(("yds_allow_" + key, 1.0) for key in _covering(YARDS_ALLOWED_BANDS, span))
    return None


BONUS_KEYS: Mapping[str, str] = {
    "pass_yd": "bonus_pass_yd_",
    "rush_yd": "bonus_rush_yd_",
    "rec_yd": "bonus_rec_yd_",
}
"""A yardage bonus is read only for these, at the targets Sleeper has a key for. Each
target is its own key, read as the ESPN adapter reads its own pair (ESPN's 300 and 400
bonus ids map to the two keys one for one): whether a 400-yard game earns both is
Sleeper's scoring rule, and a Yahoo league that adds them up reads the same. Nothing
shows yet whether Yahoo pays both (#1133)."""
BONUS_TARGETS = {"pass_yd": (300, 400), "rush_yd": (100, 200), "rec_yd": (100, 200)}


_WORDS: Mapping[str, str] = {
    "fumbles": "fum", "fumble": "fum", "fumb": "fum", "fum": "fum",
    "touchdowns": "td", "touchdown": "td", "tds": "td", "td": "td",
    "yards": "yds", "yard": "yds", "yds": "yds", "yd": "yds",
    "passing": "pass", "rushing": "rush", "receiving": "rec",
    "attempts": "att", "attempt": "att", "returns": "ret", "return": "ret",
    "allowed": "allow", "points": "pts", "point": "pts", "pt": "pts",
    "2-points": "2-pts", "2-point": "2-pts", "2-pt": "2-pts",
    "offensive": "off", "recovered": "recov", "interceptions": "int",
    "interception": "int", "goals": "goal", "kicks": "kick",
}  # fmt: skip
"""Yahoo words that mean the same thing, to one spelling (short or long, singular or
plural): names are compared after this, whichever way a league words them."""


def _norm(text: str | None) -> str:
    words = re.sub(r"\s+", " ", (text or "").strip().lower()).split(" ")
    return " ".join(_WORDS.get(word, word) for word in words if word)


@cache
def _table_of(group: str) -> Mapping[str, tuple[tuple[str, float], ...]] | None:
    """A group's categories with the names spelled as :func:`_norm` spells a league's."""
    table = _GROUPS.get(group)
    return None if table is None else {_norm(name): keys for name, keys in table.items()}


def _group(rule: YahooStatRule) -> str:
    return (rule.position_type or "O").strip().upper()


def _keys(rule: YahooStatRule) -> tuple[tuple[str, float], ...]:
    group = _group(rule)
    names = [n for n in (_norm(rule.name), _norm(rule.display_name)) if n]
    table = _table_of(group)
    if table is None:
        return ()
    for name in names:
        found = table.get(name) or _banded(group, name)
        if found:
            return found
    return ()


def map_scoring(rules: Sequence[YahooStatRule]) -> tuple[ScoringSettings, tuple[int, ...]]:
    """The league's scoring in Sleeper's stat keys, and the Yahoo stat ids that could not
    be translated (also kept in ``raw`` as ``yahoo_stat_<id>``, so that advice can say
    what it leaves out). A rule with no id is reported as ``-1``, ``-2``..."""
    raw: dict[str, float] = {}
    unread: dict[int, float] = {}
    for position, rule in enumerate(rules, start=1):
        ident = rule.stat_id if rule.stat_id is not None else -position
        points = rule.value
        keys = _keys(rule)
        if not keys:
            if points:
                unread[ident] = points
            continue
        for key, factor in keys:
            # One rule that covers several bands (``300-399``) pays each of them.
            raw[key] = raw.get(key, 0.0) + (points or 0.0) * factor
        for bonus in rule.bonuses:
            base = keys[0][0]
            target = None if bonus.target is None else round(bonus.target)
            if (
                base in BONUS_KEYS
                and bonus.points
                and target in BONUS_TARGETS[base]
                and bonus.target == target
            ):
                raw[f"{BONUS_KEYS[base]}{target}"] = bonus.points
            elif bonus.points:
                unread[ident] = bonus.points
    for ident, paid in unread.items():
        raw[f"{UNREAD_PREFIX}{ident}"] = paid
    raw = {key: round(value, 6) for key, value in raw.items()}
    scoring = ScoringSettings(
        raw=raw,
        points_per_reception=raw.get("rec", 0.0),
        passing_td_points=raw.get("pass_td", 4.0),
        te_reception_bonus=0.0,
        platform_label=None,
    )
    return scoring, tuple(sorted(unread))


# -------------------------------------------------------------------------- draft


def map_draft_type(league: YahooLeague) -> DraftType:
    """Only a snake draft in a room is followed. An auction is refused with a clear
    message (issue #1138), as is a draft with no room."""
    draft = league.draft
    kind = (draft.draft_type or "live").strip().lower()
    if draft.is_auction or kind == "auction":
        raise UnexpectedPayloadError(
            "this Yahoo league drafts by auction, which isn't followed yet"
        )
    if kind in ("offline", "autopick"):
        raise UnexpectedPayloadError(
            "this Yahoo league has no live draft room to follow (offline or autopick draft)"
        )
    if kind not in ("live", "snake", "standard"):
        raise UnexpectedPayloadError(f"unknown Yahoo draft type {kind[:20]!r}")
    return DraftType.SNAKE


def map_status(league: YahooLeague) -> DraftStatus:
    status = (league.draft.status or "").strip().lower()
    if status == "postdraft":
        return DraftStatus.COMPLETE
    if status == "drafting":
        return DraftStatus.DRAFTING
    return DraftStatus.PRE_DRAFT


def _slot_map(league: YahooLeague, ids: set[int]) -> dict[int, str]:
    """The columns Yahoo gave the teams, if it has set them all."""
    slots = {t.team_id: t.draft_position for t in league.teams if t.team_id in ids}
    positions = sorted(p for p in slots.values() if p is not None)
    if len(slots) == len(ids) and positions == list(range(1, len(ids) + 1)):
        return {p: str(t) for t, p in slots.items() if p is not None}
    return {}


def build_context(
    league: YahooLeague, *, draft_id: str, league_id: str, season: str
) -> tuple[DraftContext, tuple[int, ...]]:
    """The draft context for a Yahoo league, and the scoring stat ids that could not
    be translated. ``draft_id`` is the server's id for this followed draft."""
    draft_type = map_draft_type(league)
    teams = [t for t in league.teams if t.team_id is not None and t.team_id >= 1]
    ids = {t.team_id for t in teams if t.team_id is not None}
    if not ids:
        raise UnexpectedPayloadError("the Yahoo league lists no teams")
    if len(ids) != len(teams):
        raise UnexpectedPayloadError("the Yahoo league lists a team twice")
    roster = map_roster(league)
    rounds = roster.size
    if not 1 <= rounds <= MAX_ROUNDS:
        raise UnexpectedPayloadError(f"a Yahoo roster of {rounds} players can't be drafted")
    slot_map = _slot_map(league, ids)
    slot_of = {manager_id: slot for slot, manager_id in slot_map.items()}
    managers = tuple(
        Manager(
            platform_id=str(team.team_id),
            team_name=team.name,
            draft_slot=slot_of.get(str(team.team_id)),
        )
        for team in sorted(teams, key=lambda t: t.team_id or 0)
    )
    scoring, unmapped = map_scoring(league.scoring)
    started = league.draft.draft_time
    try:
        start_time = None if started is None else datetime.fromtimestamp(started, UTC)
    except (OverflowError, OSError, ValueError):
        start_time = None
    context = DraftContext(
        platform=Platform.YAHOO,
        draft_id=draft_id,
        league_id=league_id,
        league_name=league.name,
        season=season,
        league_kind=LeagueKind.KEEPER if (league.keeper_count or 0) > 0 else LeagueKind.REDRAFT,
        status=map_status(league),
        settings=DraftSettings(
            draft_type=draft_type,
            teams=len(teams),
            rounds=rounds,
            pick_timer_seconds=league.draft.pick_seconds,
            reversal_round=0,
        ),
        managers=managers,
        slot_to_manager_id=slot_map,
        roster=roster,
        scoring=scoring,
        start_time=start_time,
    )
    return context, unmapped


def context_for_order(context: DraftContext, owners: Sequence[int]) -> DraftContext | None:
    """``context`` as the room's own order says it is: ``owners`` is the team that owns
    every pick, in order (Yahoo's ``R`` frame). That settles how many teams and rounds
    there are (the league's settings count only teams that have joined), the columns
    (the first round's owners, when every team has a pick in it) and which picks were
    traded. ``None`` when it makes no draft."""
    total = len(owners)
    ids = list(dict.fromkeys(owners))
    teams = len(ids)
    if teams < 1 or total % teams or not 1 <= total // teams <= MAX_ROUNDS:
        log.warning("draft %s: the room's pick order makes no draft", context.draft_id)
        return None
    rounds = total // teams
    names = {m.platform_id: m for m in context.managers}
    managers = {
        str(i): names.get(str(i)) or Manager(platform_id=str(i), team_name=f"Team {i}") for i in ids
    }
    managers.update({key: m for key, m in names.items() if key not in managers})
    # In one order whichever frame came first, so the same draft is the same context.
    managers = dict(sorted(managers.items(), key=lambda item: int(item[0])))
    first = [str(i) for i in owners[:teams]]
    if len(set(first)) == teams:
        slot_map = dict(enumerate(first, start=1))
    else:  # a first-round pick was traded: only a column set before can be trusted
        known = dict(context.slot_to_manager_id)
        slot_map = known if set(known.values()) == {str(i) for i in ids} else {}
    try:
        base = context.model_copy(
            update={
                "settings": context.settings.model_copy(update={"teams": teams, "rounds": rounds}),
                "roster": context.roster.for_rounds(rounds),
                "managers": tuple(
                    m.model_copy(
                        update={
                            "draft_slot": next(
                                (s for s, o in slot_map.items() if o == m.platform_id), None
                            )
                        }
                    )
                    for m in managers.values()
                ),
                "slot_to_manager_id": slot_map,
                "traded_picks": (),
            }
        )
        if not slot_map:
            return base
        traded: dict[tuple[int, str], str] = {}
        for pick_no, owner in enumerate(owners, start=1):
            position = base.position_of(pick_no)
            original = slot_map[position.slot]
            if str(owner) != original:
                traded[(position.round, original)] = str(owner)
        return base.model_copy(
            update={
                "traded_picks": tuple(
                    TradedPick(round=rnd, original_manager_id=original, owner_manager_id=owner)
                    for (rnd, original), owner in sorted(traded.items())
                )
            }
        )
    except (ValueError, ValidationError):
        log.warning("draft %s: the room's pick order could not be used", context.draft_id)
        return None
