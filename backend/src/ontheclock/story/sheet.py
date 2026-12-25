"""The fact sheet a model writes from: one week's facts with every team and player behind a
token, so no name a person typed (and no name at all) leaves the server.

:func:`fact_sheet` also says, for each game and for the week, which tokens and numbers its
texts may use; :func:`fill` puts the names back.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ontheclock.story.builtin import short_names
from ontheclock.story.check import TOKEN, allowed_number
from ontheclock.story.facts import GameFacts, PlayerLine, Record, SideFacts, WeekFacts

STARTERS = 4
BENCH = 3
MEETINGS = "meetings_after_this_game"
"""A game's head-to-head record; the one part that can come after the week's own read."""


@dataclass
class Allowed:
    tokens: set[str] = field(default_factory=set)
    numbers: set[Decimal] = field(default_factory=set)

    def number(self, value: float | int) -> str:
        self.numbers |= allowed_number(value)
        return f"{value:.1f}" if isinstance(value, float) else str(value)

    def join(self, other: Allowed) -> None:
        self.tokens |= other.tokens
        self.numbers |= other.numbers


@dataclass(frozen=True)
class Sheet:
    facts: Mapping[str, Any]
    """What is sent: no team or player name in it."""
    games: tuple[Allowed, ...]
    """What each game's texts may use, in the order of ``WeekFacts.games``."""
    week: Allowed
    """What the week's headline, watch line and chat copy may use."""
    names: Mapping[str, str]
    """Token -> the name shown."""


def fill(text: str, names: Mapping[str, str]) -> str:
    """The text with its names in. An unknown token stays (the check refuses it first)."""
    return TOKEN.sub(lambda m: names.get(m.group(), m.group()), text)


class _Maker:
    def __init__(self, facts: WeekFacts) -> None:
        self.team_names = short_names(facts)
        self.names: dict[str, str] = {}
        self.players: dict[str, str] = {}

    def team(self, team: int, allowed: Allowed) -> str:
        token = f"[T{team}]"
        self.names[token] = self.team_names.get(team, f"Team {team}")
        allowed.tokens.add(token)
        return token

    def player(self, name: str, allowed: Allowed) -> str:
        token = self.players.get(name)
        if token is None:
            token = self.players[name] = f"[P{len(self.players) + 1}]"
            self.names[token] = name
        allowed.tokens.add(token)
        return token

    def line(self, p: PlayerLine, allowed: Allowed) -> dict[str, str]:
        return {
            "player": self.player(p.name, allowed),
            "position": p.position or "",
            "points": allowed.number(p.points),
        }

    def record(self, r: Record | None, allowed: Allowed) -> str:
        if r is None:
            return ""
        parts = [allowed.number(r.wins), allowed.number(r.losses)]
        if r.ties:
            parts.append(allowed.number(r.ties))
        return "-".join(parts)

    def side(self, s: SideFacts, allowed: Allowed) -> dict[str, Any]:
        out: dict[str, Any] = {
            "team": self.team(s.team, allowed),
            "points": allowed.number(s.points),
            "record": self.record(s.record, allowed),
            "top_starters": [self.line(p, allowed) for p in s.starters[:STARTERS]],
            "top_bench": [self.line(p, allowed) for p in s.bench[:BENCH]],
        }
        if s.left_on_bench:
            out["left_on_bench"] = allowed.number(s.left_on_bench)
        if s.swap is not None:
            out["best_swap"] = {
                "benched": self.line(s.swap.into, allowed),
                "started": self.line(s.swap.out, allowed),
                "gain": allowed.number(s.swap.gain),
                "would_have_won": s.swap.flips,
            }
        return out

    def game(self, g: GameFacts, allowed: Allowed) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tie": g.winner is None,
            "winner": self.side(g.first, allowed),
            "loser": self.side(g.second, allowed),
            "margin": allowed.number(g.margin),
        }
        if g.series is not None:
            s = g.series
            out[MEETINGS] = {
                "winner_wins": allowed.number(s.first_wins),
                "loser_wins": allowed.number(s.second_wins),
                "losing_run_ended": allowed.number(s.ended_run),
                "winner_run_now": allowed.number(max(s.run_after, 0)),
            }
        return out


def fact_sheet(facts: WeekFacts) -> Sheet:
    maker = _Maker(facts)
    week = Allowed()
    base = {"week": week.number(facts.week), "season": week.number(facts.season)}
    games: list[dict[str, Any]] = []
    per_game: list[Allowed] = []
    for i, g in enumerate(facts.games):
        allowed = Allowed()
        allowed.number(facts.week)
        games.append({"game": i, **maker.game(g, allowed)})
        per_game.append(allowed)
        week.join(allowed)
    awards = [
        {
            "award": a.kind,
            "entries": [
                {
                    "team": maker.team(e.team, week),
                    "points": week.number(e.points),
                    **({} if e.player is None else {"player": maker.player(e.player, week)}),
                    **({} if e.count is None else {"other_teams": week.number(e.count)}),
                }
                for e in a.entries
            ],
        }
        for a in facts.awards
    ]
    coming = [
        {
            "first": maker.team(n.first, week),
            "second": maker.team(n.second, week),
            "first_record": maker.record(n.first_record, week),
            "second_record": maker.record(n.second_record, week),
        }
        for n in facts.next_games
    ]
    if coming:
        week.number(facts.week + 1)
    sent = {
        **base,
        "playoffs": facts.playoff,
        "games": games,
        "awards": awards,
        "next_week_games": coming,
    }
    return Sheet(sent, tuple(per_game), week, maker.names)


__all__ = ["MEETINGS", "Allowed", "Sheet", "fact_sheet", "fill"]
