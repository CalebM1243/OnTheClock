"""What a playoff week means for one team (issue #1317): the round, a bye, or out.

Only the words change, never the advice. Where the bracket can't be trusted to say it
(two-week rounds, a week it wasn't read for), there is no label."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.lineups.league import LineupWeek, Playoffs
from ontheclock.playoffodds.bracket import field_from_sleeper, round_name
from ontheclock.playoffodds.store import KeptOdds
from ontheclock.playoffodds.title import BracketReport

log = logging.getLogger(__name__)
WAIT_SECONDS = 6.0
"""The longest a lineup answer waits for the bracket; the read carries on for next time."""


def playoffs_of(bracket: BracketReport | None, team: int, week: int) -> Playoffs | None:
    """``team``'s week ``week`` in ``bracket``; ``None`` when no label would be sure."""
    if bracket is None or bracket.two_week or bracket.week != week or bracket.round == "done":
        return None
    mine = next((t for t in bracket.teams if t.team == team), None)
    if mine is None:
        return None
    # Somebody lost in a round before this one, so this isn't the first.
    first = all(t.out_round is None for t in bracket.teams)
    return _label(
        bracket.round, still_in=mine.state == "in", opponent=mine.opponent, first_round=first
    )


def _label(
    round_: str, *, still_in: bool, opponent: int | None, first_round: bool
) -> Playoffs | None:
    state: Literal["in", "bye", "out"] = "out"
    if still_in:
        state = "bye" if opponent is None else "in"
    if state == "bye" and not first_round:
        # Only the first round has byes: this opponent isn't known yet. A bye sends no
        # lineup message to the phone, so one that is wrong would cost a semifinal.
        return None
    return Playoffs(round_, state, round_ == "final")


@dataclass(frozen=True)
class PlayoffWeek:
    """A week of a league's playoffs, from the settings and rosters a lineup has read."""

    settings: Mapping[str, float]
    teams: Collection[int]
    """Every roster number in the league."""
    week: int

    @property
    def round_index(self) -> int:
        """The round being played (0 is the first) where every round is one week."""
        return self.week - int(self.settings.get("playoff_week_start", 0))

    @property
    def field(self) -> int:
        """How many teams make the playoffs."""
        return min(int(self.settings.get("playoff_teams", 0)), len(self.teams))

    @property
    def rounds(self) -> int:
        return math.ceil(math.log2(self.field)) if self.field > 1 else 0

    @property
    def two_week(self) -> bool:
        """The round lasts two weeks: every round of a league set so, or only the final."""
        kind = self.settings.get("playoff_round_type", 0)
        return kind == 2 or (kind == 1 and self.round_index >= self.rounds - 1)


def playoffs_from_games(raw: object, team: int, at: PlayoffWeek) -> Playoffs | None:
    """``team``'s label from the league's own bracket (``winners_bracket``) and nothing
    else: the same as :func:`playoffs_of` gives after reading every week of the season.
    ``None`` where only the scores could tell: a bracket that isn't readable, one that
    still shows an earlier round, or a round not fully drawn. They are a call for every week, and on a playoff Sunday
    that is what every lineup would then wait for."""
    try:
        # Seeds only break ties and pair a round not yet drawn, neither of which is
        # asked for here, so the teams' order doesn't matter.
        parsed = field_from_sleeper(
            raw, seed={t: i for i, t in enumerate(at.teams)}, reseed=False, week_counts=()
        )
    except ValueError:
        return None
    field = parsed.field
    if field is None:
        return None  # the final is decided
    if field.rounds != at.rounds or field.round_index != at.round_index:
        return None  # it is behind, or not the bracket the settings describe
    if len(field.teams()) + len(parsed.out) != at.field:
        # A reseeding league's next round is drawn only once the last one is over: until
        # then it doesn't list everybody who is still in.
        return None
    if team not in at.teams:
        return None
    pair = next(((g.a, g.b) for g in field.games if team in (g.a, g.b)), (None, None))
    return _label(
        round_name(field),
        still_in=team in field.teams(),
        opponent=pair[1] if pair[0] == team else pair[0],
        first_round=field.round_index == 0,
    )


def with_espn_playoffs(week: LineupWeek, kept: KeptOdds | None) -> LineupWeek:
    """An ESPN week with its label, from the bracket of the history the extension last
    sent; unchanged when there is none for this season."""
    if kept is None or kept.season != week.season or not week.mine.team_id.isdecimal():
        return week
    found = playoffs_of(kept.report.bracket, int(week.mine.team_id), week.week)
    return week if found is None else replace(week, playoffs=found)


class Brackets:
    """Sleeper leagues' playoff labels, from the league's bracket alone: one call."""

    def __init__(self, client: SleeperClient) -> None:
        self._client = client
        self._running: set[asyncio.Task[object]] = set()

    async def label(self, league_id: str, team: int, at: PlayoffWeek) -> Playoffs | None:
        if at.two_week:
            return None
        task = asyncio.create_task(self._read(league_id))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        try:
            return playoffs_from_games(
                await asyncio.wait_for(asyncio.shield(task), WAIT_SECONDS), team, at
            )
        except TimeoutError:
            return None

    async def _read(self, league_id: str) -> object:
        """The bracket, or ``None``: a label is never a reason for a lineup to fail."""
        try:
            return await self._client.get_raw(f"/league/{league_id}/winners_bracket")
        except AdapterError as exc:
            log.info("no bracket for a lineup (%s)", type(exc).__name__)
            return None
