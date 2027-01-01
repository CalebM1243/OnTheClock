"""An ESPN league's title odds with this week's lineups (issue #949).

Two reads feed it, at different moments: the league history (the games, the bracket) and
the waivers read (every team's roster, with this week's numbers). The first is kept as
:class:`EspnTitleInputs` beside the odds; the second as :class:`KeptLines`, one
:class:`~ontheclock.playoffodds.lineup_basis.TeamLine` per team, made when the waivers read
arrives. The title chance is worked out from both when the page asks, and worked out again
only when either read has been renewed (:meth:`~ontheclock.playoffodds.store.KeptOdds`
holds the last answer). Without a usable waivers read (none, another season or week, a
round of several weeks) it is the points basis, with a note if a read was there.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from fastapi import FastAPI

from ontheclock.lineups.espn import espn_week
from ontheclock.lineups.live import live_week
from ontheclock.playoffodds.espn_bracket import EspnBracketGame
from ontheclock.playoffodds.lineup_basis import TeamLine, fill_all, lineup_forecast, team_line
from ontheclock.playoffodds.title import BASIS_LINEUP, BracketReport, bracket_report
from ontheclock.playoffodds.weekly import SeasonGames
from ontheclock.trades.store import CallerLeagues
from ontheclock.waivers.elimination import is_guillotine
from ontheclock.waivers.espn import EspnWaiverSnapshot, SleeperStatus, espn_players, season_shape
from ontheclock.waivers.matchup import WeekLines

__all__ = [
    "EspnTitleInputs",
    "KeptLines",
    "LinesStore",
    "espn_bracket",
    "espn_team_lines",
    "get_lines_store_of",
    "keep_espn_lines",
]

log = logging.getLogger(__name__)
POINTS_NOTE = "the chances use points so far."


@dataclass(frozen=True)
class EspnTitleInputs:
    """What the bracket needs from the league history (scores only, in memory)."""

    season: int
    games: SeasonGames
    ids: tuple[int, ...]
    done: int
    listed: tuple[EspnBracketGame, ...]
    reseed: bool
    round_weeks: tuple[int, ...]
    finished: int
    week_scores: Mapping[tuple[int, int], float]


@dataclass(frozen=True)
class KeptLines:
    """Each team's expected points from the waivers read of one scoring week."""

    season: int
    week: int
    lines: Mapping[int, TeamLine]
    note: str | None = None


class LinesStore(CallerLeagues[KeptLines]):
    """The last lineups read per person and ESPN league, in memory only."""


def get_lines_store_of(app: FastAPI) -> LinesStore:
    store: LinesStore | None = getattr(app.state, "espn_title_lines", None)
    if store is None:
        store = LinesStore()
        app.state.espn_title_lines = store
    return store


def _run(inputs: EspnTitleInputs, now: datetime, **extra: Any) -> BracketReport | None:
    """The bracket: ESPN's own when it can be read, else rebuilt from the seeds (the page
    then says ESPN brackets are untested)."""
    common: dict[str, Any] = {"start": 1, "now": now, "reseed": inputs.reseed, **extra}
    ids, games, done = inputs.ids, inputs.games, inputs.done
    try:
        if inputs.listed:
            report = bracket_report(
                games,
                ids,
                done,
                espn=inputs.listed,
                round_weeks=inputs.round_weeks,
                finished=inputs.finished,
                week_scores=inputs.week_scores,
                **common,
            )
            if "rebuilt from the seeds" not in report.caveats:
                return report
        return bracket_report(
            games, ids, done, extra_caveats=("ESPN brackets are untested",), **common
        )
    except (ValueError, KeyError, IndexError) as exc:
        log.info("ESPN history makes no title odds: %s", exc)
        return None


def _unusable(inputs: EspnTitleInputs, base: BracketReport, lines: KeptLines) -> str | None:
    """Why the lineups can't be used for ``base``'s round, or ``None`` when they can."""
    if lines.season != inputs.season:
        return f"The lineups were read for another season: {POINTS_NOTE}"
    if any(w > 1 for w in inputs.round_weeks):
        return f"A playoff round of several weeks is counted from points so far: {POINTS_NOTE}"
    if base.week is None or lines.week != base.week or base.week - 1 != inputs.done:
        return f"The lineups were read for another week: {POINTS_NOTE}"
    if not lines.lines:
        return f"No lineups could be read: {POINTS_NOTE}"
    return None


def espn_bracket(
    inputs: EspnTitleInputs, now: datetime, lines: KeptLines | None = None
) -> BracketReport | None:
    """The title odds of an ESPN league in its playoffs, on this week's lineups when the
    waivers read ``lines`` is of the running week, else on points so far."""
    base = _run(inputs, now)
    if base is None or lines is None or base.round == "done":
        return base
    why = _unusable(inputs, base, lines)
    if why is not None:
        return replace(base, note=why)
    have = lines.lines
    missing = any(t.state == "in" and t.team not in have for t in base.teams)
    notes = [lines.note] if lines.note else []
    if missing:
        notes.append("We couldn't read some teams' lineups, so those use points so far.")
    extra: dict[str, Any] = {
        "forecast_of": lambda f: lineup_forecast(inputs.games, inputs.ids, f, inputs.done, have),
        "filled_of": lambda f: lineup_forecast(
            inputs.games, inputs.ids, f, inputs.done, fill_all(have)
        ),
        "holes": {t: line.holes for t, line in have.items() if line.holes},
        "basis": BASIS_LINEUP,
        "note": " ".join(notes) or None,
    }
    return _run(inputs, now, **extra) or base


def espn_team_lines(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    statuses: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> KeptLines | None:
    """Every team's :class:`TeamLine` from one waivers read, each made as that team's own
    Lineup tab would (the same code as the person's own week). ``None`` for a guillotine
    league or a read from the regular season, which have no title bracket."""
    if is_guillotine(snapshot) or snapshot.period <= season_shape(snapshot)[0]:
        return None  # no title bracket: a guillotine league, or the regular season
    players = espn_players(snapshot, statuses, byes, games, read_at, sleeper)
    lines: dict[int, TeamLine] = {}
    note = None
    for team in snapshot.teams:
        try:
            week = espn_week(
                snapshot, read_at, statuses, byes, games, sleeper, as_team=team.id, players=players
            )
            live = live_week(week, games, read_at)
            lines[team.id] = team_line(live)
        except Exception as exc:  # one team's roster must not lose the others
            log.info("no lineup for an ESPN team's title odds: %s", exc)
            continue
        if live.live is not None and live.live.note is not None:
            note = "We couldn't read some games' scores, so the chances are from before kickoff."
    return KeptLines(snapshot.season, snapshot.period, lines, note)


def keep_espn_lines(
    app: FastAPI,
    caller: str,
    league_id: str,
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    age: float = 0.0,
    statuses: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> None:
    """Keep every team's lineup from a waivers read for the title odds; a read no lineups
    can be made from is left out rather than failing the waivers."""
    try:
        kept = espn_team_lines(snapshot, read_at, statuses, byes, games, sleeper)
    except Exception as exc:  # the waivers read must never fail for the title odds
        log.info("no lineups for the title odds: %s", exc)
        return
    if kept is not None:
        get_lines_store_of(app).put(caller, league_id, kept, age=age)
