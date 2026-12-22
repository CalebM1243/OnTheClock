"""What was known about each player before week N, as the research built it.

Nothing of week N or later is read except the betting line, the injury report and the
roster of week N; :func:`forecast` drops the rest before computing anything.
"""

from __future__ import annotations

import logging
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import NamedTuple

from ontheclock.waivers.own_week import model
from ontheclock.waivers.own_week.data import Game, Injury, Inputs, Roster, Season, Snap

log = logging.getLogger(__name__)

#: Roster statuses of a player who is not with the team.
GONE = frozenset({"CUT", "TRD", "TRC", "TRT", "RET", "UFA", "NWT"})
#: Statuses of a player who is with the team but can't play.
RESERVE = frozenset({"RES", "DEV", "RSR", "RSN", "PUP", "SUS", "EXE"})
EARLIER_SEASONS = 4


class UnavailableError(RuntimeError):
    """The forecast can't be made; the caller keeps ``FORM`` for everyone."""


@dataclass(frozen=True)
class PlayerForecast:
    gsis_id: str
    position: str
    points: float
    """PPR points if he plays."""
    chance: float

    @property
    def expected(self) -> float:
        return self.points * self.chance


@dataclass(frozen=True)
class Forecast:
    season: int
    week: int
    players: Mapping[str, PlayerForecast]
    """By Sleeper id."""


class _Game(NamedTuple):
    """One played game of one player."""

    season: int
    week: int
    team: str
    position: str
    p: float
    x: float
    tsh: float
    csh: float
    snap: float | None
    dropbacks: float
    attempts: float
    epa: float


def _share(part: float, whole: float) -> float:
    return part / max(whole, 1.0)


def _history(
    inputs: Inputs, seasons: Sequence[Season]
) -> tuple[dict[str, list[_Game]], dict[tuple[str, str], list[tuple[int, int, float, float]]]]:
    """Played games by player, oldest first, and each defence's points allowed."""
    by_pfr: dict[str, str] = {}
    for gsis, pfr in inputs.pfr_ids.items():
        by_pfr.setdefault(pfr, gsis)
    out: dict[str, list[_Game]] = defaultdict(list)
    allowed: dict[tuple[int, int, str, str], list[float]] = {}
    for season in seasons:
        totals: dict[tuple[int, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for line in season.lines:
            t = totals[line.week, line.team]
            t[0] += line.targets
            t[1] += line.carries
        snaps = {(s.week, s.pfr_id): s for s in season.snaps}
        snap_weeks = {s.week for s in season.snaps}
        seen = {(line.week, line.player) for line in season.lines}
        opponents: dict[tuple[int, str], str] = {}
        for line in season.lines:
            opponents[line.week, line.team] = line.opponent
        if season.year == inputs.season.year:
            opponents.update({(g.week, g.team): g.opponent for g in inputs.games})

        def add(
            week: int,
            player: str,
            team: str,
            opponent: str,
            position: str,
            *,
            ppr: float = 0.0,
            p: float = 0.0,
            tsh: float = 0.0,
            csh: float = 0.0,
            dropbacks: float = 0.0,
            attempts: float = 0.0,
            epa: float = 0.0,
            touched: bool = False,
            season: Season = season,
            snaps: Mapping[tuple[int, str], Snap] = snaps,
            snap_weeks: set[int] = snap_weeks,
        ) -> None:
            snap = snaps.get((week, inputs.pfr_ids.get(player, "")))
            if not (touched or p != 0 or (snap is not None and snap.snaps > 0)):
                return
            x = season.expected.get((week, player), (0.0, ""))[0]
            if week not in snap_weeks:
                share = None  # the whole week is missing: use the weeks held
            else:
                share = (snap.share if snap is not None else None) or 0.0
            out[player].append(
                _Game(
                    season.year,
                    week,
                    team,
                    position,
                    p,
                    x,
                    tsh,
                    csh,
                    share,
                    dropbacks,
                    attempts,
                    epa,
                )
            )
            cell = allowed.setdefault((season.year, week, opponent, position), [0.0, 0.0])
            cell[0] += ppr
            cell[1] += x

        for line in season.lines:
            targets, carries = totals[line.week, line.team]
            add(
                line.week,
                line.player,
                line.team,
                line.opponent,
                line.position,
                ppr=line.ppr,
                # the research counts an interception as -1, not nflverse's -2
                p=line.ppr + line.interceptions,
                tsh=_share(line.targets, targets),
                csh=_share(line.carries, carries),
                dropbacks=line.attempts + line.sacks,
                attempts=line.attempts,
                epa=line.epa,
                touched=line.attempts + line.carries + line.targets > 0,
            )
        for snap in season.snaps:
            # on the field without a stat: a real 0-point game
            player = by_pfr.get(snap.pfr_id)
            if player is None or snap.snaps <= 0 or (snap.week, player) in seen:
                continue
            opponent = opponents.get((snap.week, snap.team))
            if opponent is not None:
                add(snap.week, player, snap.team, opponent, snap.position)
    for games in out.values():
        games.sort(key=lambda g: (g.season, g.week))
    return out, _defence(allowed)


def _defence(
    allowed: Mapping[tuple[int, int, str, str], Sequence[float]],
) -> dict[tuple[str, str], list[tuple[int, int, float, float]]]:
    """Points a defence gave up to a position, less the league average that week."""
    weeks: dict[tuple[int, int, str], list[Sequence[float]]] = defaultdict(list)
    for (year, week, _, position), cell in allowed.items():
        weeks[year, week, position].append(cell)
    means = {
        key: [statistics.fmean(c[i] for c in cells) for i in (0, 1)] for key, cells in weeks.items()
    }
    out: dict[tuple[str, str], list[tuple[int, int, float, float]]] = defaultdict(list)
    for (year, week, team, position), (pa, xa) in allowed.items():
        mean = means[year, week, position]
        out[team, position].append((year, week, pa - mean[0], xa - mean[1]))
    return out


def _against(
    rows: Sequence[tuple[int, int, float, float]], year: int, week: int
) -> tuple[float, float]:
    """Earlier weeks, last season at a quarter, shrunk by 4 games."""
    total, pa, xa = 4.0, 0.0, 0.0
    for y, w, p, x in rows:
        weight = 1.0 if y == year and w < week else 0.25 if y == year - 1 else 0.0
        total += weight
        pa += weight * p
        xa += weight * x
    return pa / total, xa / total


def _weighted(values: Sequence[float], ages: Sequence[float], rate: float) -> float:
    weights = [float(rate**a) for a in ages]
    total: float = sum(w * v for w, v in zip(weights, values, strict=True))
    return total / sum(weights)


def _player(
    games: Sequence[_Game], year: int, week: int, team: str, team_weeks: Sequence[int]
) -> dict[str, float | None]:
    current = [g for g in games if g.season == year and g.week < week]
    last = [g for g in games if g.season == year - 1]
    past = [g for g in games if g.season < year] + current
    played_on = [k for k in team_weeks if k < week]
    f: dict[str, float | None] = {"n": len(current), "nt": len(played_on), "ln": len(last)}
    if current:
        ages = [float(week - 1 - g.week) for g in current]
        for key in ("p", "x", "tsh", "csh", "snap"):
            held = [(getattr(g, key), a) for g, a in zip(current, ages, strict=True)]
            held = [(v, a) for v, a in held if v is not None]
            if not held:
                continue
            values, kept = [v for v, _ in held], [a for _, a in held]
            f["e_" + key] = _weighted(values, kept, 0.85)
            f["l_" + key] = values[-1]
        order = [float(i) for i in reversed(range(len(current)))]
        f["r_x"] = _weighted([g.x for g in current], order, 0.5)
        f["w"] = sum(0.85**a for a in ages)
        f["moved"] = float(current[-1].team != team)
    if last:
        for key in ("p", "x", "tsh", "csh"):
            f["ly_" + key] = statistics.fmean(getattr(g, key) for g in last)
    if past:
        recent = past[-24:]
        order = [
            float(i + 3 * (year - g.season))
            for i, g in zip(reversed(range(len(recent))), recent, strict=True)
        ]
        f["c_p"] = _weighted([g.p for g in recent], order, 0.93)
        f["c_x"] = _weighted([g.x for g in recent], order, 0.93)
    weeks = {g.week for g in current}
    streak = 0
    for k in reversed(played_on):
        if k in weeks:
            break
        streak += 1
    f["streak"] = streak
    latest = played_on[-4:]
    f["f4"] = statistics.fmean(k in weeks for k in latest) if latest else None
    return f


def _quality(games: Sequence[_Game], year: int, week: int) -> float:
    """A quarterback's EPA per dropback over his last 20 games, shrunk to -0.10."""
    held = [g for g in games if g.position == "QB" and (g.season, g.week) < (year, week)][-20:]
    weights = [0.95**i for i in reversed(range(len(held)))]
    dropbacks = sum(w * g.dropbacks for w, g in zip(weights, held, strict=True))
    epa = sum(w * g.epa for w, g in zip(weights, held, strict=True))
    return (epa - 0.10 * 120) / (dropbacks + 120)


def _quarterbacks(
    team_games: Sequence[Game],
    week: int,
    healthy: Mapping[int, Mapping[str, float]],
    history: Mapping[str, Sequence[_Game]],
    ranks: Mapping[str, float],
    year: int,
) -> tuple[str | None, float, float]:
    """The quarterback expected in ``week``: the man with the job unless he is out, then
    the last stand-in, then the healthy one with most attempts lately. Also his quality and
    that of the last five starters."""

    def attempts(player: str, before: int) -> float:
        games = history.get(player, ())
        now = sum(g.attempts for g in games if g.season == year and g.week < before)
        return now + 0.25 * sum(g.attempts for g in games if g.season == year - 1)

    job: str | None = None
    stand_in: str | None = None
    starters: list[float] = []
    ordered = sorted((g for g in team_games if g.week <= week), key=lambda g: g.week)
    for i, game in enumerate(ordered):
        fit = healthy.get(game.week, {})  # quarterback -> draft number
        if i == 0 and fit:
            job = min(
                fit,
                key=lambda p: (ranks.get(p, 999.0), -attempts(p, 1), fit[p], p),
            )
        others = [p for p in fit if p != job]
        if job in fit:
            expected = job
        elif stand_in in fit:
            expected = stand_in
        elif others:
            expected = max(others, key=lambda p: (attempts(p, game.week), -fit[p], p))
        else:
            expected = None
        if game.week == week:
            quality = _quality(history.get(expected, ()), year, week) if expected else -0.10
            usual = statistics.fmean(starters[-5:]) if starters else quality
            return expected, quality, usual
        if game.qb:  # after the game: what the next week's choice may know
            starters.append(_quality(history.get(game.qb, ()), year, game.week))
            if game.qb != job:
                if job in fit:
                    job, stand_in = game.qb, None
                else:
                    stand_in = game.qb
    return None, -0.10, -0.10


def _as_of(inputs: Inputs, week: int, *, game_weather: bool) -> Inputs:
    """The inputs as they stood before week ``week``."""
    season = inputs.season
    games = [
        replace(
            g,
            qb=None if g.week >= week else g.qb,
            wind=g.wind if g.week < week or game_weather else None,
            temp=g.temp if g.week < week or game_weather else None,
        )
        for g in inputs.games
    ]
    return replace(
        inputs,
        season=Season(
            season.year,
            [x for x in season.lines if x.week < week],
            {k: v for k, v in season.expected.items() if k[0] < week},
            [x for x in season.snaps if x.week < week],
        ),
        earlier=[
            s for s in inputs.earlier if season.year - EARLIER_SEASONS <= s.year < season.year
        ],
        games=games,
        rosters=[r for r in inputs.rosters if r.week <= week],
        injuries=[i for i in inputs.injuries if i.week <= week],
    )


def check_fresh(inputs: Inputs, week: int) -> None:
    """Stats and expected points must cover every game of the weeks before ``week``."""
    if not inputs.ranks:
        raise UnavailableError("no preseason ranks for this season")
    if not any(g.week == week for g in inputs.games):
        raise UnavailableError(f"no games listed for week {week}")
    stats = {(x.week, x.team) for x in inputs.season.lines}
    expected = {(w, team) for (w, _), (_, team) in inputs.season.expected.items()}
    for g in inputs.games:
        if g.week < week and ((g.week, g.team) not in stats or (g.week, g.team) not in expected):
            raise UnavailableError(f"stats are behind: {g.team} week {g.week} is missing")
    snap_weeks = {s.week for s in inputs.season.snaps}
    if missing := [w for w in range(1, week) if w not in snap_weeks]:
        log.warning("snap counts lack weeks %s; using the weeks held", missing)


def _latest(rows: Sequence[Roster]) -> dict[str, Roster]:
    """Each player's last roster row, with blanks filled from his earlier ones."""
    out: dict[str, Roster] = {}
    for row in sorted(rows, key=lambda r: r.week):
        old = out.get(row.player)
        if old is not None:
            row = replace(
                row,
                pfr_id=row.pfr_id or old.pfr_id,
                sleeper_id=row.sleeper_id or old.sleeper_id,
                birth_date=row.birth_date or old.birth_date,
                entry_year=row.entry_year or old.entry_year,
                draft_number=row.draft_number or old.draft_number,
            )
        out[row.player] = row
    return out


def _week_rows(
    inputs: Inputs,
    week: int,
    now: int,
    history: Mapping[str, Sequence[_Game]],
    teams: Mapping[str, str],
) -> dict[str, Roster]:
    """Who is on a team in ``week``: the roster, plus whoever played. When the roster of
    the week being forecast is not out, the latest one with Sleeper's teams over it."""
    year = inputs.season.year
    rows = [r for r in inputs.rosters if r.week == week]
    if week == now and not rows:
        held = [r.week for r in inputs.rosters if r.week < now]
        rows = [r for r in inputs.rosters if held and r.week == max(held)]
    keep = ("ACT", "INA", "RES")
    out: dict[str, Roster] = {}
    for row in sorted(rows, key=lambda r: r.status not in keep):
        out.setdefault(row.player, row)
    if week < now:
        for player, games in history.items():
            for g in games:
                if g.season == year and g.week == week:
                    listed = out.get(player)
                    if listed is None or listed.team != g.team:
                        out[player] = Roster(week, player, g.team, g.position, "ACT")
    elif not any(r.week == now for r in inputs.rosters):
        sleeper = {s: g for g, s in inputs.sleeper_ids.items()}
        for sleeper_id, team in teams.items():
            known = sleeper.get(sleeper_id)
            if known is None:
                continue
            old = out.get(known)
            if old is not None:
                status = "ACT" if old.status in GONE else old.status
                out[known] = replace(old, team=team, status=status)
            elif (position := inputs.positions.get(known, "")) in model.POSITIONS:
                out[known] = Roster(now, known, team, position, "ACT", sleeper_id=sleeper_id)
    if week == now:
        # where he has been playing beats the listed position, as in the research
        for player, row in out.items():
            played = history.get(player)
            if played and played[-1].season == year and played[-1].position != row.position:
                out[player] = replace(row, position=played[-1].position)
    return {p: r for p, r in out.items() if r.status not in GONE}


def _report(injury: Injury | None, status: str, tag: str = "") -> dict[str, float]:
    report = injury.report if injury else ""
    practice = injury.practice if injury else ""
    return {
        "q": float(report == "Questionable"),
        "out": float(
            report in ("Out", "Doubtful")
            or status in RESERVE
            or tag.strip().lower() in model.SITTING
        ),
        "dnp": float(practice.startswith("Did Not")),
        "lim": float(practice.startswith("Limited")),
        "full": float(practice.startswith("Full")),
    }


def forecast(
    inputs: Inputs,
    week: int,
    *,
    tags: Mapping[str, str] | None = None,
    teams: Mapping[str, str] | None = None,
    game_weather: bool = False,
) -> Forecast:
    """Week ``week`` for every QB, RB, WR and TE whose team plays.

    ``tags`` and ``teams`` are Sleeper's injury tags and teams by Sleeper id; they stand in
    for the injury report or roster when this week's is not out yet. ``game_weather`` is
    for checking the port against the research, which saw the weather measured at the game.
    """
    check_fresh(inputs, week)
    inputs = _as_of(inputs, week, game_weather=game_weather)
    tags, teams = tags or {}, teams or {}
    year = inputs.season.year
    history, defence = _history(inputs, [*inputs.earlier, inputs.season])

    facts = _latest(inputs.rosters)
    by_team: dict[str, list[Game]] = defaultdict(list)
    for g in inputs.games:
        by_team[g.team].append(g)
    playing = {g.team: g for g in inputs.games if g.week == week}

    injuries: dict[tuple[int, str], Injury] = {(i.week, i.player): i for i in inputs.injuries}

    def sleeper_id(player: str) -> str:
        row = facts.get(player)
        return (row.sleeper_id if row else "") or inputs.sleeper_ids.get(player, "")

    def tag_of(player: str) -> str:
        return tags.get(sleeper_id(player), "")

    base = _week_rows(inputs, week, week, history, teams)
    # teams report on different days: a team without a final status yet goes by the tags
    reported = {
        base[i.player].team
        for i in inputs.injuries
        if i.week == week and i.report and i.player in base
    }

    def injury(w: int, player: str) -> Injury | None:
        held = injuries.get((w, player))
        if w != week or (player in base and base[player].team in reported):
            return held
        tag = tag_of(player)
        return Injury(w, player, tag, held.practice if held else "") if tag else held

    healthy: dict[str, dict[int, dict[str, float]]] = defaultdict(dict)
    for w in range(1, week + 1):
        rows = base if w == week else _week_rows(inputs, w, week, history, teams)
        for player, row in rows.items():
            tag = tag_of(player) if w == week else ""
            if row.position != "QB" or _report(injury(w, player), row.status, tag)["out"]:
                continue
            known = facts.get(player)
            number = known.draft_number if known else None
            healthy[row.team].setdefault(w, {})[player] = number or 260.0

    features: dict[str, dict[str, float | None]] = {}
    for player, row in base.items():
        game = playing.get(row.team)
        if game is None or row.position not in model.POSITIONS:
            continue
        team_weeks = [g.week for g in by_team[row.team]]
        f = _player(history.get(player, ()), year, week, row.team, team_weeks)
        f.update(_report(injury(week, player), row.status, tag_of(player)))
        features[player] = f

    # teammates out now who played lately, and teammates back now who missed games lately
    keys = ("v_tsh", "v_csh", "b_tsh", "b_csh")
    own: dict[str, dict[str, float]] = {}
    team_sums: dict[str, dict[str, float]] = defaultdict(lambda: dict.fromkeys(keys, 0.0))
    position_sums: dict[tuple[str, str], dict[str, float]] = defaultdict(
        lambda: dict.fromkeys(keys, 0.0)
    )
    for player, f in features.items():
        if not (f["n"] or f["ln"]):
            continue
        row = base[player]
        share = f.get("f4")
        recent = 1.0 if share is None else share
        mine = dict.fromkeys(keys, 0.0)
        for key in ("tsh", "csh"):
            level = f.get("e_" + key)
            if level is None:
                level = (f.get("ly_" + key) or 0.0) * 0.7
            if f["out"]:
                mine["v_" + key] = level * recent
            elif f["n"]:
                mine["b_" + key] = level * (1 - recent)
        own[player] = mine
        for k in keys:
            team_sums[row.team][k] += mine[k]
            position_sums[row.team, row.position][k] += mine[k]

    volume: dict[str, tuple[float | None, float]] = {}
    for team in playing:
        implied = [
            g.total / 2 + g.spread / 2
            for g in sorted(by_team[team], key=lambda g: g.week)
            if g.week < week and g.total is not None and g.spread is not None
        ]
        if not implied:
            volume[team] = (None, 22.5)
            continue
        ages = [float(i) for i in reversed(range(len(implied)))]
        volume[team] = (_weighted(implied, ages, 0.8), statistics.fmean(implied))

    out: dict[str, PlayerForecast] = {}
    quarterbacks: dict[str, tuple[str | None, float, float]] = {}
    for player, f in features.items():
        sid = sleeper_id(player)
        if not sid:
            continue
        row, game = base[player], playing[base[player].team]
        team = row.team
        if team not in quarterbacks:
            quarterbacks[team] = _quarterbacks(
                by_team[team], week, healthy[team], history, inputs.ranks, year
            )
        starter, quality, usual = quarterbacks[team]
        for k in keys:
            mine_k = own.get(player, {}).get(k, 0.0)
            f[k] = team_sums[team][k] - mine_k
            f["p" + k] = position_sums[team, row.position][k] - mine_k
        timp, average = volume[team]
        implied_now, spread = average, 0.0
        if game.spread is not None and game.total is not None:
            implied_now, spread = (game.total + game.spread) / 2, game.spread
        known = facts.get(player)
        born: date | None = known.birth_date if known else None
        entry = known.entry_year if known else None
        f.update(
            rk=inputs.ranks.get(player),
            imp=implied_now,
            timp=timp,
            spread=spread,
            home=float(game.home),
            wind=0.0 if game.dome else game.wind,
            temp=70.0 if game.dome else game.temp,
            qbq=quality,
            qbh=usual,
            isqb1=float(player == starter),
            age=(game.day - born).days / 365.25 if born else None,
            exp=year - entry if entry else None,
        )
        against = _against(defence.get((game.opponent, row.position), ()), year, week)
        f["dpa"], f["dxa"] = against
        out[sid] = PlayerForecast(
            player,
            row.position,
            model.predict(row.position, f),
            model.chance_to_play(f, full=bool(f["full"]), tag=tag_of(player)),
        )
    return Forecast(year, week, out)
