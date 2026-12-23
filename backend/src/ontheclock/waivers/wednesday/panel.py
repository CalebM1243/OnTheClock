"""What was known on Wednesday of week ``t``, one row of inputs per player and week ahead.

A port of the code that made the tested rows, so it keeps that code's choices. Week
``t`` reads games of weeks before ``t``, injury reports and rosters of week ``t - 1`` and
earlier, rank lists dated before that Wednesday, and betting lines as copied on each
week's Wednesday. The caller hands over only the weeks before ``t``; the reports and
injuries are cut here (:func:`cut`).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.nfl import normalize_team
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.reports import SeasonReports, Status
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.wednesday import model as fit

WEEKS = 17
AHEAD = 4
POSITIONS = ("QB", "RB", "WR", "TE")
TOP = {"QB": 45, "RB": 120, "WR": 150, "TE": 60}
"""Who gets a forecast: the best at the position by the app's own four weeks, ..."""
RANK_TOP = {"QB": 36, "RB": 90, "WR": 110, "TE": 45}
"""... anyone this high on an expert list, and the next in line behind a hurt starter."""
AVERAGE_TEAM_POINTS = 21.5
_RECENCY = 0.75

Four = tuple[float | None, float | None, float | None, float | None]


@dataclass(frozen=True)
class Forecast:
    """Week ``week``'s forecast, by Sleeper player id. Personal use only.

    Each entry is for weeks ``week`` to ``week + 3``. ``None``: no row for that week (a
    bye, or past week 17), so today's number stands."""

    season: int
    week: int
    points: Mapping[str, Four]
    """Expected PPR points, a missed game counted as 0."""
    app: Mapping[str, Four]
    """The app's own PPR number for the same weeks (what the forecast corrects)."""
    made_at: datetime


@dataclass(frozen=True, slots=True)
class Game:
    week: int
    home: str
    away: str
    spread: float | None = None
    """Positive: the home team is favoured."""
    total: float | None = None


@dataclass(frozen=True)
class Ranks:
    """Position rank by Sleeper id. Empty: there is no such list."""

    preseason: Mapping[str, int]
    weekly: Mapping[str, int]
    rest_of_season: Mapping[str, int]


def hurt_players(
    events: Sequence[tuple[int, str, str, Sequence[str]]],
    jerseys: Mapping[tuple[int, str, str], tuple[str, str]],
) -> dict[tuple[str, int], int]:
    """``(sleeper id, week) -> 1`` hurt and seen again, ``2`` not seen again.
    ``events``: ``(week, team, jersey, gsis ids that touched the ball later in that
    game)``; ``jerseys``: ``(week, team, jersey) -> (gsis, sleeper)``."""
    out: dict[tuple[str, int], int] = {}
    for week, team, jersey, later in events:
        if (found := jerseys.get((week, team, jersey))) is None:
            continue
        gsis, sleeper = found
        out[sleeper, week] = 1 if gsis in later else 2
    return out


def cut(
    week: int,
    injuries: Sequence[Mapping[str, str]],
    rosters: Sequence[Mapping[str, str]],
) -> tuple[list[Mapping[str, str]], list[Mapping[str, str]]]:
    """Only what was published for weeks before ``week``."""

    def before(rows: Sequence[Mapping[str, str]]) -> list[Mapping[str, str]]:
        return [r for r in rows if r.get("game_type") == "REG" and int(r["week"]) < week]

    return before(injuries), before(rosters)


def jerseys_of(rosters: Sequence[Mapping[str, str]]) -> dict[tuple[int, str, str], tuple[str, str]]:
    out: dict[tuple[int, str, str], tuple[str, str]] = {}
    for r in rosters:
        team = normalize_team(r.get("team"))
        if team is not None:
            jersey = (r.get("jersey_number") or "").split(".")[0]
            sleeper = (r.get("sleeper_id") or "").split(".")[0]
            out[int(r["week"]), team, jersey] = (r.get("gsis_id") or "", sleeper)
    return out


def _lines(copies: Mapping[int, Sequence[Game]]) -> dict[tuple[int, int, str], tuple[float, float]]:
    """``(week copied, week of the game, team) -> (team's points, opponent's)``."""
    out: dict[tuple[int, int, str], tuple[float, float]] = {}
    for copied, games in copies.items():
        for g in games:
            if g.spread is None or g.total is None:
                continue
            high, low = g.total / 2 + g.spread / 2, g.total / 2 - g.spread / 2
            out[copied, g.week, g.home] = (high, low)
            out[copied, g.week, g.away] = (low, high)
    return out


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else AVERAGE_TEAM_POINTS


class _Usage:
    """Each player's games before ``week``: team, usage shares and points."""

    def __init__(
        self,
        week: int,
        weekly: Sequence[Sequence[SleeperStatRow]],
        stats: SeasonStats,
        positions: Mapping[str, str],
    ) -> None:
        teams: defaultdict[tuple[str, int], list[float]] = defaultdict(lambda: [0.0] * 4)
        games: dict[tuple[str, int], tuple[str, Mapping[str, float]]] = {}
        for number, rows in enumerate(weekly[: week - 1], start=1):
            for r in rows:
                team = normalize_team(r.team)
                if r.player_id not in positions or team is None:
                    continue
                s = r.stats
                totals = teams[team, number]
                totals[0] += s.get("rec_tgt") or 0
                totals[1] += s.get("rush_att") or 0
                totals[2] += s.get("rec_air_yd") or 0
                totals[3] += (s.get("rush_rz_att") or 0) + (s.get("rec_rz_tgt") or 0)
                games[r.player_id, number] = (team, s)
        self.games: defaultdict[str, list[tuple[int, str, list[float], float]]] = defaultdict(list)
        for (player, number), (team, line) in sorted(games.items(), key=lambda x: x[0][1]):
            points = stats.week_points(number).get(player)
            if points is None:
                continue
            targets, carries, air, red_zone = teams[team, number]
            usage = [
                min(1.0, (line.get("off_snp") or 0.0) / max(line.get("tm_off_snp") or 0.0, 30)),
                (line.get("rec_tgt") or 0.0) / max(targets, 10),
                (line.get("rush_att") or 0.0) / max(carries, 8),
                min(1.0, max(-0.2, (line.get("rec_air_yd") or 0.0) / max(air, 60))),
                ((line.get("rush_rz_att") or 0.0) + (line.get("rec_rz_tgt") or 0.0))
                / max(red_zone, 2),
                stats.opportunity_points(player, number) or 0.0,
            ]
            self.games[player].append((number, team, usage, points))


def season_so_far(
    week: int,
    weekly: Sequence[Sequence[SleeperStatRow]],
    preseason: Sequence[SleeperStatRow],
    reports: SeasonReports,
) -> SeasonStats:
    """The app's PPR season before ``week``, with the schedule for the weeks to come."""
    stats = SeasonStats.build(list(weekly[: week - 1]), preseason, league_scoring(1.0))
    rest = WEEKS - (week - 1)
    return replace(
        stats,
        points=stats.points + ({},) * rest,
        teams_playing=stats.teams_playing + reports.playing[week - 1 : WEEKS],
    )


def forecast_week(
    *,
    season: int,
    week: int,
    weekly: Sequence[Sequence[SleeperStatRow]],
    preseason: Sequence[SleeperStatRow],
    reports: SeasonReports,
    hurt: Mapping[tuple[str, int], int],
    schedule: Sequence[Game],
    copies: Mapping[int, Sequence[Game]],
    ranks: Ranks,
    made_at: datetime,
    model: fit.Model | None = None,
) -> Forecast:
    """``weekly``: real stats rows, week 1 first (weeks from ``week`` on are ignored).
    ``preseason``: season projections from before week 1. ``reports``: built from rows
    :func:`cut` to before ``week``. ``copies``: by week, the lines as that week's
    Wednesday had them."""
    model = model or fit.load()
    stats = season_so_far(week, weekly, preseason, reports)
    rows = _rows(week, weekly, stats, reports, hurt, schedule, copies, ranks, model)
    ranked_ros = {r["pos"] for _, _, r in rows if r["rr"] is not None}
    points: dict[str, list[float | None]] = {}
    app: dict[str, list[float | None]] = {}
    for player, ahead, row in rows:
        row["ros"] = float(row["pos"] in ranked_ros)
        points.setdefault(player, [None] * AHEAD)[ahead] = fit.forecast(model, row)
        app.setdefault(player, [None] * AHEAD)[ahead] = float(row["app"] or 0.0)
    return Forecast(
        season=season,
        week=week,
        points={p: (v[0], v[1], v[2], v[3]) for p, v in points.items()},
        app={p: (v[0], v[1], v[2], v[3]) for p, v in app.items()},
        made_at=made_at,
    )


def _rows(
    t: int,
    weekly: Sequence[Sequence[SleeperStatRow]],
    stats: SeasonStats,
    reports: SeasonReports,
    hurt: Mapping[tuple[str, int], int],
    schedule: Sequence[Game],
    copies: Mapping[int, Sequence[Game]],
    ranks: Ranks,
    model: fit.Model,
) -> list[tuple[str, int, dict[str, float | str | None]]]:
    knowledge = Knowledge(stats, News.REPORTS, reports=reports)
    positions = {p: q.value for p, q in stats.positions.items() if q.value in POSITIONS}
    opponents: dict[tuple[str, int], tuple[str, float]] = {}
    for g in schedule:
        opponents[g.home, g.week] = (g.away, 1.0)
        opponents[g.away, g.week] = (g.home, 0.0)
    lines = _lines(copies)
    usage = _Usage(t, weekly, stats, positions)
    games = usage.games

    app = {
        p: [knowledge.outlook(p, t + h, t) if t + h <= WEEKS else 0.0 for h in range(AHEAD)]
        for p in positions
    }
    per_game = {p: knowledge.per_game(p, t) for p in positions}
    team_of = {p: reports.team(p, t - 1) or stats.team_before(p, t) for p in positions}

    keep: set[str] = set()
    for q in POSITIONS:
        at = [p for p in positions if positions[p] == q]
        keep |= set(sorted(at, key=lambda p: -sum(app[p]))[: TOP[q]])
        keep |= {
            p
            for p in at
            if min(ranks.weekly.get(p, 999), ranks.rest_of_season.get(p, 999)) <= RANK_TOP[q]
        }
    by: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for p, q in positions.items():
        if team := team_of[p]:
            by[team, q].append(p)
    for mates_ in by.values():
        mates_.sort(key=lambda p: -per_game[p])

    chances: dict[tuple[str, int], float] = {}

    def chance(player: str, ahead: int) -> float:
        if (known := chances.get((player, ahead))) is None:
            known = chances[player, ahead] = (
                knowledge.plays(player, t)
                if ahead == 0
                else knowledge._chance_later(player, min(WEEKS, t + ahead), t)
            )
        return known

    last_game = {
        team: max((w for w in range(1, t) if (team, w) in opponents), default=0) for team, _ in by
    }

    def snap_share(player: str) -> float:
        held = games.get(player)
        return held[-1][2][0] if held else 0.0

    for (team, _), at in by.items():  # the next in line behind a man hurt on Sunday
        if any(hurt.get((p, last_game[team])) == 2 for p in at[:3]):
            keep |= set(sorted(at, key=lambda p: -snap_share(p))[:4])

    def team_average(team: str, side: int) -> float:
        return _mean([lines[w, w, team][side] for w in range(1, t) if (w, w, team) in lines])

    offence = {team: team_average(team, 0) for team, _ in by}
    defence = {team: team_average(team, 1) for team, _ in by}
    played = {p: {w for w, *_ in games.get(p, ())} for p in positions}

    out: list[tuple[str, int, dict[str, float | str | None]]] = []
    for p in (p for p in positions if p in keep):
        q, team = positions[p], team_of[p]
        if team is None:
            continue
        mine = games.get(p, [])
        missed, share = reports.history(stats, p, t)
        report = reports.report(p, t - 1)
        status = reports.roster(p, t - 1)
        prior, has_prior = fit.prior_points(model, q, ranks.preseason.get(p))
        base: dict[str, float | str | None] = {
            "pos": q,
            "t": t,
            "pg": per_game[p],
            "prior": prior,
            "haspre": has_prior,
            "ng": len(mine),
            "streak": -1 if missed is None else min(missed, 5),
            "share": share,
            "rout": float(report is not None and report.status in ("Out", "Doubtful")),
            "rq": float(report is not None and report.status == "Questionable"),
            "res": float(status is Status.RESERVE),
            "off": float(status is None or status is Status.OTHER),
            "wr": ranks.weekly.get(p),
            "rr": ranks.rest_of_season.get(p),
            "haswr": float(bool(ranks.weekly)),
            "moved": None,
            "lastw": None,
            "mpts": None,
            "lpts": None,
            "hurt": None,
        }
        base.update({f"{kind}_{name}": None for kind in "eld" for name in fit.USAGE})
        if mine:
            weights = [_RECENCY ** (t - 1 - w) for w, *_ in mine]
            last = mine[-1][2]
            for i, name in enumerate(fit.USAGE):
                values = [g[2][i] for g in mine]
                weighted = sum(w * v for w, v in zip(weights, values, strict=True))
                earlier = sum(values[:-1]) / len(values[:-1]) if len(values) > 1 else last[i]
                base[f"e_{name}"] = weighted / sum(weights)
                base[f"l_{name}"] = last[i]
                base[f"d_{name}"] = last[i] - earlier
            last_week, last_team = mine[-1][0], mine[-1][1]
            base.update(
                mpts=sum(g[3] for g in mine) / len(mine),
                lpts=mine[-1][3],
                lastw=t - last_week,
                moved=float(last_team != team),
                hurt=hurt.get((p, last_week), 0) if last_week == last_game.get(team) else 0,
            )
        mates = [m for m in by.get((team, q), ()) if m != p][:6]
        base["depth"] = sum(per_game[m] > per_game[p] for m in mates)
        last_week = last_game.get(team, 0)
        base["mhurt"] = sum(
            per_game[m] for m in mates if hurt.get((m, last_week)) == 2 and last_week in played[m]
        )
        recent = sorted(played[p])[-6:]
        gone = [sum(per_game[m] for m in mates if w not in played[m]) for w in recent]
        base["mpast"] = sum(gone) / len(gone) if gone else None
        passer = by.get((team, "QB"), [])[:1]
        base["qbhurt"] = float(
            bool(passer) and passer[0] != p and hurt.get((passer[0], last_game.get(team, 0))) == 2
        )
        for h in range(AHEAD):
            w = t + h
            if w > WEEKS or (team, w) not in opponents:
                continue
            opponent, home = opponents[team, w]
            line = lines.get((t, w, team)) if h < 2 else None
            theirs = defence.get(opponent, AVERAGE_TEAM_POINTS)
            out.append(
                (
                    p,
                    h,
                    base
                    | {
                        "h": h,
                        "app": app[p][h],
                        "ch": chance(p, h),
                        "home": home,
                        "tavg": offence[team],
                        "odef": theirs,
                        "hasline": float(line is not None),
                        "imp": line[0] if line else (offence[team] + theirs) / 2,
                        "oimp": line[1]
                        if line
                        else (defence[team] + offence.get(opponent, AVERAGE_TEAM_POINTS)) / 2,
                        "mout": sum(per_game[m] * (1 - chance(m, h)) for m in mates),
                    },
                )
            )
    return out
