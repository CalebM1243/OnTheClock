"""Analyze one proposed trade between two teams of a league (docs/TRADES.md)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from ontheclock.trades.engine import Profile, Valuer
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.odds import SIMS, Odds, odds_available, simulate_odds

MAX_TRADE_PLAYERS = 10
"""Most players one side may give: a trade bigger than this is a typo."""


class TradeError(ValueError):
    """The proposed trade can't be analyzed (unknown team, player not on the team, ...)."""


@dataclass(frozen=True)
class SideResult:
    team_id: str
    label: str
    gives: tuple[str, ...]
    gets: tuple[str, ...]
    dropped: tuple[str, ...]
    """Players the team has to drop to fit its roster after the trade."""
    points_before: float
    """Best-lineup points over the regular-season weeks left (the playoffs only when
    the regular season is over)."""
    points_after: float
    naive_delta: float
    """What simply adding up the players' expected points says: gets minus gives,
    each counted as if he started every week."""
    odds_before: Odds | None
    odds_after: Odds | None

    @property
    def delta(self) -> float:
        return self.points_after - self.points_before


@dataclass(frozen=True)
class TradeResult:
    week: int
    weeks_counted: int
    sides: tuple[SideResult, SideResult]
    odds_note: str | None
    """Why there are no odds, when there are none."""


def analyze_trade(
    league: TradeLeague,
    team_a: str,
    team_b: str,
    a_gives: Collection[str],
    b_gives: Collection[str],
    *,
    sims: int = SIMS,
) -> TradeResult:
    if league.week > league.last_week:
        raise TradeError("the season is over")
    a, b = _team(league, team_a), _team(league, team_b)
    if a is b:
        raise TradeError("a trade needs two different teams")
    give_a, give_b = _gives(a, a_gives), _gives(b, b_gives)
    if not give_a and not give_b:
        raise TradeError("pick at least one player to trade")
    valuer = Valuer(league)
    after_a, dropped_a = _after(valuer, a, give_a, give_b)
    after_b, dropped_b = _after(valuer, b, give_b, give_a)
    before = {t.team_id: valuer.profile(t.active) for t in league.teams}
    after = {**before, a.team_id: valuer.profile(after_a), b.team_id: valuer.profile(after_b)}
    odds_before: dict[str, Odds] = {}
    odds_after: dict[str, Odds] = {}
    note: str | None = None
    if odds_available(league):
        odds_before = simulate_odds(league, before, sims=sims)
        odds_after = simulate_odds(league, after, sims=sims)
    else:
        note = "The league has no playoffs left to estimate odds for."
    window = valuer.points_window()

    def side(
        team: TradeTeam, gives: frozenset[str], gets: frozenset[str], dropped: list[str]
    ) -> SideResult:
        return _side(valuer, team, gives, gets, dropped, (before, after), (odds_before, odds_after))

    return TradeResult(
        league.week,
        window,
        (side(a, give_a, give_b, dropped_a), side(b, give_b, give_a, dropped_b)),
        note,
    )


def _side(
    valuer: Valuer,
    team: TradeTeam,
    gives: frozenset[str],
    gets: frozenset[str],
    dropped: list[str],
    profiles: tuple[dict[str, Profile], dict[str, Profile]],
    odds: tuple[dict[str, Odds], dict[str, Odds]],
) -> SideResult:
    window = valuer.points_window()
    naive = sum(valuer.player_points(p) for p in gets) - sum(valuer.player_points(p) for p in gives)
    return SideResult(
        team.team_id,
        team.label,
        tuple(sorted(gives)),
        tuple(sorted(gets)),
        tuple(dropped),
        sum(profiles[0][team.team_id].mean[:window]),
        sum(profiles[1][team.team_id].mean[:window]),
        naive,
        odds[0].get(team.team_id),
        odds[1].get(team.team_id),
    )


def _team(league: TradeLeague, team_id: str) -> TradeTeam:
    team = league.team(team_id)
    if team is None:
        raise TradeError("that team is not in the league")
    return team


def _gives(team: TradeTeam, players: Collection[str]) -> frozenset[str]:
    chosen = frozenset(players)
    if len(chosen) > MAX_TRADE_PLAYERS:
        raise TradeError(f"at most {MAX_TRADE_PLAYERS} players from one team")
    if not chosen <= set(team.players):
        raise TradeError("a player offered is not on that team")
    return chosen


def _after(
    valuer: Valuer, team: TradeTeam, gives: frozenset[str], gets: frozenset[str]
) -> tuple[frozenset[str], list[str]]:
    """The team's active roster after the trade, cut to the roster limit (the limit it
    had before when that was already over)."""
    active = frozenset(team.active)
    roster = (active - gives) | gets
    limit = max(valuer.league.roster_cap, len(active))
    return valuer.fit(roster, limit)
