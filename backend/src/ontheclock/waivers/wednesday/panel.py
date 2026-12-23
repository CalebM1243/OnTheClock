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
    known = _Wednesday(week, weekly, stats, reports, hurt, schedule, copies, ranks)
    rows = known.rows(model)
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


Row = dict[str, float | str | None]


class _Wednesday:
    """What is known on Wednesday of week ``t`` about the players and their teams."""

    def __init__(
        self,
        t: int,
        weekly: Sequence[Sequence[SleeperStatRow]],
        stats: SeasonStats,
        reports: SeasonReports,
        hurt: Mapping[tuple[str, int], int],
        schedule: Sequence[Game],
        copies: Mapping[int, Sequence[Game]],
        ranks: Ranks,
    ) -> None:
        self.t, self.stats, self.reports = t, stats, reports
        self.hurt, self.ranks = hurt, ranks
        self.knowledge = Knowledge(stats, News.REPORTS, reports=reports)
        self.positions = {p: q.value for p, q in stats.positions.items() if q.value in POSITIONS}
        self.opponents: dict[tuple[str, int], tuple[str, float]] = {}
        for g in schedule:
            self.opponents[g.home, g.week] = (g.away, 1.0)
            self.opponents[g.away, g.week] = (g.home, 0.0)
        self.lines = _lines(copies)
        self.games = _Usage(t, weekly, stats, self.positions).games
        self.played = {p: {w for w, *_ in self.games.get(p, ())} for p in self.positions}
        self.app = {
            p: [
                self.knowledge.outlook(p, t + h, t) if t + h <= WEEKS else 0.0 for h in range(AHEAD)
            ]
            for p in self.positions
        }
        self.per_game = {p: self.knowledge.per_game(p, t) for p in self.positions}
        self.team_of = {
            p: reports.team(p, t - 1) or stats.team_before(p, t) for p in self.positions
        }
        self.by: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
        for p, q in self.positions.items():
            if team := self.team_of[p]:
                self.by[team, q].append(p)
        for mates in self.by.values():
            mates.sort(key=lambda p: -self.per_game[p])
        self.last_game = {
            team: max((w for w in range(1, t) if (team, w) in self.opponents), default=0)
            for team, _ in self.by
        }
        self.offence = {team: self._average(team, 0) for team, _ in self.by}
        self.defence = {team: self._average(team, 1) for team, _ in self.by}
        self._chances: dict[tuple[str, int], float] = {}

    def _average(self, team: str, side: int) -> float:
        """Mean points expected of the team (``side`` 0) or against it (1), each week
        as its own Wednesday's line had it."""
        values = [
            self.lines[w, w, team][side] for w in range(1, self.t) if (w, w, team) in self.lines
        ]
        return sum(values) / len(values) if values else AVERAGE_TEAM_POINTS

    def chance(self, player: str, ahead: int) -> float:
        """The app's chance that he plays ``ahead`` weeks from now."""
        if (known := self._chances.get((player, ahead))) is None:
            known = self._chances[player, ahead] = (
                self.knowledge.plays(player, self.t)
                if ahead == 0
                else self.knowledge._chance_later(player, min(WEEKS, self.t + ahead), self.t)
            )
        return known

    def _last_snap_share(self, player: str) -> float:
        held = self.games.get(player)
        return held[-1][2][0] if held else 0.0

    def kept(self) -> list[str]:
        """Who gets a forecast (:data:`TOP`, :data:`RANK_TOP`, the next in line)."""
        keep: set[str] = set()
        for q in POSITIONS:
            at = [p for p in self.positions if self.positions[p] == q]
            keep |= set(sorted(at, key=lambda p: -sum(self.app[p]))[: TOP[q]])
            keep |= {
                p
                for p in at
                if min(self.ranks.weekly.get(p, 999), self.ranks.rest_of_season.get(p, 999))
                <= RANK_TOP[q]
            }
        for (team, _), mates in self.by.items():  # behind a man hurt on Sunday
            if any(self.hurt.get((p, self.last_game[team])) == 2 for p in mates[:3]):
                keep |= set(sorted(mates, key=lambda p: -self._last_snap_share(p))[:4])
        return [p for p in self.positions if p in keep and self.team_of[p] is not None]

    def _health(self, p: str) -> Row:
        """His report and roster status of last week and his run of missed games."""
        missed, share = self.reports.history(self.stats, p, self.t)
        report = self.reports.report(p, self.t - 1)
        status = self.reports.roster(p, self.t - 1)
        return {
            "streak": -1 if missed is None else min(missed, 5),
            "share": share,
            "rout": float(report is not None and report.status in ("Out", "Doubtful")),
            "rq": float(report is not None and report.status == "Questionable"),
            "res": float(status is Status.RESERVE),
            "off": float(status is None or status is Status.OTHER),
        }

    def _recent(self, p: str, team: str) -> Row:
        """His own games: the mean with recent ones counting more, the last one, and
        the last less the plain mean of the earlier ones. All ``None`` before one."""
        mine = self.games.get(p, [])
        row: Row = {f"{kind}_{name}": None for kind in "eld" for name in fit.USAGE}
        row.update(ng=len(mine), moved=None, lastw=None, mpts=None, lpts=None, hurt=None)
        if not mine:
            return row
        weights = [_RECENCY ** (self.t - 1 - w) for w, *_ in mine]
        last_week, last_team, last, points = mine[-1]
        for i, name in enumerate(fit.USAGE):
            values = [g[2][i] for g in mine]
            weighted = sum(w * v for w, v in zip(weights, values, strict=True))
            earlier = sum(values[:-1]) / len(values[:-1]) if len(values) > 1 else last[i]
            row[f"e_{name}"] = weighted / sum(weights)
            row[f"l_{name}"] = last[i]
            row[f"d_{name}"] = last[i] - earlier
        seen = last_week == self.last_game.get(team)
        row.update(
            mpts=sum(g[3] for g in mine) / len(mine),
            lpts=points,
            lastw=self.t - last_week,
            moved=float(last_team != team),
            hurt=self.hurt.get((p, last_week), 0) if seen else 0,
        )
        return row

    def _around(self, p: str, team: str, mates: Sequence[str]) -> Row:
        """The others of his team and position, and his quarterback."""
        last = self.last_game.get(team, 0)
        recent = sorted(self.played[p])[-6:]
        gone = [sum(self.per_game[m] for m in mates if w not in self.played[m]) for w in recent]
        passer = self.by.get((team, "QB"), [])[:1]
        return {
            "depth": sum(self.per_game[m] > self.per_game[p] for m in mates),
            "mhurt": sum(
                self.per_game[m]
                for m in mates
                if self.hurt.get((m, last)) == 2 and last in self.played[m]
            ),
            "mpast": sum(gone) / len(gone) if gone else None,
            "qbhurt": float(
                bool(passer) and passer[0] != p and self.hurt.get((passer[0], last)) == 2
            ),
        }

    def _game(self, p: str, team: str, mates: Sequence[str], h: int) -> Row | None:
        """What depends on the week ``h`` ahead; ``None`` without a game then."""
        week = self.t + h
        if week > WEEKS or (team, week) not in self.opponents:
            return None
        opponent, home = self.opponents[team, week]
        line = self.lines.get((self.t, week, team)) if h < 2 else None
        offence, theirs = self.offence[team], self.defence.get(opponent, AVERAGE_TEAM_POINTS)
        if line:
            points, against = line
        else:
            points = (offence + theirs) / 2
            against = (self.defence[team] + self.offence.get(opponent, AVERAGE_TEAM_POINTS)) / 2
        return {
            "h": h,
            "app": self.app[p][h],
            "ch": self.chance(p, h),
            "home": home,
            "tavg": offence,
            "odef": theirs,
            "hasline": float(line is not None),
            "imp": points,
            "oimp": against,
            "mout": sum(self.per_game[m] * (1 - self.chance(m, h)) for m in mates),
        }

    def rows(self, model: fit.Model) -> list[tuple[str, int, Row]]:
        out: list[tuple[str, int, Row]] = []
        for p in self.kept():
            q, team = self.positions[p], self.team_of[p] or ""
            mates = [m for m in self.by.get((team, q), ()) if m != p][:6]
            prior, has_prior = fit.prior_points(model, q, self.ranks.preseason.get(p))
            base: Row = {
                "pos": q,
                "t": self.t,
                "pg": self.per_game[p],
                "prior": prior,
                "haspre": has_prior,
                "wr": self.ranks.weekly.get(p),
                "rr": self.ranks.rest_of_season.get(p),
                "haswr": float(bool(self.ranks.weekly)),
                **self._health(p),
                **self._recent(p, team),
                **self._around(p, team, mates),
            }
            for h in range(AHEAD):
                if (game := self._game(p, team, mates, h)) is not None:
                    out.append((p, h, base | game))
        return out
