"""A Yahoo league as the season pages read one: in the shape of Sleeper's API.

The Waivers, Lineup, Trades, power, odds and look-back pages all read a league as Sleeper
sends it, and value players by Sleeper's projections in the league's own scoring. So a
Yahoo league is put into that shape here (league, rosters, users, matchups, transactions,
draft), its players as Sleeper ids, and the pages work on it unchanged. Pure functions:
the reading is in :mod:`ontheclock.adapters.yahoo.season_client`.

What Yahoo says that Sleeper's shape has no place for is left out, never bent to fit. **No
manager is named**: Yahoo sends nicknames, account ids and, to the league's own people,
email addresses; only team names are taken, and an account id is only ever used, hashed,
to tell the same manager in two seasons.

Read from Yahoo's documentation and other people's recorded answers. What only a real
football league can confirm is marked "to confirm" and listed in docs/YAHOO_SEASON.md.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.yahoo.answers import as_dict, as_dicts, flag, number, text, whole
from ontheclock.adapters.yahoo.mapping import LINEUP_SLOTS, RESERVE_SLOTS, map_scoring
from ontheclock.adapters.yahoo.schemas import YahooStatRule
from ontheclock.domain.enums import RosterSlot
from ontheclock.trades.deadline import end_of

ME = "me"
"""The signed-in person's user id in the league as put into Sleeper's shape."""
EMPTY = "0"
"""Sleeper's id for a starting spot with nobody in it."""
DEFENDERS = frozenset({"D", "DP"})
"""Yahoo's ``position_type`` of a defensive player (which of the two: to confirm)."""
LAST_WEEK = 18
FAAB_BUDGET = 100
"""Yahoo's usual FAAB budget. The settings don't say a league's own (to confirm); a team
holding more than this shows that it is larger."""
LEAGUE_KEY = re.compile(r"^(\d{1,4})\.l\.(\d{1,9})$")
LEAGUE_NUMBER = re.compile(r"^(\d{1,4}?)(\d{9})$")
_PREVIOUS = re.compile(r"^(\d{1,4})_(\d{1,9})$")
MAX_NAME = 60

Hasher = Callable[[str], str]
Resolve = Callable[[Mapping[str, Any]], str]
"""A Yahoo player -> his id on our pages (a Sleeper id, or ``yahoo:<id>``)."""


# ------------------------------------------------------------------------------ keys


def league_number(key: str | None) -> str | None:
    """A Yahoo league key as the pages' league id, all digits as Sleeper's are:
    ``461.l.6288`` (game 461 is one NFL season) is ``461000006288``."""
    found = LEAGUE_KEY.fullmatch(key or "")
    return None if found is None else f"{int(found[1])}{int(found[2]):09d}"


def league_key(league_id: str) -> str | None:
    """The Yahoo key of a league id made by :func:`league_number`."""
    found = LEAGUE_NUMBER.fullmatch(league_id)
    return None if found is None or int(found[2]) == 0 else f"{found[1]}.l.{int(found[2])}"


def team_number(node: Mapping[str, Any], key: str = "team_key") -> int | None:
    """A team's number in its league, from its key (``461.l.6288.t.4``)."""
    found = re.search(r"\.t\.(\d{1,4})$", text(node, key) or "")
    return int(found[1]) if found and int(found[1]) >= 1 else None


# ------------------------------------------------------------------------------ weeks


@dataclass(frozen=True)
class Calendar:
    """Which of the league's weeks a day is in. Yahoo's weeks run Tuesday to Monday; the
    first starts early, on the day of the season's first game."""

    first_day: date
    first_week: int

    @classmethod
    def of(cls, league: Mapping[str, Any]) -> Calendar | None:
        try:
            start = date.fromisoformat(text(league, "start_date") or "")
        except ValueError:
            return None
        return cls(start, whole(league, "start_week") or 1)

    def week_of(self, day: date) -> int:
        """The week ``day`` is in; days before the season count as its first week."""
        tuesday = self.first_day - timedelta(days=(self.first_day.weekday() - 1) % 7)
        return self.first_week + max(0, (day - tuesday).days // 7)


# ----------------------------------------------------------------------------- league


def status_of(league: Mapping[str, Any]) -> str:
    if flag(league, "is_finished"):
        return "complete"
    status = (text(league, "draft_status") or "").lower()
    return {"predraft": "pre_draft", "drafting": "drafting"}.get(status, "in_season")


def slots_of(settings: Mapping[str, Any]) -> tuple[list[tuple[str, str]], int]:
    """The roster spots in Yahoo's order as ``(Yahoo's label, Sleeper's name)``, and how
    many injured reserve spots there are. A label we don't know is a bench spot."""
    slots: list[tuple[str, str]] = []
    reserve = 0
    for entry in as_dicts(settings.get("roster_positions")):
        label = (text(entry, "position") or "").upper()
        count = whole(entry, "count") or 0
        if not label or not 0 < count <= 60:
            continue
        if label in RESERVE_SLOTS:
            reserve += count
        else:
            slots += [(label, LINEUP_SLOTS.get(label, RosterSlot.BENCH).value)] * count
    if not slots:
        raise UnexpectedPayloadError("the Yahoo league has no roster spots")
    return slots, reserve


def _rules(settings: Mapping[str, Any]) -> list[YahooStatRule]:
    """Yahoo's scoring: its list of categories joined with what each is worth."""
    worth = {
        whole(entry, "stat_id"): entry
        for entry in as_dicts(as_dict(settings.get("stat_modifiers")).get("stats"))
    }
    rules = []
    for stat in as_dicts(as_dict(settings.get("stat_categories")).get("stats")):
        stat_id = whole(stat, "stat_id")
        paid = worth.get(stat_id)
        if stat_id is None or paid is None:
            continue
        kinds = as_dicts(stat.get("stat_position_types"))
        try:
            rules.append(
                YahooStatRule.model_validate(
                    {
                        "stat_id": stat_id,
                        "name": text(stat, "name"),
                        "display_name": text(stat, "display_name"),
                        "position_type": text(kinds[0] if kinds else stat, "position_type"),
                        "value": number(paid, "value"),
                        "bonuses": [
                            {"target": b.get("target"), "points": b.get("points")}
                            for b in as_dicts(paid.get("bonuses"))
                        ],
                    }
                )
            )
        except ValidationError:
            continue
    return rules


def scoring_of(settings: Mapping[str, Any]) -> tuple[dict[str, float], tuple[int, ...]]:
    """The scoring in Sleeper's stat keys, and the Yahoo rules no key can say. A defensive
    player's rules are not among those: the pages say on their own that they leave
    defensive players out."""
    rules = _rules(settings)
    scoring, unread = map_scoring(rules)
    defenders = {r.stat_id for r in rules if (r.position_type or "").upper() in DEFENDERS}
    return dict(scoring.raw), tuple(stat for stat in unread if stat not in defenders)


def _playoffs(settings: Mapping[str, Any]) -> dict[str, int]:
    if not flag(settings, "uses_playoff"):
        return {"playoff_week_start": 0}
    out = {
        # 1: a final of two weeks (to confirm: Yahoo may mean every round).
        "playoff_round_type": int(flag(settings, "has_multiweek_championship")),
        "playoff_seed_type": int(flag(settings, "uses_playoff_reseeding")),
    }
    for ours, theirs in (
        ("playoff_week_start", "playoff_start_week"),
        ("playoff_teams", "num_playoff_teams"),
    ):
        found = whole(settings, theirs)
        if found is not None:
            out[ours] = found
    return out


def _deadline(settings: Mapping[str, Any]) -> dict[str, float]:
    """Yahoo names the day trades close. Sleeper's ``trade_deadline`` is a whole week, which
    could be days too late, so the day goes beside it."""
    try:
        return end_of(date.fromisoformat(text(settings, "trade_end_date") or ""))
    except ValueError:
        return {}


def league_of(league: Mapping[str, Any], teams: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The league as ``/league/{id}``. ``league`` carries its ``settings``; ``teams`` is
    only looked at for FAAB money."""
    league_id = league_number(text(league, "league_key"))
    settings = as_dict(league.get("settings"))
    if league_id is None or not settings:
        raise UnexpectedPayloadError("the Yahoo league has no key or settings")
    slots, reserve = slots_of(settings)
    scoring, unread = scoring_of(settings)
    before = _PREVIOUS.fullmatch(text(league, "renew") or "")
    faab = flag(settings, "uses_faab")
    return {
        "league_id": league_id,
        "name": (text(league, "name") or "Yahoo league")[:MAX_NAME],
        "season": text(league, "season"),
        "status": status_of(league),
        "sport": "nfl",
        "total_rosters": whole(league, "num_teams") or len(teams),
        "previous_league_id": league_number(f"{before[1]}.l.{before[2]}") if before else None,
        "roster_positions": [ours for _, ours in slots],
        "scoring_settings": scoring,
        "scoring_not_read": list(unread),
        "settings": {
            "type": 0,
            "best_ball": 0,
            "num_teams": whole(league, "num_teams") or len(teams),
            "start_week": whole(league, "start_week") or 1,
            "last_scored_leg": _last_scored(league),
            "reserve_slots": reserve,
            # Yahoo's football IR takes players who are out, on IR, PUP or NFI; not
            # doubtful, suspended or inactive ones (help.yahoo.com, SLN6863).
            "reserve_allow_out": 1,
            "reserve_allow_doubtful": 0,
            "reserve_allow_sus": 0,
            "reserve_allow_na": 0,
            # 2 is FAAB; 0 an order that sends the winner of a claim to the back.
            "waiver_type": 2 if faab else 0,
            **({"waiver_budget": _budget(teams)} if faab else {}),
            **_playoffs(settings),
            **_deadline(settings),
        },
    }


def _last_scored(league: Mapping[str, Any]) -> int:
    current = whole(league, "current_week") or 1
    return current if flag(league, "is_finished") else max(0, current - 1)


def _budget(teams: Iterable[Mapping[str, Any]]) -> int:
    left = [number(team, "faab_balance") or 0 for team in teams]
    return max(FAAB_BUDGET, math.ceil(max(left, default=0)))


# ------------------------------------------------------------------------------ teams


def owner_of(team: Mapping[str, Any], hasher: Hasher) -> str:
    """Who has the team: :data:`ME`, or something that only says whether two teams have
    the same manager. Nothing in it can be turned back into an account."""
    managers = as_dicts(team.get("managers"))
    if flag(team, "is_owned_by_current_login") or any(
        flag(m, "is_current_login") for m in managers
    ):
        return ME
    guid = next((g for m in managers if (g := text(m, "guid")) and g.strip("-")), None)
    if guid:
        return hasher(guid)
    # Hidden at Yahoo: nobody but this league's team itself, so that two seasons' hidden
    # managers of the same team number are never taken for one person.
    return f"team:{text(team, 'team_key') or team_number(team)}"


def my_team_name(teams: Iterable[Mapping[str, Any]]) -> str | None:
    """What the reader called their team; ``None``: no team of theirs, or one with no name."""
    for team in teams:
        managers = as_dicts(team.get("managers"))
        if flag(team, "is_owned_by_current_login") or any(
            flag(m, "is_current_login") for m in managers
        ):
            return (text(team, "name") or "")[:MAX_NAME] or None
    return None


def users_of(teams: Iterable[Mapping[str, Any]], hasher: Hasher) -> list[dict[str, Any]]:
    """The league's teams as ``/league/{id}/users``: only the teams' names."""
    return [
        {
            "user_id": owner_of(team, hasher),
            "metadata": {"team_name": (text(team, "name") or "")[:MAX_NAME]},
        }
        for team in teams
    ]


def spot_of(player: Mapping[str, Any]) -> str:
    """Where the player is on the roster that week, by Yahoo's label."""
    return (text(as_dict(player.get("selected_position")), "position") or "BN").upper()


def _lineup(
    players: Sequence[Mapping[str, Any]], slots: Sequence[tuple[str, str]], resolve: Resolve
) -> tuple[list[str], list[str], list[str]]:
    """``(everyone, starters in the order of the roster spots, reserve)``."""
    at: dict[str, list[str]] = defaultdict(list)
    everyone = []
    for player in players:
        found = resolve(player)
        everyone.append(found)
        at[spot_of(player)].append(found)
    starters = [
        at[label].pop(0) if at[label] else EMPTY
        for label, ours in slots
        if ours != RosterSlot.BENCH.value
    ]
    reserve = [p for label in sorted(RESERVE_SLOTS) for p in at[label]]
    return everyone, starters, reserve


def players_of(team: Mapping[str, Any]) -> list[dict[str, Any]]:
    return as_dicts(as_dict(team.get("roster")).get("players"))


def rosters_of(
    teams: Sequence[Mapping[str, Any]],
    standings: Sequence[Mapping[str, Any]],
    slots: Sequence[tuple[str, str]],
    budget: int | None,
    resolve: Resolve,
    hasher: Hasher,
) -> list[dict[str, Any]]:
    """The league's teams as ``/league/{id}/rosters``. ``teams`` carry their rosters,
    ``standings`` the same teams' records."""
    records = {team_number(team): team for team in standings}
    out = []
    for team in teams:
        number_ = team_number(team)
        if number_ is None:
            continue
        everyone, starters, reserve = _lineup(players_of(team), slots, resolve)
        known = records.get(number_, team)
        out.append(
            {
                "roster_id": number_,
                "owner_id": owner_of(team, hasher),
                "co_owners": None,
                "players": everyone,
                "starters": starters,
                "reserve": reserve or None,
                "settings": _record(known) | _claims({**known, **team}, budget),
            }
        )
    return sorted(out, key=lambda r: r["roster_id"])


def _record(team: Mapping[str, Any]) -> dict[str, int]:
    standing = as_dict(team.get("team_standings"))
    totals = as_dict(standing.get("outcome_totals"))
    out = {name: whole(totals, name) or 0 for name in ("wins", "losses", "ties")}
    for ours, theirs in (("fpts", "points_for"), ("fpts_against", "points_against")):
        cents = round((number(standing, theirs) or 0.0) * 100)
        out[ours], out[f"{ours}_decimal"] = divmod(cents, 100)
    return out


def _claims(team: Mapping[str, Any], budget: int | None) -> dict[str, int]:
    out = {}
    if (place := whole(team, "waiver_priority")) is not None:
        out["waiver_position"] = place
    left = number(team, "faab_balance")
    if budget is not None and left is not None:
        out["waiver_budget_used"] = max(0, budget - int(left))
    return out


# --------------------------------------------------------------------------- matchups


def _week_off_points(team: Mapping[str, Any], slots: Sequence[tuple[str, str]]) -> float:
    """Yahoo's total for the team where the roster carries one, else what the players in
    the starting spots scored."""
    said = number(as_dict(team.get("team_points")), "total")
    if said is not None:
        return said
    starting = {label for label, ours in slots if ours != RosterSlot.BENCH.value}
    total = sum(
        number(as_dict(p.get("player_points")), "total") or 0.0
        for p in players_of(team)
        if spot_of(p) in starting
    )
    return round(total, 2)


def idle_of(
    teams: Sequence[Mapping[str, Any]],
    playing: Sequence[Mapping[str, Any]],
    slots: Sequence[tuple[str, str]],
) -> list[dict[str, Any]]:
    """The teams that are not among ``playing`` (a week off in the playoffs), with their
    points: the scoreboard says nothing of them. ``teams``: that week's rosters
    with what each player scored."""
    seen = {entry["roster_id"] for entry in playing}
    return [
        {"roster_id": number_, "matchup_id": None, "points": _week_off_points(team, slots)}
        for team in teams
        if (number_ := team_number(team)) is not None and number_ not in seen
    ]


def matchups_of(
    games: Sequence[Mapping[str, Any]],
    teams: Sequence[Mapping[str, Any]] | None,
    slots: Sequence[tuple[str, str]],
    resolve: Resolve,
) -> list[dict[str, Any]]:
    """A week as ``/league/{id}/matchups/{week}``. ``games``: the scoreboard's matchups;
    ``teams``: that week's rosters with what each player scored, or ``None`` when only the
    teams' points are wanted."""
    lineups = {team_number(team): team for team in teams or ()}
    out: list[dict[str, Any]] = []
    seen: set[int] = set()

    def add(team: Mapping[str, Any], game: int | None) -> None:
        number_ = team_number(team)
        if number_ is None or number_ in seen:
            return
        seen.add(number_)
        entry: dict[str, Any] = {
            "roster_id": number_,
            "matchup_id": game,
            "points": number(as_dict(team.get("team_points")), "total") or 0.0,
        }
        if number_ in lineups:
            players = players_of(lineups[number_])
            everyone, starters, _ = _lineup(players, slots, resolve)
            entry |= {
                "players": everyone,
                "starters": starters,
                "players_points": {
                    resolve(p): number(as_dict(p.get("player_points")), "total") or 0.0
                    for p in players
                },
            }
        out.append(entry)

    for index, game in enumerate(games, start=1):
        for team in as_dicts(game.get("teams")):
            add(team, index)
    off = {e["roster_id"]: e["points"] for e in idle_of(teams or (), out, slots)}
    for idle in teams or ():
        add(idle, None)  # no game: a week off in the playoffs
    for entry in out:
        entry["points"] = off.get(entry["roster_id"], entry["points"])
    return sorted(out, key=lambda e: e["roster_id"])


# ----------------------------------------------------------------------- transactions


def transactions_of(
    items: Iterable[Mapping[str, Any]], calendar: Calendar, resolve: Resolve
) -> dict[int, list[dict[str, Any]]]:
    """The league's finished moves as ``/league/{id}/transactions/{week}``, by week."""
    weeks: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        made = _transaction(item, resolve)
        if made is None:
            continue
        at = datetime.fromtimestamp(made["created"] / 1000, UTC) - timedelta(hours=8)
        made["leg"] = calendar.week_of(at.date())
        weeks[made["leg"]].append(made)
    return dict(weeks)


def _transaction(item: Mapping[str, Any], resolve: Resolve) -> dict[str, Any] | None:
    at = whole(item, "timestamp")
    kind = (text(item, "type") or "").lower()
    if at is None or not 0 < at < 32_503_680_000:
        return None
    if kind not in ("add", "drop", "add/drop", "trade"):
        return None  # a commissioner's change of rules, or a trade not agreed yet
    if (text(item, "status") or "successful").lower() != "successful":
        return None
    adds: dict[str, int] = {}
    drops: dict[str, int] = {}
    from_waivers = False
    for player in as_dicts(item.get("players")):
        move = as_dict(player.get("transaction_data"))
        who = resolve(player)
        to, gone = team_number(move, "destination_team_key"), team_number(move, "source_team_key")
        if to is not None:
            adds[who] = to
        if gone is not None:
            drops[who] = gone
        from_waivers = from_waivers or (text(move, "source_type") or "").lower() == "waivers"
    if not adds and not drops:
        return None
    bid = whole(item, "faab_bid")
    ours = "trade" if kind == "trade" else "waiver" if from_waivers else "free_agent"
    return {
        "transaction_id": text(item, "transaction_id"),
        "type": ours,
        "status": "complete",
        "roster_ids": sorted({*adds.values(), *drops.values()}),
        "adds": adds or None,
        "drops": drops or None,
        "created": at * 1000,
        "status_updated": at * 1000,
        **({"settings": {"waiver_bid": bid}} if ours == "waiver" and bid is not None else {}),
    }


# ------------------------------------------------------------------------------ draft


def draft_of(league: Mapping[str, Any], draft_id: str, rounds: int) -> dict[str, Any]:
    settings = as_dict(league.get("settings"))
    auction = flag(settings, "is_auction_draft")
    started = whole(settings, "draft_time")
    return {
        "draft_id": draft_id,
        "type": "auction" if auction else "snake",
        "status": "complete",
        "season": text(league, "season"),
        "sport": "nfl",
        "start_time": None if started is None else started * 1000,
        "settings": {"teams": whole(league, "num_teams"), "rounds": rounds},
    }


def seats_of(results: Iterable[Mapping[str, Any]], count: int) -> dict[int, int]:
    """Each team's place in the draft order (``team number -> 1, 2...``), by who picked
    first: Yahoo's results say only which team made each pick. A team that never picked
    comes last."""
    made = sorted(results, key=lambda r: whole(r, "pick") or 0)
    seen = dict.fromkeys(t for r in made if (t := team_number(r)) is not None)
    everyone = dict.fromkeys((*seen, *range(1, count + 1)))
    return {team: seat for seat, team in enumerate(everyone, start=1)}


def order_of(
    seats: Mapping[int, int], teams: Iterable[Mapping[str, Any]], hasher: Hasher
) -> dict[str, dict[str, int]]:
    """Who sat where, as Sleeper's draft says it."""
    return {
        "draft_order": {
            owner_of(team, hasher): seats[number_]
            for team in teams
            if (number_ := team_number(team)) is not None and number_ in seats
        },
        "slot_to_roster_id": {str(seat): team for team, seat in seats.items()},
    }


def draft_ahead_of(
    league: Mapping[str, Any], teams: Sequence[Mapping[str, Any]], league_id: str, hasher: Hasher
) -> dict[str, Any]:
    """The league's draft as the prep pages need it: when, which kind, and :data:`ME`'s
    spot where Yahoo says it (it gives none before the order is set)."""
    settings = as_dict(league.get("settings"))
    slots, _ = slots_of(settings)
    draft = draft_of(league, league_id, len(slots))
    spot = next(
        (
            whole(team, "draft_position")
            for team in teams
            if owner_of(team, hasher) == ME and whole(team, "draft_position")
        ),
        None,
    )
    return {**draft, "status": status_of(league), "draft_order": {ME: spot} if spot else None}


def picks_of(
    results: Iterable[Mapping[str, Any]], resolve: Resolve, *, auction: bool
) -> list[dict[str, Any]]:
    out = []
    for made in results:
        pick, round_, team = whole(made, "pick"), whole(made, "round"), team_number(made)
        if not pick or not round_ or text(made, "player_key") is None:
            continue
        entry: dict[str, Any] = {
            "pick_no": pick,
            "round": round_,
            "roster_id": team,
            "player_id": resolve(made),
        }
        cost = whole(made, "cost")
        if auction and cost is not None:
            entry["metadata"] = {"amount": cost}
        out.append(entry)
    return out
