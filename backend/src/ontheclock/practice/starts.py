"""Ways to start a draft, compared from the person's own spot (issue #3230).

"And if I open with a receiver?": the picks before the person's turn are drawn as a
practice draft draws them, then the whole-draft planner's own playthrough
(:func:`ontheclock.recommend.planner.play_options`) finishes the draft once for each
opening, against the same room and the same drawn weeks. One such beginning would color
every opening, so there are :data:`BEGINNINGS` of them.

The planner was tested for snake redrafts only, so nothing else is compared.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import numpy as np

from ontheclock.domain.enums import Position
from ontheclock.practice.drafts import PracticeError
from ontheclock.prediction.simulate import SimulationStopped
from ontheclock.sessions.planning import board_inputs, not_planned

if TYPE_CHECKING:
    from ontheclock.domain.models import DraftContext
    from ontheclock.engine import DraftEngine
    from ontheclock.practice.drafts import PracticeDraft
    from ontheclock.recommend.planner import PlanInputs
    from ontheclock.sessions.advice import Inputs
    from ontheclock.valuation.value import Adjusted

BEGINNINGS = 24
"""Drafts whose first picks are drawn anew."""
TRIES = 16
"""Ways each of them is played to its end."""
ROUNDS = 6
"""Rounds of the person's that are told."""
NAMES = 3
"""Players told for each of those picks."""

Opening = Literal["QB", "RB", "WR", "TE", "player"]
OPENINGS: tuple[Opening, ...] = ("RB", "WR", "TE", "QB")


@dataclass(frozen=True)
class Question:
    player_id: str | None = None
    """One player the person named (Sleeper's id), as a fifth way to start."""
    after: Opening | None = None
    """The first pick, already chosen: the second is compared."""


@dataclass(frozen=True)
class Who:
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None


@dataclass(frozen=True)
class Turn:
    """One of the person's picks, counted over the tries of a beginning (or of all)."""

    pick_no: int
    round: int
    taken: Counter[str]
    """Player key: in how many tries they took him."""


@dataclass(frozen=True)
class Beginning:
    """One beginning, played on from every opening that was there."""

    points: Mapping[Opening, float]
    """The finished team's season points, the mean of the tries."""
    turns: Mapping[Opening, tuple[Turn, ...]]
    players: Mapping[str, Who]


@dataclass(frozen=True)
class Start:
    """What an opening came to."""

    opening: Opening
    there: int
    """In how many of the beginnings it could be taken."""
    behind: float | None
    """Season points behind the best opening; ``None``: it never could be taken."""
    turns: tuple[Turn, ...]


def why_not(context: DraftContext) -> str | None:
    """Why this draft's openings can't be compared, in a sentence; ``None``: they can."""
    kind = not_planned(context)
    return None if kind is None else f"We can't compare ways to start in {kind} yet."


class _GoneError(Exception):
    """The player named for the first pick is not there."""


def _pick(inputs: PlanInputs, opening: Opening, player_id: str | None) -> int | None:
    """The board index an opening takes: the best one left of its position, or the
    player named. ``None``: there is none, or the team may have no more of them."""
    from ontheclock.recommend import planner

    if opening == "player":
        key = f"sleeper:{player_id}"
        return inputs.board_ids.index(key) if key in inputs.board_ids else None
    number = planner.POSITIONS.index(Position(opening))
    there = np.flatnonzero(inputs.board_pos == number)
    return int(there[0]) if len(there) and inputs.room[number] > 0 else None


def play(
    draft: PracticeDraft,
    question: Question,
    inputs: Inputs,
    rng: np.random.Generator,
    stopped: Callable[[], bool],
) -> Beginning | None:
    """One beginning, on the caller's thread; ``None`` once ``stopped`` says so, to be
    asked again. No opening in it: the first pick asked for was gone.
    :class:`PracticeError`: the draft ends before the pick to compare."""
    from ontheclock.recommend import planner

    store, payload, researched = inputs
    context = draft.context
    baselines = store.board(payload, context.scoring).baselines
    findings = tuple(researched.findings) if researched is not None else ()
    me = draft.me.platform_id
    opened: list[tuple[Turn, Who]] = []

    def first(engine: DraftEngine) -> str:
        assert question.after is not None  # noqa: S101 - asked for the second turn only
        board, there = board_inputs(engine, me, baselines, findings, None)
        j = _pick(board, question.after, question.player_id)
        if j is None:
            raise _GoneError
        key = board.board_ids[j]
        (turn,) = _turns(context, board, np.full((TRIES, 1), j))
        opened.append((turn, _who(key, there[key])))
        return key.split(":", 1)[-1]

    try:
        if not draft.to_turn(0 if question.after is None else 1, first, stopped):
            if draft.engine.on_the_clock() is None:
                # Nothing was stopped, so asking again would end the same way.
                raise PracticeError("You have no second pick in this draft to compare.")
            return None
    except _GoneError:
        return Beginning({}, {}, {})
    board, there = board_inputs(draft.engine, me, baselines, findings, None)
    openings = OPENINGS
    if question.player_id is not None and question.after is None:
        openings = (*OPENINGS, "player")
    options = {o: j for o in openings if (j := _pick(board, o, question.player_id)) is not None}
    try:
        ids, taken = draft.room_to_the_end(TRIES, rng, stopped)
        played = planner.play_options(
            board, planner.taken_on_board(board, ids, taken), rng,
            list(dict.fromkeys(options.values())), stopped,
        )  # fmt: skip
    except (SimulationStopped, planner.PlanStopped):
        return None
    turns = {o: _turns(context, board, played[j][1]) for o, j in options.items()}
    known = {key for told in turns.values() for turn in told for key in turn.taken}
    players = {key: _who(key, there[key]) for key in known}
    players |= {key: who for turn, who in opened for key in turn.taken}
    return Beginning(
        points={o: float(played[j][0].mean()) for o, j in options.items()},
        turns={o: (*(turn for turn, _ in opened), *told) for o, told in turns.items()},
        players=players,
    )


def _who(key: str, player: Adjusted) -> Who:
    his = player.baseline
    return Who(
        player_id=key.split(":", 1)[-1],
        name=his.name,
        position=None if his.position is None else his.position.value,
        nfl_team=his.nfl_team,
    )


def _turns(context: DraftContext, board: PlanInputs, path: np.ndarray) -> tuple[Turn, ...]:
    out: list[Turn] = []
    for k, pick_no in zip(range(path.shape[1]), board.picks, strict=False):
        at = context.position_of(int(pick_no))
        if at.round > ROUNDS:
            break
        taken = Counter(board.board_ids[int(j)] for j in path[:, k] if j >= 0)
        out.append(Turn(int(pick_no), at.round, taken))
    return tuple(out)


def compared(beginnings: Sequence[Beginning], question: Question) -> tuple[Start, ...]:
    """Every opening against the best one, the best first. Openings are compared only
    over beginnings both could be taken in."""
    openings = OPENINGS
    if question.player_id is not None and question.after is None:
        openings = (*OPENINGS, "player")
    there = {o: [b for b in beginnings if o in b.points] for o in openings}
    most = max((len(found) for found in there.values()), default=0)
    if most == 0:
        return tuple(Start(o, 0, None, ()) for o in openings)
    # The yardstick is an opening that was there every time any was.
    base = next(o for o in openings if len(there[o]) == most)
    against = {
        o: float(np.mean([b.points[o] - b.points[base] for b in both]))
        for o, found in there.items()
        if (both := [b for b in found if base in b.points])
    }
    best = max(against.values())
    starts = [
        Start(
            opening=o,
            there=len(there[o]),
            behind=best - against[o] if o in against else None,
            turns=_together([b.turns[o] for b in there[o]]),
        )
        for o in openings
    ]
    return tuple(sorted(starts, key=lambda s: (s.behind is None, s.behind or 0.0)))


def _together(tries: Sequence[tuple[Turn, ...]]) -> tuple[Turn, ...]:
    """The same picks of several beginnings, added up."""
    out: dict[int, Turn] = {}
    for turn in (t for one in tries for t in one):
        have = out.get(turn.pick_no)
        taken = turn.taken if have is None else have.taken + turn.taken
        out[turn.pick_no] = Turn(turn.pick_no, turn.round, taken)
    return tuple(out[n] for n in sorted(out))


__all__ = [
    "BEGINNINGS", "NAMES", "OPENINGS", "ROUNDS", "TRIES",
    "Beginning", "Opening", "Question", "Start", "Turn", "Who", "compared", "play", "why_not",
]  # fmt: skip
