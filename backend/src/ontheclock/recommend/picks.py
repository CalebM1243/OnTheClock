"""The options at a pick, ranked by what taking each one does for the team over this
pick and the ones after it.

For every player the team could take:

* **Team value**: what he adds to the team's strength (:mod:`ontheclock.recommend.team`).
* **Next best**: if he is taken now, what the team can expect to add with its following
  picks, turn by turn: each other player's team value on the roster as it would then
  be, weighted by the chance he is still on the board at that turn and the team
  takes him. The roster for the turn after is the one with the player who carries
  most of that expectation. Whom the team takes at a later turn is played more than
  one way, and the best total counts: the one worth most of those still there, or,
  at the first turn or two, the one it can least afford to pass on (his worth, less
  what his position will still offer a turn later). Best first alone lets a kicker
  who is about to go pass for a backup quarterback of whom five more will last, and
  so makes "the kicker now" look better than it is.
* **Score** = team value + next best. The list is ordered by it.

That is the whole wait-or-take comparison. A kicker who adds a little more than a
backup running back today still ranks below him when the kicker will almost surely be
there at the next turn and the running back will not: taking the back now and the
kicker later adds up to more. Several turns are played out because one is not enough
when several players are sure to last: with a kicker and a defense both waiting, one
turn ahead sees the kicker fill the next pick whatever happens and takes the defense
now.

The chances come from the pick predictions (``p_next`` and ``p_following`` of an
availability report, and ``p_after`` for the pick after those). A snake draft's waits
between a team's turns alternate, long and short, and at either end of the order the
short one is no wait at all. So a player's chance of lasting k turns is his chance of
lasting the first wait and his chance of lasting the second, taken in turn k times
over (without ``p_after``, the first one k times over). Two picks back to back are
one turn: the caller gives the first of them the chances for the pick after the pair
(see :func:`ontheclock.recommend.live.advise_draft`). "Every better option is gone"
treats the players' chances as independent, which they are not quite: when one
running back goes early another tends to last. It is the usual approximation, and it
errs on the side of a little too much optimism about the next pick for every option
alike.

Without predictions there is no next-best term and the options are ranked by team
value alone; the advice says so.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.recommend.team import Asset, Role, TeamModel

MAX_CANDIDATES = 5_000
MAX_AHEAD = 8
MAX_LOOK_AHEAD_WORK = 40_000
"""The most player valuations one turn of the look ahead may cost times the turns
played out: ``consider`` x ``look_at`` x turns stays within it (one turn always is
played)."""
MAX_TOO_CLOSE = 25.0
"""The widest ``AdviceSettings.too_close`` accepted, in season points."""
LATER_WEIGHT = 0.95
"""The live advice's ``AdviceSettings.later_weight`` (a judgement, not a measurement)."""
URGENT_TURNS = (0, 1)
"""The ways the look ahead plays a team's later turns: how many of the first of them
go to the player it can least afford to pass on (:func:`_urgency`), before best
first. The highest total counts. Two urgent turns cost twice the time again (each
is played out for every case of the one before) and put the same players on top in
a replayed real draft but for near ties; by urgency at every turn, a turn goes to a
player worth a point who will be gone, and every better one after him comes a turn
later."""
MAX_CASES = 3
"""How many ways a turn played by urgency can go that the look ahead follows each on
its own (:func:`_cases`)."""
MIN_CASE = 0.02
"""The chance such a way needs to be followed on its own."""
TOO_CLOSE = 1.0
"""The live advice's ``AdviceSettings.too_close``: a point over a whole season is far
less than the projections behind the scores can tell apart. Replayed on 247 real 2025
drafts with a waiver wire to fill empty slots, settling such near ties scored level
with going by score alone (+0.6 points a team [-2.9, +4.5])."""


@dataclass(frozen=True)
class Candidate:
    """A player the team could take, with the chances that he lasts."""

    asset: Asset
    p_here: float = 1.0
    """Chance he is still on the board when this pick comes (1 when it is on the clock)."""
    p_later: float | None = None
    """Chance he is still there at the team's following pick if the team passes on him
    now. ``None`` when nothing is known about it."""
    value: float | None = None
    """His risk-adjusted value over replacement, for showing beside the advice. The
    caller chooses the settings; the live advice uses this team's, which need not be
    the ones a league-wide value board was made with."""
    p_after: float | None = None
    """Chance he is still there at the team's pick after the following one if the team
    passes on him until then. ``None`` when nothing is known about it: the wait after
    the following pick is then taken to be like the wait before it."""

    def __post_init__(self) -> None:
        for name in ("p_here", "p_later", "p_after"):
            chance = getattr(self, name)
            if chance is not None and not 0 <= chance <= 1:  # (also refuses NaN)
                raise ValueError(f"{name} of {self.asset.player_id} must be between 0 and 1")

    @property
    def stays(self) -> float | None:
        """Chance he lasts to the following pick, given that he is there at this one."""
        if self.p_later is None:
            return None
        if self.p_here <= 0:
            return 0.0
        return min(1.0, self.p_later / self.p_here)

    @property
    def stays_after(self) -> float | None:
        """Chance he lasts from the following pick to the one after it, given that he
        is there at the following one (:attr:`stays` when ``p_after`` is not known)."""
        if self.p_later is None or self.p_after is None:
            return self.stays
        if self.p_later <= 0:
            return 0.0
        return min(1.0, self.p_after / self.p_later)

    def lasts(self, turns: int) -> float:
        """Chance he is still there ``turns`` of the team's turns after this pick,
        given that he is there at this one: the two waits in turn (1 without odds:
        nobody is after him)."""
        stays, after = self.stays, self.stays_after
        if stays is None or after is None:
            return 1.0
        return float(stays ** ((turns + 1) // 2) * after ** (turns // 2))


@dataclass(frozen=True)
class AdviceSettings:
    consider: int = 30
    """How many options (the best by team value) get the look ahead."""
    look_at: int = 40
    """How many other players each look ahead weighs for the following pick."""
    show: int = 60
    """The most options returned."""
    ahead: int = 8
    """How many of the team's following picks the look ahead plays out (fewer when it
    has fewer left, or when ``consider`` x ``look_at`` is so large that the work would
    pass :data:`MAX_LOOK_AHEAD_WORK`)."""

    later_weight: float = 1.0
    """What a point expected from a later turn counts for against a point today.
    Below 1 (the live advice uses :data:`LATER_WEIGHT`) the later turns count for
    less, because they rest on rougher odds: of two plans that add up the same, the
    one that takes more now is the surer. The same for every later turn, however far
    off: counted per turn waited, a defense who was sure to last five turns lost a
    quarter of his worth by waiting, and went rounds before he had to."""

    too_close: float = 0.0
    """Scores nearer than this many season points are not told apart. Of bench
    options that close, the one whose position's bench would be least crowded goes
    first, then the one who adds more today. A first backup at a position is never
    crowded. A further one is as crowded as the bench players the team would then
    have at the position, per starter it has in the position's own slots, as far as
    the wire would not replace one (with one quarterback slot, a third quarterback
    is 2 for 1 and comes after a fourth spare back, 4 for 2; a spare kicker comes
    after everyone when the wire always has a kicker). Of starters that close, the
    one who adds more today (a point today is surer than one from a later turn).
    Starters and bench options are settled apart, so within the margin a bench option
    may come out ahead of a starter who scores a fraction more (and the other way
    round); except when the team has no more picks than open starting slots: then the
    starter goes first, so that no slot is left to the waiver wire for a fraction of
    a point. This is a tie-break, not a rule about positions: one formula for every
    position, and no option moves past one that scores ``too_close`` or more above
    it. 0 ranks by score alone; the live advice uses :data:`TOO_CLOSE`. See "Near
    ties" in docs/ARCHITECTURE.md for what the replays said."""

    def __post_init__(self) -> None:
        if not 0 <= self.later_weight <= 1:  # (also refuses NaN)
            raise ValueError("later_weight must be between 0 and 1")
        if not 0 <= self.too_close <= MAX_TOO_CLOSE:  # (also refuses NaN)
            raise ValueError(f"too_close must be between 0 and {MAX_TOO_CLOSE}")
        if min(self.consider, self.look_at, self.show, self.ahead) < 1:
            raise ValueError("consider, look_at, show and ahead must be >= 1")
        if self.ahead > MAX_AHEAD:
            raise ValueError(f"ahead must be <= {MAX_AHEAD}")
        if max(self.consider, self.look_at) > 200:
            raise ValueError("consider and look_at must be <= 200 (they multiply)")


MAX_OPTION_FINDINGS = 3
MAX_FINDING_LINKS = 3
MAX_LINK_LENGTH = 500


class OptionFinding(DomainModel):
    """One research finding behind an option's numbers, for showing why. Plain text:
    a client shows it as text, never as markup."""

    criterion: str
    summary: str = Field(max_length=600)
    confidence: float = Field(ge=0, le=1)
    points_change: float
    """Its share of the change to the player's points (0.05 is 5% more), after weight
    and confidence."""
    games: float | None = None
    """The games it expects him to play, out of 17, if it said."""
    links: tuple[str, ...] = Field(default=(), max_length=MAX_FINDING_LINKS)
    """What it rests on: ``http`` and ``https`` addresses only."""


class Option(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None = None
    """His NFL team as the projections list it (``None``: a free agent or not known)."""
    points: float
    """Projected season points after the research findings."""
    value: float | None
    """Risk-adjusted value over replacement, as the caller gave it (see
    :attr:`Candidate.value`)."""
    team_value: float
    """What he adds to this team's strength."""
    role: Role
    """Whether he would start for this team or sit on its bench."""
    slot: RosterSlot | None = None
    """The starting slot he would take."""
    depth: int | None = None
    """On the bench: 1 for the first backup at his position."""
    replaces: str | None = None
    """The starter he would send to the bench, if any (a name)."""
    p_here: float = Field(ge=0, le=1)
    """Chance he is still on the board at this pick."""
    stays: float | None = Field(default=None, ge=0, le=1)
    """Chance he is still there at the team's following pick if it passes on him now.
    At the first of two back-to-back picks in live advice: at the pick after the
    pair (he is certainly there for the second of the two)."""
    next_best: float | None = None
    """Expected team value of the team's following picks if he is taken now, as many
    as the look ahead plays out (:attr:`AdviceSettings.ahead`). ``None`` when the
    look ahead was not made for him (no following pick, no predictions, or too far
    down the list)."""
    score: float
    """``team_value + next_best`` (team value alone without a look ahead)."""
    behind_best: float | None
    """How far his score is below the best option's (0 for the best). ``None`` for an
    option listed after the ones that got the look ahead: its score lacks the next
    pick, so the two cannot be compared."""
    p_top: float | None = Field(default=None, ge=0, le=1)
    """Chance he is the best option still on the board when the pick comes. ``None``
    when the pick is on the clock (then the first option is simply the best)."""
    findings: tuple[OptionFinding, ...] = Field(default=(), max_length=MAX_OPTION_FINDINGS)
    """The research findings that move his numbers most, biggest first (empty without
    research)."""


class LaterPlayer(DomainModel):
    """A player the whole-draft planner took at a later turn."""

    player_id: str
    name: str
    nfl_team: str | None = None
    times: int = Field(ge=1)
    """In how many of the runs."""


class LaterTurn(DomainModel):
    """What the team took at one of its next turns, over the planner's runs."""

    pick_no: int
    runs: int = Field(ge=1)
    """How often the rest of the draft was played out."""
    position: Position
    """The position taken most."""
    times: int = Field(ge=1)
    """In how many of the runs it was that position."""
    players: tuple[LaterPlayer, ...]
    """Its players taken most, the most first (two at most)."""


class NextPicks(DomainModel):
    """Whom the team would probably get next if it takes this option now."""

    player_id: str
    turns: tuple[LaterTurn, ...]
    """The next two turns; fewer at the end of the draft."""


class Advice(DomainModel):
    options: tuple[Option, ...]
    """Best first."""
    looked_ahead: bool
    """True if the options were compared over this pick and the following one."""
    ordered_by: Literal["advice", "planner"] = "advice"
    """What put the options in this order: the advice's own score, or the whole-draft
    planner (:mod:`ontheclock.recommend.planner`), whose options then come first."""
    why_not_ahead: str | None = None
    """When ``looked_ahead`` is false: why."""
    ruled_out: dict[Position, int] = Field(default_factory=dict)
    """Players left out because the team may not take another of their position."""
    open_slots: tuple[RosterSlot, ...] = ()
    """The team's starting slots still waiting for a pick."""
    unfilled_slots: tuple[RosterSlot, ...] = ()
    """Starting slots the team has no pick left to fill."""
    candidates: int = 0
    """How many players were weighed (``options`` holds the best of them)."""
    next_picks: tuple[NextPicks, ...] = Field(
        default=(), exclude_if=lambda v: not v, json_schema_extra={"x-omitted": True}
    )
    """For the planner's pick and each option level with it: whom the team would probably
    get at its next two turns. Left out without a plan. Shown only: it orders nothing."""


def _taken(
    pairs: Sequence[tuple[float, float]], urgency: Sequence[float] | None = None
) -> tuple[float, int | None, list[float]]:
    """What a team takes from what is still there. ``pairs`` are (worth, chance it is
    there); the one taken is the best there by worth, or by ``urgency`` (one number
    per pair) when given, and something is only taken if worth more than nothing.

    Returns the expected worth of the one taken, the index of the pair that carries
    most of that expectation (``None`` if none does), and per pair the chance that it
    is the one taken if it is there (every one ahead of it is gone)."""
    rank = [worth for worth, _ in pairs] if urgency is None else urgency
    order = sorted(range(len(pairs)), key=lambda i: (-rank[i], -pairs[i][0]))
    expected = 0.0
    all_better_gone = 1.0
    most, likeliest = 0.0, None
    chosen = [0.0] * len(pairs)
    for i in order:
        worth, chance = pairs[i]
        if all_better_gone <= 1e-9:
            break
        if worth <= 0:
            continue
        chosen[i] = all_better_gone
        part = worth * chance * all_better_gone
        expected += part
        if part > most:
            most, likeliest = part, i
        all_better_gone *= 1.0 - chance
    return expected, likeliest, chosen


def expected_best(pairs: Sequence[tuple[float, float]]) -> tuple[float, int | None]:
    """Expected worth of the best thing still there: ``pairs`` are (worth, chance it is
    there), and something is only taken if worth more than nothing. With it, the
    index of the pair that carries most of that expectation (``None`` if none does)."""
    expected, likeliest, _ = _taken(pairs)
    return expected, likeliest


def _urgency(
    pairs: Sequence[tuple[float, float]],
    positions: Sequence[Position | None],
    lasting: Sequence[float],
) -> list[float]:
    """How much each of ``pairs`` (worth, chance he is there) is worth taking at this
    turn rather than a turn later: his worth, less what his position can be expected
    to offer the team at its next turn (``lasting``: each one's chance of being there
    then).

    Passing on a player costs the team only what it could not get back a turn later.
    A backup quarterback who will be gone is no loss when five more like him will
    not be; the one kicker far above the rest is, though he adds less today. Within
    a position the order stays best first (they all give up the same)."""
    offered: dict[Position | None, float] = {}
    for position in set(positions):
        offered[position] = expected_best(
            [
                (worth, later)
                for (worth, _), where, later in zip(pairs, positions, lasting, strict=True)
                if where == position
            ]
        )[0]
    return [
        worth - offered[position] for (worth, _), position in zip(pairs, positions, strict=True)
    ]


_ANY, _STARTER, _BENCH = range(3)  # (the groups near ties are settled within)


def _with_ties_settled(
    scored: Sequence[tuple[float, int]],
    too_close: float,
    *,
    looked: Callable[[int], bool],
    of_use: Callable[[int], tuple[int, tuple[float, ...]]],
) -> list[tuple[float, int]]:
    """``scored`` (best first) with near ties settled. ``of_use`` gives an option's
    group and its standing in it. Every place in turn goes, among the best option left
    and the options of its group whose scores are within ``too_close`` of its score,
    to the one that stands highest (the best score among equals). Options of other
    groups are passed over: they keep their order among themselves. Options with a
    look ahead are never mixed with the others."""
    left = list(scored)
    out: list[tuple[float, int]] = []
    while left:
        top, head = left[0]
        pick = 0
        group, most = of_use(head)
        for at in range(1, len(left)):
            score, n = left[at]
            if top - score >= too_close or looked(n) != looked(head):
                break
            other, standing = of_use(n)
            if other == group and standing > most:
                pick, most = at, standing
        out.append(left.pop(pick))
    return out


def _hold_to_the_better(
    next_best: dict[int, float], team_value: Mapping[int, float], allowed: Sequence[Candidate]
) -> None:
    """Hold every looked-ahead option to the score of a better player of his position
    (changes ``next_best`` in place).

    Of two players of one position, taking the one who adds less today first cannot
    come out ahead when he is also at least as likely to last: the same two can be had
    in the other order with the better one safe and the second one likelier. The look
    ahead is an approximation that can say otherwise. It counts a player who is sure to
    last as the fallback of every later turn until he is the likeliest pick of one, so
    "the third best defense now, the best one later" can score above "the best one
    now" by a fraction, and following it ends with two defenses. An option that scores
    above such a better player is given that player's score."""
    scores = {n: team_value[n] + ahead for n, ahead in next_best.items()}
    for n in next_best:
        lesser = allowed[n]
        if lesser.asset.position is None or lesser.stays is None:
            continue
        for m, score in scores.items():
            better = allowed[m]
            if (
                m != n
                and better.asset.position == lesser.asset.position
                and better.stays is not None
                and better.stays <= lesser.stays
                and better.lasts(2) <= lesser.lasts(2)
                and team_value[m] >= team_value[n]
                and score < team_value[n] + next_best[n]
            ):
                next_best[n] = score - team_value[n]


class _Strengths:
    """A team's strength with a set of players, worked out once per set: the look
    ahead asks for the same rosters many times over (this player now and that one
    next, and the other way round)."""

    def __init__(self, model: TeamModel, spots: int) -> None:
        self._model = model
        self._spots = spots
        self._known: dict[frozenset[str], float] = {}

    def of(self, roster: Sequence[Asset]) -> float:
        return self._looked_up(frozenset(asset.player_id for asset in roster), roster)

    def adding(self, roster: Sequence[Asset]) -> Callable[[Asset], float]:
        """:meth:`of` for ``roster`` and one more player, for asking about many."""
        held = frozenset(asset.player_id for asset in roster)
        return lambda asset: self._looked_up(held | {asset.player_id}, [*roster, asset])

    def _looked_up(self, key: frozenset[str], roster: Sequence[Asset]) -> float:
        known = self._known.get(key)
        if known is None:
            known = self._known[key] = self._model.strength(roster, self._spots)
        return known


@dataclass(frozen=True)
class _Case:
    """One way a turn can go: the team takes a player of one position, or nobody."""

    taken: int | None
    """The player of that position most likely to be the one (an index into the
    turn's pairs): he stands for it on the roster. ``None``: nobody was there."""
    share: float
    """The chance the turn goes this way."""
    others: Mapping[int, float]
    """For the other players of that position: the chance that he was the one taken,
    given that one of them was."""


def _cases(
    pairs: Sequence[tuple[float, float]],
    positions: Sequence[Position | None],
    chosen: Sequence[float],
) -> list[_Case]:
    """The ways a turn can go that are worth following on their own: one for each
    position the team may end up taking (``chosen`` as :func:`_taken` gives it), and
    one for finding nobody there that it wants.

    At most :data:`MAX_CASES` positions, the likeliest first, and each way only with
    at least :data:`MIN_CASE` of the chance (the likeliest position always). The
    chances of the ways left out are shared among those kept, so the shares add up
    to 1."""
    taken = [there * chosen[at] for at, (_, there) in enumerate(pairs)]
    chance_of: dict[Position | None, float] = {}
    lead: dict[Position | None, int] = {}
    for at, position in enumerate(positions):
        if taken[at] <= 0:
            continue
        chance_of[position] = chance_of.get(position, 0.0) + taken[at]
        if position not in lead or taken[at] > taken[lead[position]]:
            lead[position] = at
    if not chance_of:
        return []
    ranked = sorted(chance_of, key=lambda position: -chance_of[position])
    kept = [p for p in ranked[:MAX_CASES] if chance_of[p] >= MIN_CASE] or ranked[:1]
    nobody = max(0.0, 1.0 - sum(chance_of.values()))
    if nobody < MIN_CASE:
        nobody = 0.0
    scale = (1.0 - nobody) / sum(chance_of[p] for p in kept)
    cases = [
        _Case(
            lead[p],
            chance_of[p] * scale,
            {
                at: taken[at] / chance_of[p]
                for at, position in enumerate(positions)
                if position == p and at != lead[p] and taken[at] > 0
            },
        )
        for p in kept
    ]
    if nobody:
        cases.append(_Case(None, nobody, {}))
    return cases


@dataclass(frozen=True)
class _LaterTurns:
    """A team's later turns after a pick, played out (see :func:`_picks_ahead`)."""

    strengths: _Strengths
    allowed: Sequence[Candidate]
    pool: Sequence[int]
    turns: int
    later_weight: float
    urgent_turns: int

    def _there(
        self,
        turn: int,
        roster: Sequence[Asset],
        left: Mapping[Position, int],
        gone: frozenset[int],
        passed_on: Mapping[int, float],
    ) -> tuple[list[tuple[float, float]], list[int]]:
        """Who the team could take at ``turn``: (worth to ``roster``, chance he is
        there) for each, and their indexes into ``allowed``."""
        base = self.strengths.of(roster)
        with_one = self.strengths.adding(roster)
        pairs: list[tuple[float, float]] = []
        who: list[int] = []
        for m in self.pool:
            other = self.allowed[m]
            position = other.asset.position
            if m in gone or (position is not None and left.get(position, 1) <= 0):
                continue
            chance = other.lasts(turn) * passed_on.get(m, 1.0)
            if chance <= 0:
                continue
            pairs.append((with_one(other.asset) - base, chance))
            who.append(m)
        return pairs, who

    def worth(
        self,
        turn: int,
        roster: Sequence[Asset],
        left: Mapping[Position, int],
        gone: frozenset[int],
        passed_on: Mapping[int, float],
    ) -> float:
        """What the team can expect from ``turn`` on, with ``roster``, room for
        ``left`` more of each position, the players in ``gone`` off the board and
        each one in ``passed_on`` there only with that chance on top of his own (the
        team may have taken him)."""
        pairs, who = self._there(turn, roster, left, gone, passed_on)
        urgent = turn <= self.urgent_turns and turn < self.turns
        urgency = None
        if urgent:  # (At the last turn nothing can wait.)
            urgency = _urgency(
                pairs,
                [self.allowed[m].asset.position for m in who],
                [self.allowed[m].lasts(turn + 1) * passed_on.get(m, 1.0) for m in who],
            )
        expected, likeliest, chosen = _taken(pairs, urgency)
        total = self.later_weight * expected
        if likeliest is None or turn == self.turns:
            return total  # (nothing left worth a pick: nor will there be a turn later)
        if urgent:
            positions = [self.allowed[m].asset.position for m in who]
            wanted = frozenset(m for m, taken in zip(who, chosen, strict=True) if taken > 0)
            for case in _cases(pairs, positions, chosen):
                if case.taken is None:  # (None of those it would take was there.)
                    total += case.share * self.worth(
                        turn + 1, roster, left, gone | wanted, passed_on
                    )
                    continue
                # He was taken, so everyone the team would have taken before him was
                # not there, and will not be. Another of his position may have been
                # the one taken in his place: he is there later only if not.
                first = chosen[case.taken]
                ahead = frozenset(m for m, taken in zip(who, chosen, strict=True) if taken > first)
                later = dict(passed_on)
                for at, instead in case.others.items():
                    later[who[at]] = later.get(who[at], 1.0) * (1.0 - instead)
                total += case.share * self._after(
                    turn, roster, left, gone | ahead, later, who[case.taken]
                )
            return total
        # A player is on the board at a later turn only if the team itself did not
        # take him at this one.
        later = dict(passed_on)
        for m, taken in zip(who, chosen, strict=True):
            if taken > 0:
                later[m] = later.get(m, 1.0) * (1.0 - taken)
        return total + self._after(turn, roster, left, gone, later, who[likeliest])

    def _after(
        self,
        turn: int,
        roster: Sequence[Asset],
        left: Mapping[Position, int],
        gone: frozenset[int],
        passed_on: Mapping[int, float],
        taken: int,
    ) -> float:
        """What the turns after ``turn`` can be expected to add once it took
        ``allowed[taken]``."""
        asset = self.allowed[taken].asset
        room = dict(left)
        if asset.position in room:
            room[asset.position] -= 1
        return self.worth(turn + 1, [*roster, asset], room, gone | {taken}, passed_on)


def _picks_ahead(
    strengths: _Strengths,
    mine: Sequence[Asset],
    allowed: Sequence[Candidate],
    taken_now: int,
    pool: Sequence[int],
    room: Mapping[Position, int],
    turns: int,
    later_weight: float,
    *,
    urgent_turns: int,
) -> float:
    """What the team can expect to add with its next ``turns`` picks after taking
    ``allowed[taken_now]`` with this one.

    Turn by turn: every other player in ``pool`` is worth what he adds to the roster as
    it would then stand, and is there with his chance of lasting that many turns
    (:meth:`Candidate.lasts`). The turn counts the expected worth of the one the team
    takes, at ``later_weight``.

    At the first ``urgent_turns`` turns the team takes the one it can least afford to
    pass on (:func:`_urgency`; at the last turn played out nothing can wait). Who that
    turns out to be is open: a back who is there one time in three, else the kicker.
    The turns after are played out for each such case (:func:`_cases`) and counted by
    its chance. Following the likeliest case alone would count the starting spot the
    back was meant for a second time, in full, at the next turn.

    At the turns after those the team takes the one worth most of those still there,
    and the roster for the next turn is the one with the player who carries most of
    that expectation: there the choice is among players for the same spot, so one
    roster stands for them all. A player passed over at such a turn is on the board
    later only if the team did not take him.
    """
    first = allowed[taken_now].asset
    left = dict(room)
    if first.position in left:
        left[first.position] -= 1
    later = _LaterTurns(strengths, allowed, pool, turns, later_weight, urgent_turns)
    return later.worth(1, [*mine, first], left, frozenset({taken_now}), {})


def _looked_ahead(
    model: TeamModel,
    mine: Sequence[Asset],
    allowed: Sequence[Candidate],
    first: Sequence[tuple[float, int]],
    spots: int,
    room: Mapping[Position, int],
    settings: AdviceSettings,
) -> dict[int, float]:
    """For each of the best options by what they add today (``first``: worth and
    index into ``allowed``, best first): what the team can expect from its later
    picks after taking him. The later turns are played every way in
    :data:`URGENT_TURNS` (:func:`_picks_ahead`) and the best result counts."""
    pool = [n for _, n in first[: settings.look_at + 1]]
    turns = min(
        settings.ahead,
        spots - len(mine) - 1,
        max(1, MAX_LOOK_AHEAD_WORK // (settings.consider * settings.look_at)),
    )
    strengths = _Strengths(model, spots)
    return {
        n: max(
            _picks_ahead(
                strengths,
                mine,
                allowed,
                n,
                pool,
                room,
                turns,
                settings.later_weight,
                urgent_turns=urgent_turns,
            )
            for urgent_turns in URGENT_TURNS
        )
        for _, n in first[: settings.consider]
    }


def _shown(
    scored: list[tuple[float, int]],
    show: int,
    allowed: Sequence[Candidate],
    also: Collection[str],
) -> tuple[list[tuple[float, int]], list[tuple[float, int]]]:
    """The first ``show`` of ``scored``, and the ones below them asked for by ``also``."""
    extra = [pair for pair in scored[show:] if allowed[pair[1]].asset.player_id in also]
    return scored[:show], extra


def advise(
    model: TeamModel,
    mine: Sequence[Asset],
    candidates: Sequence[Candidate],
    *,
    spots: int,
    on_the_clock: bool = True,
    later_pick: bool = True,
    room: Mapping[Position, int] | None = None,
    settings: AdviceSettings | None = None,
    also: Collection[str] = (),
) -> Advice:
    """Rank ``candidates`` for a team that has ``mine`` and will end with ``spots``
    players.

    ``later_pick``: whether the team picks again after this pick. ``room``: for
    positions with a limit, how many more the team may take (a position not listed has
    no limit). ``on_the_clock``: whether the pick is being made now; if not, the
    candidates' ``p_here`` say who is likely to be there when it comes. ``also``:
    players listed even when they rank below ``settings.show``, after the others.
    """
    settings = settings or AdviceSettings()
    if len(candidates) > MAX_CANDIDATES:
        raise ValueError(f"more than {MAX_CANDIDATES} candidates")
    if spots < len(mine):
        raise ValueError("the team already has more players than its roster holds")
    held = {asset.player_id for asset in mine}
    if len(held) != len(mine):
        raise ValueError("a player is on the team twice")
    seen: set[str] = set()
    for candidate in candidates:
        player_id = candidate.asset.player_id
        if player_id in held or player_id in seen:
            raise ValueError(f"{player_id} is listed twice or is already on the team")
        seen.add(player_id)
    room = dict(room or {})
    if any(left < 0 for left in room.values()):
        raise ValueError("room must be >= 0")
    now = model.lineup(mine, spots)
    if spots == len(mine):
        return Advice(
            options=(),
            looked_ahead=False,
            why_not_ahead="the roster is full",
            open_slots=now.open_slots,
            unfilled_slots=now.unfilled_slots,
            candidates=len(candidates),
        )

    ruled_out: dict[Position, int] = {}
    allowed: list[Candidate] = []
    for candidate in candidates:
        position = candidate.asset.position
        if position is not None and room.get(position, 1) == 0:
            ruled_out[position] = ruled_out.get(position, 0) + 1
        else:
            allowed.append(candidate)

    names = {asset.player_id: asset.name for asset in mine}
    mine = list(mine)
    # What each adds today.
    first: list[tuple[float, int]] = []
    for n, candidate in enumerate(allowed):
        first.append((model.strength([*mine, candidate.asset], spots) - now.strength, n))
    first.sort(key=lambda pair: (-pair[0], pair[1]))
    team_value = {n: worth for worth, n in first}

    known = any(candidate.p_later is not None for candidate in allowed)
    why_not: str | None = None
    if not later_pick or spots - len(mine) < 2:
        why_not = "this is the team's last pick"
    elif not known:
        why_not = "no pick predictions for this draft"
    next_best: dict[int, float] = {}
    if why_not is None:
        next_best = _looked_ahead(model, mine, allowed, first, spots, room, settings)
        _hold_to_the_better(next_best, team_value, allowed)

    scored: list[tuple[float, int]] = []
    for worth, n in first:
        ahead = next_best.get(n)
        scored.append((worth + (ahead or 0.0), n))
    # Options that got the look ahead come first: their scores hold the next pick too.
    # (Of equal scores, the one who adds more today.)
    scored.sort(
        key=lambda pair: (pair[1] not in next_best, -pair[0], -team_value[pair[1]], pair[1])
    )
    scored, extra = _shown(scored, settings.show, allowed, also)
    after_taking = {n: model.lineup([*mine, allowed[n].asset], spots) for _, n in scored + extra}

    # With no more picks than open starting slots, a pick that is not a starter leaves
    # a slot to the waiver wire.
    must_start = spots - len(mine) <= len(now.open_slots) + len(now.unfilled_slots)

    position_of = {asset.player_id: asset.position for asset in mine}

    def of_use(n: int) -> tuple[int, tuple[float, ...]]:
        asset = allowed[n].asset
        places = after_taking[n].places
        if places[asset.player_id].role is Role.STARTER:
            return (_ANY if must_start else _STARTER), (1.0, 0.0, team_value[n])
        # How crowded his position's bench would be: nothing for a first backup; else
        # its bench players, him included, per starter in the position's own slots (a
        # flex is covered by any position's spare), as far as the wire would not
        # replace one.
        benched, starting = 0, 0
        own_slot = RosterSlot(asset.position.value) if asset.position is not None else None
        for player_id, place in places.items():
            if position_of.get(player_id) == asset.position:
                benched += place.role is Role.BENCH
                starting += place.role is Role.STARTER and place.slot is own_slot
        backed_up = starting * model.scarce(asset.position) if asset.position is not None else 0.0
        if backed_up <= 0:
            crowding = math.inf
        elif benched == 0:
            crowding = 0.0
        else:
            crowding = (benched + 1) / backed_up
        return (_ANY if must_start else _BENCH), (0.0, -crowding, team_value[n])

    if settings.too_close > 0:
        scored = _with_ties_settled(
            scored, settings.too_close, looked=lambda n: n in next_best, of_use=of_use
        )
    best_score = scored[0][0] if scored else 0.0

    options: list[Option] = []
    better_all_gone = 1.0
    for score, n in scored + extra:
        candidate = allowed[n]
        asset = candidate.asset
        after = after_taking[n]
        place = after.places[asset.player_id]
        replaces: str | None = None
        if place.role is Role.STARTER:
            for player_id, was in now.places.items():
                if was.role is Role.STARTER and after.places[player_id].role is Role.BENCH:
                    replaces = names[player_id] or player_id
                    break
        p_top: float | None = None
        if not on_the_clock:
            p_top = max(0.0, min(1.0, candidate.p_here * better_all_gone))
            better_all_gone *= 1.0 - candidate.p_here
        options.append(
            Option(
                player_id=asset.player_id,
                name=asset.name,
                position=asset.position,
                points=asset.points,
                value=candidate.value,
                team_value=team_value[n],
                role=place.role,
                slot=place.slot,
                depth=place.depth,
                replaces=replaces,
                p_here=candidate.p_here,
                stays=candidate.stays,
                next_best=next_best.get(n),
                score=score,
                behind_best=(
                    max(0.0, best_score - score) if n in next_best or not next_best else None
                ),
                p_top=p_top,
            )
        )
    return Advice(
        options=tuple(options),
        looked_ahead=why_not is None,
        why_not_ahead=why_not,
        ruled_out=dict(sorted(ruled_out.items())),
        open_slots=now.open_slots,
        unfilled_slots=now.unfilled_slots,
        candidates=len(candidates),
    )
