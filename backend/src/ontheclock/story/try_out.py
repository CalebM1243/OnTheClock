"""``ontheclock story try``: made-up weeks written by each model, so the owner can read
them and see how often the checker turns a part down and what it really cost, before
turning the writing on (docs/STORY.md). **This spends money** on the owner's own key."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import anthropic

from ontheclock.domain.enums import Position
from ontheclock.research.costs import LIST_PRICES, PriceList, dollars
from ontheclock.story.facts import WeekFacts, story_of
from ontheclock.story.writer import LIMITS, STYLES, StoryWriter
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.whatif import Game, Schedule
from ontheclock.waivers.replay import lineup_seats

MODELS = ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6")
WEEKS = 10
SEATS = ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF")
ROSTER = ("QB", "RB", "RB", "WR", "WR", "TE", "RB", "K", "DEF", "RB", "WR", "WR", "TE")
"""The first nine start."""
TEAMS = (
    "Gridiron Goats",
    "Fourth and Long",
    "The Waiver Wire",
    "Sunday Scaries",
    "Bench Mob",
    "Hail Marys",
    "Red Zone Rangers",
    "Punt Intended",
    "Sofa Scouts",
    "Late Round Heroes",
)


def made_up_weeks(seed: int = 1) -> list[WeekFacts]:
    """Ten finished weeks of a ten-team league that never existed."""
    rng = random.Random(seed)  # noqa: S311 - made-up scores
    positions: dict[str, Position] = {}
    owned: dict[int, list[str]] = {}
    for team in range(1, len(TEAMS) + 1):
        owned[team] = [str(100 * team + k) for k in range(len(ROSTER))]
        positions.update((p, Position(pos)) for p, pos in zip(owned[team], ROSTER, strict=True))
    points = {
        week: {p: round(rng.uniform(0, 28), 1) for p in positions} for week in range(1, WEEKS + 1)
    }
    ring = list(owned)
    games: list[Game] = []
    for week in points:
        for a, b in zip(ring[: len(ring) // 2], reversed(ring[len(ring) // 2 :]), strict=True):
            scores = [
                round(sum(points[week][p] for p in owned[t][: len(SEATS)]), 1) for t in (a, b)
            ]
            games.append(Game(week, a, b, *scores))
        ring = [ring[0], ring[-1], *ring[1:-1]]
    data = SeasonData(
        lineup_seats(list(SEATS)),
        positions,
        {w: {t: frozenset(ps) for t, ps in owned.items()} for w in points},
        points,
        {w: {} for w in points},
        {w: {t: frozenset(ps[: len(SEATS)]) for t, ps in owned.items()} for w in points},
    )
    book = story_of(
        data,
        Schedule(tuple(games), WEEKS + 4, 6),
        {p: f"Player {p}" for p in positions},
        dict(enumerate(TEAMS, start=1)),
        season=2026,
        finished_through=WEEKS,
    )
    return [book.weeks[w] for w in sorted(book.weeks)]


@dataclass
class Tally:
    model: str
    weeks: int = 0
    parts: int = 0
    failed: int = 0
    errors: int = 0
    cost: Decimal = Decimal(0)

    def line(self) -> str:
        rate = f"{100 * self.failed / self.parts:.1f}%" if self.parts else "none read"
        each = dollars(self.cost / self.weeks) if self.weeks else "-"
        return (
            f"{self.model}: {self.weeks} weeks, parts turned down {self.failed} of "
            f"{self.parts} ({rate}), {self.errors} without a usable reply, "
            f"cost {dollars(self.cost)} ({each} a week)"
        )


def most(models: Sequence[str], weeks: int, prices: PriceList = LIST_PRICES) -> Decimal:
    """What the run could cost at the very most."""
    return sum((prices.ceiling(m, LIMITS) * weeks for m in models), Decimal(0))


async def try_out(
    client: anthropic.AsyncAnthropic,
    out: Path,
    *,
    models: Sequence[str],
    weeks: int,
    cap: Decimal,
    prices: PriceList = LIST_PRICES,
) -> list[Tally]:
    """Write ``weeks`` made-up weeks with each model into ``out``, styles taking turns.
    A request that could pass ``cap`` is not sent."""
    seasons = made_up_weeks()[:weeks]
    tallies = [Tally(m) for m in models]
    spent = Decimal(0)
    for tally in tallies:
        out.joinpath(tally.model).mkdir(parents=True, exist_ok=True)
        writer = StoryWriter(client, None, prices, out / tally.model, model=tally.model)
        for i, facts in enumerate(seasons):
            if spent + prices.ceiling(tally.model, LIMITS) > cap:
                break
            style = STYLES[i % len(STYLES)]
            trial = await writer.try_once(facts, style)
            spent += trial.cost
            tally.weeks += 1
            tally.parts += trial.parts
            tally.failed += trial.failed
            tally.errors += bool(trial.error)
            tally.cost += trial.cost
            turned = "\n".join(f"- {w}" for w in trial.wrong) or "- none"
            text = trial.reply or trial.error
            out.joinpath(tally.model, f"week-{facts.week:02d}-{style}.md").write_text(
                f"{text}\n\nTurned down by the checker:\n{turned}\n", encoding="utf-8"
            )
    summary = "\n".join(t.line() for t in tallies)
    out.joinpath("SUMMARY.txt").write_text(summary + "\n", encoding="utf-8")
    return tallies
