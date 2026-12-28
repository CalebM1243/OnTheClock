"""How each offense plays (issue #2231): how much and how fast, pass or run, and who gets
the ball. Counted from nflverse's play-by-play (:mod:`ontheclock.lineups.play_reader`),
one row for each club in each game. Regular season only. What happened, not advice.

A play is a run or a pass, sacks and scrambles included; kneels, spikes, two-point tries
and plays called back are left out. A game is close while the win chance is 20% to 80%.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields
from typing import Any

from ontheclock.lineups.play_reader import Play, club, download

COLUMNS = (
    "season_type",
    "week",
    "game_id",
    "posteam",
    "home_team",
    "away_team",
    "home_score",
    "away_score",
    "play_type",
    "two_point_attempt",
    "fixed_drive",
    "game_seconds_remaining",
    "wp",
    "pass",
    "pass_oe",
    "pass_attempt",
    "rush_attempt",
    "sack",
    "rusher_player_id",
    "receiver_player_id",
)
CLOSE = (0.2, 0.8)
LONGEST_GAP = 60
"""Seconds between two plays of a drive; more is a stoppage, not the offense's pace."""
RECENT = 4
_TARGETED = ("WR", "TE", "RB")


@dataclass
class Game:
    plays: int = 0
    passes: int = 0
    gaps: int = 0
    gap_seconds: int = 0
    """Game clock between two plays of one drive while close, and how many of them."""
    judged: int = 0
    over_expected: float = 0.0
    """Sum of pass-over-expected (in points of percent) over the plays that have it."""
    points: int = 0
    sacks: int = 0
    targets: dict[str, int] = field(default_factory=dict)
    """By the receiver's position; ``""`` when the roster doesn't say."""
    carries: int = 0
    backs: dict[str, int] = field(default_factory=dict)
    """Carries of each running back."""


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _is_snap(play: Play) -> bool:
    return play["play_type"] in ("run", "pass") and play["two_point_attempt"] != "1"


def _add(game: Game, play: Play, positions: Mapping[str, str]) -> None:
    game.plays += 1
    game.passes += int(_yes(play, "pass"))
    over = _number(play["pass_oe"])
    if over is not None:
        game.judged += 1
        game.over_expected += over
    if _yes(play, "sack"):
        game.sacks += 1
    elif _yes(play, "pass_attempt") and play["receiver_player_id"]:
        where = positions.get(play["receiver_player_id"], "")
        game.targets[where] = game.targets.get(where, 0) + 1
    elif _yes(play, "rush_attempt"):
        game.carries += 1
        runner = play["rusher_player_id"]
        if positions.get(runner) == "RB":
            game.backs[runner] = game.backs.get(runner, 0) + 1


def _yes(play: Play, column: str) -> bool:
    return play[column] == "1"


def _clock(play: Play) -> tuple[str, str, str, int] | None:
    """Where and when a close snap was, for the gap to the next one."""
    chance, left = _number(play["wp"]), _number(play["game_seconds_remaining"])
    if chance is None or left is None or not CLOSE[0] <= chance <= CLOSE[1]:
        return None
    return play["game_id"], play["fixed_drive"], play["posteam"], int(left)


def count(plays: Iterator[Play], positions: Mapping[str, str]) -> dict[str, Any]:
    """``{"through", "games": {week: {club: Game's fields}}}``."""
    games: dict[str, dict[str, Game]] = {}
    before: tuple[str, str, str, int] | None = None
    through = 0
    for play in plays:
        if play["season_type"] != "REG" or not play["week"].isdecimal():
            continue
        through = max(through, int(play["week"]))
        week = games.setdefault(play["week"], {})
        for side in ("home", "away"):
            score = _number(play[f"{side}_score"])
            if score is not None:
                week.setdefault(club(play[f"{side}_team"]), Game()).points = int(score)
        if not _is_snap(play):
            continue  # timeouts and flags between two snaps don't break the pair
        game = week.setdefault(club(play["posteam"]), Game())
        _add(game, play, positions)
        now = _clock(play)
        if now is not None and before is not None and now[:3] == before[:3]:
            gap = before[3] - now[3]
            if 0 < gap <= LONGEST_GAP:
                game.gaps += 1
                game.gap_seconds += gap
        before = now
    kept = {
        week: {code: {f.name: getattr(g, f.name) for f in fields(Game)} for code, g in by.items()}
        for week, by in games.items()
    }
    return {"through": through, "games": kept}


def fetch(season: int, seen: str | None) -> dict[str, Any] | None:
    return download(
        season,
        COLUMNS,
        lambda plays, roster: count(
            plays, {r["gsis_id"]: r.get("position") or "" for r in roster if r.get("gsis_id")}
        ),
        seen,
    )


@dataclass(frozen=True)
class Figures:
    """A club over some games. ``None``: nothing to work it out from."""

    games: int
    plays: float
    pace: float | None
    """Seconds between plays while close: less is faster."""
    pass_share: float
    over_expected: float | None
    points: float
    sacks: float
    wr_share: float | None
    te_share: float | None
    rb_share: float | None
    first_back_share: float | None


def _percent(part: int, of: int) -> float | None:
    return None if of == 0 else round(100 * part / of, 1)


def figures(games: Sequence[Mapping[str, Any]]) -> Figures:
    def total(name: str) -> Any:
        return sum(g[name] for g in games)

    targets = {where: sum(g["targets"].get(where, 0) for g in games) for where in _TARGETED}
    thrown = sum(sum(g["targets"].values()) for g in games)
    backs: dict[str, int] = {}
    for game in games:
        for runner, carries in game["backs"].items():
            backs[runner] = backs.get(runner, 0) + carries
    plays, gaps, judged = total("plays"), total("gaps"), total("judged")
    return Figures(
        games=len(games),
        plays=round(plays / len(games), 1),
        pace=None if gaps == 0 else round(total("gap_seconds") / gaps, 1),
        pass_share=_percent(total("passes"), plays) or 0.0,
        over_expected=None if judged == 0 else round(total("over_expected") / judged, 1),
        points=round(total("points") / len(games), 1),
        sacks=round(total("sacks") / len(games), 1),
        wr_share=_percent(targets["WR"], thrown),
        te_share=_percent(targets["TE"], thrown),
        rb_share=_percent(targets["RB"], thrown),
        first_back_share=_percent(max(backs.values(), default=0), total("carries")),
    )


def by_club(kept: Mapping[str, Any]) -> dict[str, tuple[Figures, Figures]]:
    """Each club's season and its last :data:`RECENT` games."""
    played: dict[str, list[Mapping[str, Any]]] = {}
    for number in sorted(kept["games"], key=int):
        for code, game in kept["games"][number].items():
            if game["plays"]:
                played.setdefault(code, []).append(game)
    return {code: (figures(all_), figures(all_[-RECENT:])) for code, all_ in played.items()}


_SENTENCES: tuple[tuple[str, str, str], ...] = (
    # field, when the club has the most, when it has the least
    (
        "over_expected",
        "Passes more for the spot than any other team.",
        "Runs more for the spot than any other team.",
    ),
    (
        "pace",
        "Slowest between plays in close games.",
        "Fastest between plays in close games.",
    ),
    ("plays", "Runs the most plays a game.", "Runs the fewest plays a game."),
    ("points", "Scores the most points a game.", "Scores the fewest points a game."),
    ("sacks", "Takes the most sacks a game.", "Takes the fewest sacks a game."),
    (
        "te_share",
        "Throws to tight ends more than any other team.",
        "Throws to tight ends less than any other team.",
    ),
    (
        "rb_share",
        "Throws to running backs more than any other team.",
        "Throws to running backs less than any other team.",
    ),
    (
        "first_back_share",
        "Leans on one running back more than any other team.",
        "Splits its carries more than any other team.",
    ),
)


def sentences(clubs: Mapping[str, Figures]) -> dict[str, str]:
    """One line for each club that is first or last in something; none for the middle."""
    said: dict[str, str] = {}
    for name, most, least in _SENTENCES:
        known = [(v, code) for code, f in clubs.items() if (v := getattr(f, name)) is not None]
        if len(known) < 3:
            continue
        for value, words in ((max(known)[0], most), (min(known)[0], least)):
            holders = [code for v, code in known if v == value]
            if len(holders) == 1:
                said.setdefault(holders[0], words)
    return said
