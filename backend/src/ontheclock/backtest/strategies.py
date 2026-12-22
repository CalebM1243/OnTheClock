"""The ways a seat can draft in a backtest.

* :class:`AdpDrafter`: the best player by ADP, with the guard rails an auto-draft has
  (no kicker or defense until the last picks, no third quarterback or tight end in a
  one-QB, one-TE league, and the last picks go to starting slots still open). It is
  the "just take the best available" baseline the advice has to beat.
* :class:`AdviceDrafter`: the first option of our live advice
  (:func:`ontheclock.recommend.live.advise_draft`), from the projections and, if a
  pick model is given, the same availability predictions the live draft uses.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

import numpy as np

from ontheclock.backtest.replay import Ranking
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import PlayerRef, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.lineup import fill_lineup
from ontheclock.prediction.live import LivePredictor, RebuildMemo
from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.picks import AdviceSettings
from ontheclock.recommend.team import TeamSettings
from ontheclock.valuation.value import Baseline

_LATE_ONLY = (Position.K, Position.DEF)


def position_caps(roster: RosterRequirements) -> dict[Position, int]:
    """The most of a position the ADP drafter takes: kickers and defenses only for
    their own slots, one quarterback and tight end more than can start (a superflex
    slot counts as a quarterback slot), running backs and receivers without limit."""
    slots = roster.slots
    caps = {
        Position.K: slots.get(RosterSlot.K, 0),
        Position.DEF: slots.get(RosterSlot.DEF, 0),
        Position.QB: slots.get(RosterSlot.QB, 0) + slots.get(RosterSlot.SUPER_FLEX, 0) + 1,
        Position.TE: slots.get(RosterSlot.TE, 0) + 1,
    }
    for position, limit in roster.position_limits.items():
        caps[position] = min(caps.get(position, limit), limit)
    return caps


class AdpDrafter:
    """Best available by ADP, with auto-draft guard rails."""

    def __init__(self, ranking: Ranking, players: Mapping[str, PlayerRef]) -> None:
        self.ranking = ranking
        self.players = players

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        roster = engine.context.roster
        team = engine.team(manager)
        held = [entry.player.position for entry in team.entries]
        counts = Counter(held)
        fill = fill_lineup(roster, held)
        picks_left = sum(1 for pick in engine.remaining_picks() if pick.manager_id == manager)
        caps = position_caps(roster)
        late_open = sum(fill.open_dedicated_slots_for(position) for position in _LATE_ONLY)
        must_start = picks_left <= fill.open_starters
        taken = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()} | gone

        def allowed(player_id: str) -> bool:
            player = self.players.get(player_id)
            if player is None or player.position is None:
                return False
            position = player.position
            if counts[position] >= caps.get(position, picks_left + len(held)):
                return False
            if must_start:
                return fill.open_starting_slots_for(position) > 0
            if position in _LATE_ONLY:
                return picks_left <= late_open
            return True

        choice = self.ranking.best(taken, allow=allowed)
        if choice is None:  # nothing passes the rails: the best of anyone left
            choice = self.ranking.best(taken, allow=self.players.__contains__)
        if choice is None:
            raise LookupError("no player left to take")
        return self.players[choice]


class AdviceDrafter:
    """The advice's first option."""

    def __init__(
        self,
        baselines: Sequence[Baseline],
        players: Mapping[str, PlayerRef],
        fallback: AdpDrafter,
        *,
        predictor: LivePredictor | None = None,
        rng: np.random.Generator | None = None,
        settings: AdviceSettings | None = None,
        team: TeamSettings | None = None,
        keep_turns: bool = False,
    ) -> None:
        self.baselines = baselines
        self.players = players
        self.fallback = fallback
        self.predictor = predictor
        self.rng = rng
        self.settings = settings
        self.team = team
        self._memo = RebuildMemo()
        self.fell_back = 0
        """Picks the advice had no option for, made by the ADP drafter instead."""
        self.would_last: dict[str, float] = {}
        """Per player taken on the advice's word (platform id): the chance the advice
        was told he would still be there at the team's next turn (see ``Option.stays``).
        Without odds, nothing."""
        self.turns: list[dict[str, tuple[float, float | None]]] | None = [] if keep_turns else None
        """With ``keep_turns``: per pick, in order, each option the advice listed (by
        platform id): what he would add to the team (``Option.team_value``) and how far
        his score fell below the best option's (``Option.behind_best``, ``None`` past
        the look ahead). Empty when the advice had no option. The draft rewind shows
        these beside the real picks."""

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        report = None
        if self.predictor is not None:
            report = self.predictor.predict(engine, manager, rng=self.rng, memo=self._memo)
        baselines = self.baselines
        if gone:
            baselines = [b for b in baselines if b.player_id.removeprefix("sleeper:") not in gone]
        advice = advise_draft(
            engine, manager, baselines, report=report, settings=self.settings, team=self.team
        )
        if self.turns is not None:
            self.turns.append(
                {
                    o.player_id.removeprefix("sleeper:"): (o.team_value, o.behind_best)
                    for o in advice.advice.options
                }
            )
        for option in advice.advice.options:
            player = self.players.get(option.player_id.removeprefix("sleeper:"))
            if player is not None:
                if option.stays is not None:
                    self.would_last[player.platform_id] = option.stays
                return player
        self.fell_back += 1
        return self.fallback.choose(engine, manager, gone)
