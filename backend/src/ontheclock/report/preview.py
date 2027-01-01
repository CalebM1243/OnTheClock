"""A league's season played from today's rosters, between the draft and week 1 (#2714).

The same projections, research and season player as the draft report
(:mod:`ontheclock.report.build`), so a league whose draft was followed gets the very
same odds: teams in the order of their draft slots, each roster in the order it was
picked. No grades and no ranking of managers.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from ontheclock.backtest.season import SeasonFormat
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import (
    DomainModel,
    PlayerRef,
    RosterRequirements,
    SeasonSettings,
)
from ontheclock.domain.nfl import name_key
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.build import RANGE, _lineups, wire_rates
from ontheclock.report.simulate import (
    SEASON_WEEKS,
    SimPlayer,
    SimSettings,
    SimTeam,
    play_seasons,
)
from ontheclock.valuation.findings import SEASON_GAMES, Finding
from ontheclock.valuation.value import Adjusted, Baseline, adjust

__all__ = ["PreviewLeague", "PreviewSeat", "PreviewTeam", "TeamPreview", "preview_league"]


@dataclass(frozen=True)
class PreviewTeam:
    team: int
    players: tuple[PlayerRef, ...]
    """In the order they were picked; players added since at the end."""
    division: int | None = None


@dataclass(frozen=True)
class PreviewLeague:
    roster: RosterRequirements
    season_settings: SeasonSettings | None
    teams: tuple[PreviewTeam, ...]
    """In draft-slot order."""


class PreviewSeat(DomainModel):
    label: str
    player_id: str | None
    """The projections' key of the player (``sleeper:1234``)."""
    player_name: str | None
    position: str | None
    club: str | None
    points: float
    league_rank: int


class TeamPreview(DomainModel):
    team: int
    playoffs: float | None
    """``None``, as ``title``: the common season has no playoffs for a league this small."""
    bye: float | None
    """Chance of resting in the first playoff round; ``None``: nobody does."""
    title: float | None
    finish_best: int
    finish_worst: int
    wins: float
    points: float
    strongest: str | None
    weakest: str | None
    lineup: tuple[PreviewSeat, ...]


def _matched(teams: Sequence[PreviewTeam], everyone: dict[str, Adjusted]) -> dict[str, str]:
    """Roster key to projection key. An ESPN player is found by name and position, when
    exactly one projection fits him; his team tells namesakes apart."""
    named: dict[tuple[str, Position | None], list[str]] = {}
    for key, one in everyone.items():
        if one.baseline.name:
            who = (name_key(one.baseline.name), one.baseline.position)
            named.setdefault(who, []).append(key)
    found: dict[str, str] = {}
    for player in (p for team in teams for p in team.players):
        key = player.player_key
        if key in everyone:
            found[key] = key
            continue
        if not key.startswith("espn:") or not player.name:
            continue
        fits = named.get((name_key(player.name), player.position), [])
        if len(fits) > 1:
            fits = [k for k in fits if everyone[k].baseline.nfl_team == player.nfl_team] or fits
        if len(fits) == 1:
            found[key] = fits[0]
    return found


def _sim_player(player: PlayerRef, known: Adjusted) -> SimPlayer:
    """As the draft report's (:func:`ontheclock.report.build._sim_player`)."""
    return SimPlayer(
        player_id=player.player_key,
        position=known.baseline.position or player.position,
        points=known.points,
        nfl_team=known.baseline.nfl_team or player.nfl_team,
        games=min(float(SEASON_GAMES), max(1.0, known.adjustment.games)),
    )


def _format(league: PreviewLeague) -> SeasonFormat | None:
    """The season the draft report would play for this league."""
    count = len(league.teams)
    own = (
        SeasonFormat.for_settings(league.season_settings, count)
        if league.season_settings is not None
        else None
    )
    divisions = tuple(team.division for team in league.teams)
    if len({d for d in divisions if d is not None}) < 2:
        return own
    common = own or SeasonFormat.for_league(count, SEASON_WEEKS)
    return replace(common, divisions=divisions) if common else own


def _bye_seats(fmt: SeasonFormat | None) -> int:
    if fmt is None:
        return 0
    rounds = math.ceil(math.log2(fmt.playoff_teams))
    return (1 << rounds) - fmt.playoff_teams


def preview_league(
    league: PreviewLeague,
    baselines: Sequence[Baseline],
    findings: Iterable[Finding] = (),
    *,
    sim: SimSettings | None = None,
    check: Callable[[], None] | None = None,
) -> tuple[list[TeamPreview], SeasonFormat | None]:
    """Each team's chances, in the order of ``league.teams``, and the season played."""
    if len(league.teams) < 2:
        raise AdviceUnavailableError("a preview needs at least two teams with players")
    everyone, _stray = adjust(baselines, findings)
    found = _matched(league.teams, everyone)
    taken = set(found.values())
    wire = wire_rates(
        ((one.baseline.position, one.points) for key, one in everyone.items() if key not in taken),
        len(league.teams),
    )
    sims = [
        [
            (
                everyone[found[p.player_key]].baseline.name or p.name,
                _sim_player(p, everyone[found[p.player_key]]),
            )
            for p in team.players
            if p.player_key in found
        ]
        for team in league.teams
    ]
    played = play_seasons(
        [SimTeam(tuple(p for _n, p in players)) for players in sims],
        league.roster,
        wire,
        sim or SimSettings(),
        fmt=_format(league),
        check=check,
    )
    fmt = played.fmt
    best, worst = np.percentile(played.seed, RANGE, axis=0)
    resting = _bye_seats(fmt)
    byes = (played.seed < resting).mean(axis=0)
    games = SEASON_WEEKS if fmt is None else fmt.regular_weeks * (2 if fmt.median_game else 1)
    win_rate = played.win_rate.mean(axis=0)
    rows = []
    for t, (seats, _strong, _weak) in enumerate(_lineups(sims, league.roster, wire)):
        known = {name: player for name, player in sims[t]}
        starters = [s for s in seats if s.slot is not RosterSlot.BENCH]
        rows.append(
            TeamPreview(
                team=league.teams[t].team,
                playoffs=None if played.playoffs is None else round(float(played.playoffs[t]), 4),
                bye=round(float(byes[t]), 4) if resting else None,
                title=None if played.titles is None else round(float(played.titles[t]), 4),
                finish_best=math.floor(best[t]) + 1,
                finish_worst=math.ceil(worst[t]) + 1,
                wins=round(float(win_rate[t]) * games, 1),
                points=round(float(played.points[:, t].mean()), 1),
                strongest=min(starters, key=lambda s: s.league_rank).label if starters else None,
                weakest=max(starters, key=lambda s: s.league_rank).label if starters else None,
                lineup=tuple(
                    PreviewSeat(
                        label=s.label,
                        player_id=None
                        if (p := known.get(s.player_name or "")) is None
                        else p.player_id,
                        player_name=s.player_name,
                        position=None if p is None or p.position is None else p.position.value,
                        club=None if p is None else p.nfl_team,
                        points=s.points,
                        league_rank=s.league_rank,
                    )
                    for s in starters
                ),
            )
        )
    return rows, fmt
