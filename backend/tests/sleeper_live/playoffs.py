"""The made-up league's playoffs, with 4, 6 or 8 teams, byes, reseeding and long finals:
its bracket as Sleeper shows it, worked out apart from the code under test."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from ontheclock.backtest.season import bracket_order
from tests.sleeper_live import fake_leagues as twin


@dataclass(frozen=True)
class Case:
    teams: int
    week: int
    start: int = 15
    two_week_final: bool = False
    reseed: bool = False
    weird: bool = False
    """The league's first round doesn't follow the seeds (1 plays 2, 3 plays 4)."""

    @property
    def rounds(self) -> int:
        return {4: 2, 6: 3, 8: 3}[self.teams]

    def weeks_of(self, round_: int) -> range:
        long = self.two_week_final and round_ == self.rounds - 1
        return range(self.start + round_, self.start + round_ + (2 if long else 1))


def seeded(start: int) -> list[int]:
    """Roster ids, best first, on the regular season (the weeks before ``start``)."""

    def record(team: int) -> tuple[int, float]:
        weeks = range(1, start)
        wins = sum(twin._score(team, w) > twin._score(twin._opponent(team, w), w) for w in weeks)
        return wins, round(sum(twin._score(team, w) for w in weeks), 2)

    return [t + 1 for t in sorted(range(twin.TEAMS), key=record, reverse=True)]


@dataclass
class Game:
    round: int
    number: int
    teams: list[int | None]
    feeds: list[int | None] = field(default_factory=lambda: [None, None])
    winner: int | None = None


def bracket(case: Case) -> list[Game]:
    """The league's bracket as it stands, worked out apart from the code under test."""
    seeds = seeded(case.start)
    rank = {team: i for i, team in enumerate(seeds)}
    order = bracket_order(1 << case.rounds)
    if case.weird:
        order = [0, 1, 2, 3]
    # (team or None, the game it comes from or None)
    sides: list[tuple[int | None, int | None] | None] = [
        (seeds[s], None) if s < case.teams else None for s in order
    ]
    games: list[Game] = []
    for round_ in range(case.rounds):
        coming = [s for s in sides if s is not None]
        if case.reseed and round_ and all(s[0] is not None for s in coming):
            coming.sort(key=lambda s: rank[s[0]])  # type: ignore[index]
            pairs = [(coming[i], coming[-1 - i]) for i in range(len(coming) // 2)]
        else:
            pairs = list(zip(sides[::2], sides[1::2], strict=True))  # type: ignore[arg-type]
        ahead: list[tuple[int | None, int | None] | None] = []
        for a, b in pairs:
            if a is None or b is None:
                ahead.append(a or b)
                continue
            game = Game(round_, len(games) + 1, [a[0], b[0]], [a[1], b[1]])
            span = case.weeks_of(round_)
            if span.stop <= case.week and a[0] is not None and b[0] is not None:
                total = {t: sum(twin._score(t - 1, w) for w in span) for t in (a[0], b[0])}
                game.winner = max(total, key=lambda t: (total[t], -rank[t]))
            games.append(game)
            ahead.append((game.winner, game.number))
        sides = ahead
    return games


def sleeper_bracket(case: Case) -> list[dict[str, Any]]:
    games = bracket(case)
    out = []
    for game in games:
        entry: dict[str, Any] = {"r": game.round + 1, "m": game.number}
        for key, team, feed in zip(("t1", "t2"), game.teams, game.feeds, strict=True):
            entry[key] = team
            if feed is not None:
                entry[f"{key}_from"] = {"w": feed}
        if game.winner is not None:
            entry["w"] = game.winner
            entry["l"] = next(t for t in game.teams if t != game.winner)
        out.append(entry)
    out[-1]["p"] = 1
    return out


def in_playoffs(case: Case, monkeypatch: pytest.MonkeyPatch) -> None:
    """Move the made-up season to ``case``'s week."""
    plain_league, plain_answer = twin.league, twin.answer

    def league(league_id: str) -> dict[str, Any]:
        found = plain_league(league_id)
        found["settings"] |= {
            "playoff_week_start": case.start,
            "playoff_teams": case.teams,
            "playoff_round_type": int(case.two_week_final),
            "playoff_seed_type": int(case.reseed),
        }
        return found

    def answer(path: str) -> Any:
        if path == f"/league/{twin.LEAGUES[0]}/winners_bracket":
            return sleeper_bracket(case)
        return plain_answer(path)

    monkeypatch.setattr(twin, "WEEK", case.week)
    monkeypatch.setattr(twin, "league", league)
    monkeypatch.setattr(twin, "answer", answer)


CASES = [
    Case(4, 15),
    Case(4, 16),
    Case(4, 17),
    Case(4, 16, start=16),
    Case(4, 17, start=16),
    Case(4, 17, two_week_final=True),
    Case(6, 15),
    Case(6, 16),
    Case(6, 17),
    Case(6, 15, reseed=True),
    Case(6, 16, reseed=True),
    Case(6, 17, reseed=True),
    Case(8, 15),
    Case(8, 16),
    Case(8, 17, reseed=True),
]
