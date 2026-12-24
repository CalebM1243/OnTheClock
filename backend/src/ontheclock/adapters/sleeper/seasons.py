"""Turn a finished Sleeper league season into the platform-free :class:`LeagueSeason`.

Works on raw JSON (``dict``/``list``), read leniently: an entry we can't read is left
out and counted, never allowed to stop the season. What Sleeper sends:

* ``/league/<id>``: ``settings`` (``waiver_type`` 0 rolling, 1 reverse standings,
  2 FAAB; ``waiver_budget``; ``playoff_week_start``; ``last_scored_leg``; ``type``
  0 redraft, 1 keeper, 2 dynasty, 3 guillotine; ``best_ball``), ``roster_positions``,
  ``scoring_settings``, ``previous_league_id``, ``draft_id``.
* ``/league/<id>/rosters``: ``roster_id``, ``owner_id``, ``co_owners``, ``players``,
  ``settings`` (``wins``, ``losses``, ``ties``, ``fpts`` + ``fpts_decimal``,
  ``waiver_budget_used``, ``waiver_position``).
* ``/league/<id>/matchups/<week>``: per team ``roster_id``, ``matchup_id``,
  ``points``, ``starters``, ``players``, ``players_points``.
* ``/league/<id>/transactions/<week>``: ``type``, ``status``, ``leg``,
  ``roster_ids``, ``adds``/``drops`` (player id -> roster id), ``settings.waiver_bid``
  and ``settings.seq``, ``created`` and ``status_updated`` (epoch ms),
  ``waiver_budget`` (FAAB sent in trades), ``draft_picks``. ``creator``,
  ``consenter_ids`` and ``metadata.notes`` are never read.

Only the hasher ever sees an account or league id.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from ontheclock.inseason.seasons import (
    MAX_WEEK,
    BudgetMove,
    DraftPickRecord,
    DraftRecord,
    LeagueKindCode,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Transaction,
    TransactionStatus,
    TransactionType,
    Week,
    finite_numbers,
    to_minute,
)

log = logging.getLogger(__name__)

Hasher = Callable[[str | None], str | None]
Json = Any

GUILLOTINE_TYPE = 3
"""Sleeper's "Chopped" league type (checked on one real 2026 league)."""
KIND_CODES = {
    0: LeagueKindCode.REDRAFT,
    1: LeagueKindCode.KEEPER,
    2: LeagueKindCode.DYNASTY,
    GUILLOTINE_TYPE: LeagueKindCode.GUILLOTINE,
}
TRANSACTION_TYPES = {t.value: t for t in TransactionType}
TRANSACTION_STATUSES = {s.value: s for s in TransactionStatus}
MAX_DIGITS = 18
"""Longest number read from text: more than any count or amount Sleeper
sends, and far under the 4,300 digits int() refuses."""


class SeasonProblems(Counter[str]):
    """What was left out while reading a season, by kind (no values from the payload)."""


def obj(value: Json) -> dict[str, Any]:
    """``value`` if it is a JSON object, else an empty one."""
    return value if isinstance(value, dict) else {}


def _list(value: Json) -> list[Any]:
    """``value`` if it is a JSON array, else an empty one."""
    return value if isinstance(value, list) else []


def _int(value: Json) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        digits = text.removeprefix("-")
        # Decimal digits only (int() refuses "²"), one sign at most, and no longer
        # than any count Sleeper sends (int() refuses past 4,300 digits).
        if digits.isdecimal() and len(digits) <= MAX_DIGITS:
            return int(text)
    return None


to_int = _int
"""The same lenient whole number, for the guillotine reader."""


def _float(value: Json) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:  # an integer too big for a float
        return None
    return number if math.isfinite(number) else None


def _id(value: Json) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _league_id(value: Json) -> str | None:
    """Sleeper writes "no league" as ``"0"``."""
    league_id = _id(value)
    return None if league_id in (None, "0") else league_id


def _ids(values: Json) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    return tuple(i for i in (_id(v) for v in values) if i is not None)


def _player_map(raw: Json) -> dict[str, int]:
    """``{"4046": 3}`` (player -> roster), entries we can't read left out."""
    if not isinstance(raw, dict):
        return {}
    mapped: dict[str, int] = {}
    for player, roster in raw.items():
        pid, rid = _id(player), _int(roster)
        if pid is not None and rid is not None and rid >= 1:
            mapped[pid] = rid
    return mapped


_shape_logged = False
MAX_SHAPE_KEYS = 100


def log_guillotine_shape(league: Mapping[str, Json], rosters: object) -> None:
    """Once per process: the names and types (no values, no ids) of a type 3 league's
    settings, so the first real one settles which fields exist."""
    global _shape_logged
    if _shape_logged:
        return
    _shape_logged = True

    def shape(raw: Json) -> str:
        items = sorted(obj(raw).items())[:MAX_SHAPE_KEYS]
        return ", ".join(f"{str(k)[:40]}:{type(v).__name__}" for k, v in items) or "none"

    merged: dict[str, Json] = {}
    for roster in _list(rosters):
        merged.update(obj(obj(roster).get("settings")))
    log.info(
        "first Sleeper guillotine league read. league settings: %s. roster settings: %s",
        shape(league.get("settings")),
        shape(merged),
    )


def league_kind(league: Mapping[str, Json]) -> LeagueKindCode | None:
    settings = league.get("settings")
    code = _int(settings.get("type")) if isinstance(settings, dict) else None
    return KIND_CODES.get(code if code is not None else 0)


def last_week(league: Mapping[str, Json], *, max_week: int) -> int:
    """The last week worth reading: the last one scored, else the regular season and
    playoffs as the settings put them, else ``max_week``."""
    settings = league.get("settings")
    if not isinstance(settings, dict):
        return max_week
    scored = _int(settings.get("last_scored_leg"))
    if scored is not None and 1 <= scored <= max_week:
        return scored
    return max_week


def finished_week(league: Mapping[str, Json], state: Mapping[str, Json], *, max_week: int) -> int:
    """The last week of the league that is over: 0 when none is.

    :func:`last_week` alone counts weeks nobody has played (18 for a league that has not
    scored a week, and the running week itself). With Sleeper's NFL state (``season``,
    ``season_type``, ``week``) this cuts it to what a look-back page may grade:

    * the state is in the league's season and ``pre``: 0;
    * ``regular``: up to the week before the running one (its games are not all played);
    * ``post``/``off`` or anything else: :func:`last_week` as it is;
    * the state is in a later season: :func:`last_week`; in an earlier one: 0.

    A season or ``week`` that isn't a whole number keeps :func:`last_week`.
    """
    upto = last_week(league, max_week=max_week)
    league_season, state_season = _int(league.get("season")), _int(state.get("season"))
    if league_season is None or state_season is None:
        return upto
    if state_season > league_season:
        return upto
    if state_season < league_season:
        return 0
    kind = state.get("season_type")
    if kind == "pre":
        return 0
    week = state.get("week")
    if kind == "regular" and isinstance(week, int) and not isinstance(week, bool):
        return min(upto, max(week - 1, 0))
    return upto


# ------------------------------------------------------------------- pieces


def transaction_from(raw: Json, problems: SeasonProblems) -> Transaction | None:
    if not isinstance(raw, dict):
        problems["transaction not an object"] += 1
        return None
    kind = TRANSACTION_TYPES.get(str(raw.get("type")))
    status = TRANSACTION_STATUSES.get(str(raw.get("status")))
    if kind is None or status is None:
        # "pending" claims and unknown kinds: nothing happened (yet) in the league.
        problems[f"transaction {'type' if kind is None else 'status'} not used"] += 1
        return None
    settings = obj(raw.get("settings"))
    moves = []
    for move in _list(raw.get("waiver_budget")):
        if isinstance(move, dict):
            sender, receiver, amount = (
                _int(move.get("sender")),
                _int(move.get("receiver")),
                _int(move.get("amount")),
            )
            if sender and receiver and amount is not None and amount >= 0:
                moves.append(BudgetMove(sender=sender, receiver=receiver, amount=amount))
    bid = _int(settings.get("waiver_bid"))
    picks = raw.get("draft_picks")
    try:
        return Transaction(
            type=kind,
            status=status,
            week=max(0, _int(raw.get("leg")) or 0),
            roster_ids=tuple(r for r in (_int(x) for x in _list(raw.get("roster_ids"))) if r),
            adds=_player_map(raw.get("adds")),
            drops=_player_map(raw.get("drops")),
            bid=bid if bid is not None and bid >= 0 else None,
            priority=_int(settings.get("seq")),
            created_min=to_minute(raw.get("created")),
            processed_min=to_minute(raw.get("status_updated")),
            budget_moves=tuple(moves),
            traded_draft_picks=len(picks) if isinstance(picks, list) else 0,
        )
    except ValidationError:
        problems["transaction out of range"] += 1
        return None


def team_week_from(raw: Json, problems: SeasonProblems) -> TeamWeek | None:
    if not isinstance(raw, dict) or not (rid := _int(raw.get("roster_id"))) or rid < 1:
        problems["matchup entry unreadable"] += 1
        return None
    points_raw = raw.get("players_points")
    player_points = {}
    if isinstance(points_raw, dict):
        for player, pts in points_raw.items():
            pid, value = _id(player), _float(pts)
            if pid is not None and value is not None:
                player_points[pid] = value
    return TeamWeek(
        roster_id=rid,
        matchup_id=_int(raw.get("matchup_id")),
        points=_float(raw.get("points")),
        starters=_ids(raw.get("starters")),
        players=_ids(raw.get("players")),
        player_points=player_points,
    )


def _points(settings: Mapping[str, Any], name: str) -> float | None:
    """Sleeper splits a total into whole points and hundredths."""
    whole = _int(settings.get(name))
    return None if whole is None else whole + (_int(settings.get(f"{name}_decimal")) or 0) / 100


def team_from(raw: Json, hasher: Hasher, problems: SeasonProblems) -> TeamRecord | None:
    if not isinstance(raw, dict) or not (rid := _int(raw.get("roster_id"))) or rid < 1:
        problems["roster unreadable"] += 1
        return None
    settings = obj(raw.get("settings"))
    co_owners = tuple(h for h in (hasher(o) for o in _ids(raw.get("co_owners"))) if h)
    return TeamRecord(
        roster_id=rid,
        owner_hash=hasher(_id(raw.get("owner_id"))),
        co_owner_hashes=co_owners,
        final_players=_ids(raw.get("players")),
        wins=_int(settings.get("wins")),
        losses=_int(settings.get("losses")),
        ties=_int(settings.get("ties")),
        points_for=_points(settings, "fpts"),
        points_against=_points(settings, "fpts_against"),
        waiver_budget_used=_int(settings.get("waiver_budget_used")),
        waiver_position=_int(settings.get("waiver_position")),
    )


def _chopped_weeks(rosters: Sequence[Json]) -> dict[int, int]:
    weeks = {}
    for raw in rosters:
        roster = obj(raw)
        rid, week = (
            _int(roster.get("roster_id")),
            _int(obj(roster.get("settings")).get("eliminated")),
        )
        if rid is not None and week is not None and 1 <= week <= MAX_WEEK:
            weeks[rid] = week
    return weeks


def draft_from(draft: Json, picks: Json, problems: SeasonProblems) -> DraftRecord | None:
    if not isinstance(draft, dict) or not isinstance(picks, list):
        return None
    settings = obj(draft.get("settings"))
    rounds = _int(settings.get("rounds"))
    kind = draft.get("type")
    if draft.get("status") != "complete" or not rounds or not isinstance(kind, str):
        problems["draft not complete"] += 1
        return None
    records = []
    for pick in picks:
        if not isinstance(pick, dict):
            continue
        pick_no, rnd, pid = (
            _int(pick.get("pick_no")),
            _int(pick.get("round")),
            _id(pick.get("player_id")),
        )
        if not pick_no or not rnd or pid is None or pick_no < 1 or rnd < 1:
            problems["draft pick unreadable"] += 1
            continue
        meta = obj(pick.get("metadata"))
        records.append(
            DraftPickRecord(
                pick_no=pick_no,
                round=rnd,
                roster_id=_int(pick.get("roster_id")),
                player_id=pid,
                amount=_int(meta.get("amount")) if kind == "auction" else None,
                is_keeper=bool(pick.get("is_keeper")),
            )
        )
    records.sort(key=lambda p: p.pick_no)
    start = to_minute(draft.get("start_time"))
    if start is None:
        start = to_minute(draft.get("created"))
    return DraftRecord(type=kind, rounds=rounds, picks=tuple(records), start_min=start)


def week_from(number: int, matchups: Json, transactions: Json, problems: SeasonProblems) -> Week:
    teams = [t for t in (team_week_from(m, problems) for m in matchups or []) if t]
    seen: set[int] = set()
    unique = []
    for team in teams:
        if team.roster_id in seen:
            problems["matchup entry repeated"] += 1
            continue
        seen.add(team.roster_id)
        unique.append(team)
    moves = [t for t in (transaction_from(x, problems) for x in transactions or []) if t]
    moves.sort(key=lambda t: (t.processed_min or 0, t.created_min or 0))
    return Week(
        week=number,
        teams=tuple(sorted(unique, key=lambda t: t.roster_id)),
        transactions=tuple(moves),
    )


# -------------------------------------------------------------------- whole


def to_league_season(
    league: Mapping[str, Json],
    rosters: Sequence[Json],
    weeks: Mapping[int, tuple[Json, Json]],
    *,
    hasher: Hasher,
    draft: Json = None,
    picks: Json = None,
    problems: SeasonProblems | None = None,
) -> LeagueSeason:
    """``weeks``: week number -> (matchups payload, transactions payload).

    Raises :class:`ValueError` when the league itself can't be used (no id, season or
    known kind, or a team count out of range)."""
    problems = problems if problems is not None else SeasonProblems()
    league_hash = hasher(_league_id(league.get("league_id")))
    season = league.get("season")
    kind = league_kind(league)
    if league_hash is None or not isinstance(season, str) or kind is None:
        raise ValueError("league has no id, season or known kind")
    settings = finite_numbers(league.get("settings"))
    teams = [t for t in (team_from(r, hasher, problems) for r in rosters) if t]
    if kind is LeagueKindCode.GUILLOTINE:
        chopped = _chopped_weeks(rosters)
        teams = [t.model_copy(update={"eliminated_week": chopped.get(t.roster_id)}) for t in teams]
    count = _int(league.get("total_rosters")) or int(settings.get("num_teams", 0)) or len(teams)
    positions = league.get("roster_positions")
    return LeagueSeason(
        league_hash=league_hash,
        previous_league_hash=hasher(_league_id(league.get("previous_league_id"))),
        season=season,
        kind=kind,
        teams=count,
        best_ball=bool(settings.get("best_ball")),
        roster_positions=tuple(p for p in positions if isinstance(p, str))
        if isinstance(positions, list)
        else (),
        scoring=finite_numbers(league.get("scoring_settings")),
        settings=settings,
        draft=draft_from(draft, picks, problems),
        rosters=tuple(sorted(teams, key=lambda t: t.roster_id)),
        weeks=tuple(
            week_from(n, matchups, moves, problems)
            for n, (matchups, moves) in sorted(weeks.items())
        ),
    )
