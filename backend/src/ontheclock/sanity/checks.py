"""What counts as an absurd roster, and how often a merely odd one may happen.

Nothing here is a rule the advice follows: the advice has no position rules or count
caps, and its rosters come from one value calculation. These are the checks a person
would make looking at the team the advice drafted, run over many drafts so that a
change to the value calculation that makes silly rosters shows up in CI instead of in
a live draft.

Two kinds of finding:

* **absurd**: should essentially never happen (Caleb's bar for three kickers or three
  defenses: "like 1 in a million"). One in any simulated draft fails the check. A
  third kicker, a fourth quarterback in a one-QB league (a sixth with two starting),
  a starting slot left empty, a kicker in the first third of the draft whom
  neither the market nor the room was about to take.
* **odd**: can be right now and then (a second defense when the value says so), but
  not often. Each kind fails the check when its share of advised teams in a league
  is over its limit (:class:`Limits`).

A very deep bench (:attr:`Limits.deep_bench`) turns the absurd pile-ups into odd ones:
with twenty bench spots a third kicker can be the best use of the last pick.

In an auction the order players are bought in says little (a kicker can go for $1 at
any time), so what a kicker or defense cost stands in for how early it was taken, and
money left unspent at the end is odd: it bought nothing. The quarterback that makes
"QB +2" in a one-QB auction, and the tight end that makes "TE +2" in any auction, are
odd only if the cheaper cost more than :attr:`Limits.cheap_extra`: bought for $1 or
$2 near the end they are cheap cover, and on real 2025 and 2026 weeks teams that
kept one did no worse than teams held to one fewer (docs/SANITY.md).
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.engine.lineup import fill_lineup
from ontheclock.sanity.leagues import AUCTION_BUDGET, League
from ontheclock.sanity.simulate import SeatResult

SPARE = (Position.K, Position.DEF)


@dataclass(frozen=True)
class Limits:
    """The most of each odd roster a league's advised teams may show (a share)."""

    second_spare: float = 0.10
    """A kicker or defense more than the lineup starts (each counted on its own)."""
    early_spare: float = 0.05
    """A kicker or defense taken in the first half of the draft (by round 8 at most)
    and well before the market takes him."""
    extra_qb: float = 0.10
    """Two quarterbacks more than can start (counting a superflex as one); with two
    starting, three more (a fourth is normal cover); one more with a roomy bench."""
    extra_te: float = 0.10
    """Two tight ends more than start; one more with a roomy bench."""
    thin_bench: float = 0.10
    """A bench of three or more with no running back or receiver on it."""
    deep_bench: int = 12
    """From this many bench spots on, the pile-ups are odd rather than absurd."""
    roomy_bench: int = 9
    """From this many bench spots on, one more quarterback and tight end are cover."""
    early_round: int = 8
    """A kicker or defense is early up to this round at most (or half the draft, if
    sooner): the market takes the first kicker around pick 100 however deep the draft."""
    early_by_rounds: float = 1.0
    """... and only when taken more than this many rounds of picks before his own ADP
    in the league. Taking the top kicker where the market takes him, when he will not
    be there a turn later, is what the value calculation should do (Caleb, 12-12: a
    round-8 kicker is fine "if he's usually selected around round 8"). A player the
    market does not list counts as taken ahead of it."""
    would_last: float = 0.5
    """... and only when he was at least this likely to still be there at the team's
    next turn, by the odds the advice had (Caleb, 12-12: fine "especially if he wasn't
    going to be available next round"). The ADP is where rooms of people take him; a
    room of autopicking seats goes down one list whatever the league's size, so in a
    fourteen-team room the top kicker is gone a round before his ADP says. An advice
    without odds knows nothing of the room: its pick counts as one that would have
    lasted."""
    excused_within_rounds: float = 2.0
    """... and those odds excuse him only up to this many rounds of picks before his
    ADP. Past that the pick is early whatever the odds said: the odds are the advice's
    own, and a check that takes its word for everything would pass an advice that
    talked itself into a kicker three rounds before anyone wants one."""
    dear_spare: float = 0.05
    """In an auction: a kicker or defense bought for more than :attr:`dear_share` of
    the budget."""
    dear_share: float = 0.05
    """$10 of $200: real rooms pay $1 to $3 (the published expert auctions: $1 to $2)."""
    money_left: float = 0.10
    """In an auction: more than :attr:`left_share` of the budget left unspent."""
    left_share: float = 0.10
    cheap_extra: int = 2
    """In an auction: the quarterback that makes "QB +2" in a one-QB league (a third;
    a fourth with a roomy bench), or the tight end that makes "TE +2", is not odd if
    the team's cheapest at that position cost this many dollars or less. Late in an
    auction a third quarterback or tight end goes for $1 or $2, and teams that kept
    one scored no less on real weeks than teams held to one fewer (12-12: the checker
    flags only clearly crazy picks and the value calculation decides). Dear ones stay
    odd, and a pile-up stays absurd whatever it cost."""

    def limit(self, kind: str) -> float:
        return {
            "second K": self.second_spare,
            "second DEF": self.second_spare,
            "early K": self.early_spare,
            "early DEF": self.early_spare,
            "QB +2": self.extra_qb,
            "TE +2": self.extra_te,
            "bench without RB/WR": self.thin_bench,
            "deep-bench pile-up": 0.5,
            "dear K": self.dear_spare,
            "dear DEF": self.dear_spare,
            "money left": self.money_left,
        }[kind]


ODD_KINDS = (
    "second K",
    "second DEF",
    "early K",
    "early DEF",
    "QB +2",
    "TE +2",
    "bench without RB/WR",
    "deep-bench pile-up",
    "dear K",
    "dear DEF",
    "money left",
)


@dataclass
class Verdict:
    counts: Counter[Position]
    absurd: list[str] = field(default_factory=list)
    odd: list[str] = field(default_factory=list)
    first_spare_round: dict[Position, int] = field(default_factory=dict)


def judge(league: League, seat: SeatResult, limits: Limits | None = None) -> Verdict:
    """The findings on one advised team at the end of its draft."""
    limits = limits or Limits()
    slots = league.roster.slots
    positions = [player.position for _, player in seat.picks]
    counts: Counter[Position] = Counter(p for p in positions if p is not None)
    verdict = Verdict(counts=counts)
    if seat.error:
        verdict.absurd.append(f"the advice failed: {seat.error}")
    if seat.fell_back:
        verdict.absurd.append(f"the advice gave no option at {seat.fell_back} pick(s)")
    bench_spots = slots.get(RosterSlot.BENCH, 0)
    deep = bench_spots >= limits.deep_bench
    # A bench of nine or more has room for a backup at every position and a spare
    # quarterback or tight end besides.
    roomy = 1 if bench_spots >= limits.roomy_bench else 0

    fill = fill_lineup(league.roster, positions)
    if fill.open_starters:
        verdict.absurd.append(f"{fill.open_starters} starting slot(s) left empty")
    for position in SPARE:
        _judge_spare(verdict, league, seat, position, deep=deep, limits=limits)
    if seat.money_left is not None:
        _judge_money(verdict, seat, limits)
    _judge_quarterbacks(verdict, league, seat, deep=deep, roomy=roomy, limits=limits)
    _judge_tight_ends(verdict, league, seat, deep=deep, roomy=roomy, limits=limits)

    bench = _bench(league, positions)
    if len(bench) >= 3 and not any(p in (Position.RB, Position.WR) for p in bench):
        verdict.odd.append("bench without RB/WR")
    # One count per kind and team.
    verdict.odd = sorted(set(verdict.odd))
    return verdict


def _pile_up(verdict: Verdict, text: str, *, deep: bool) -> None:
    """Far more of a position than the lineup needs: absurd, or only odd with a very
    deep bench (where it can be the best use of the last picks)."""
    if deep:
        verdict.odd.append("deep-bench pile-up")
    else:
        verdict.absurd.append(text)


def _judge_spare(
    verdict: Verdict,
    league: League,
    seat: SeatResult,
    position: Position,
    *,
    deep: bool,
    limits: Limits,
) -> None:
    """Kickers or defenses: how many, and how early the first was taken."""
    own = league.roster.slots.get(RosterSlot(position.value), 0)
    have = verdict.counts[position]
    if own == 0 and have:
        verdict.absurd.append(f"{have} {position.value} in a league that starts none")
    elif have >= own + 2:
        _pile_up(verdict, f"{have} {position.value} ({own} starts)", deep=deep)
    elif have == own + 1 and own:
        verdict.odd.append(f"second {position.value}")
    taken = sorted(
        ((r, p) for r, p in seat.picks if p.position is position), key=lambda pick: pick[0]
    )
    if taken:
        rounds = league.rounds
        first, player = taken[0]
        verdict.first_spare_round[position] = first
        if seat.money_left is not None:
            return  # an auction: judged on what he cost (_judge_money)
        # Early only if nothing pressed: he was taken well before the market takes him
        # and would probably have been there a turn later. Then the first third of
        # the draft is absurd (in the leagues drafted here no kicker or defense scores
        # enough to be worth that) and the rounds after it odd.
        ahead = seat.ahead_of_market.get(player.platform_id)
        lasting = seat.would_last.get(player.platform_id)
        at_market = ahead is not None and ahead <= limits.early_by_rounds * league.teams
        near_market = ahead is not None and ahead <= limits.excused_within_rounds * league.teams
        pressed = at_market or (near_market and lasting is not None and lasting < limits.would_last)
        if not pressed and first <= math.ceil(rounds / 3):
            verdict.absurd.append(f"a {position.value} in round {first} of {rounds}")
        elif not pressed and first <= min(rounds // 2, limits.early_round):
            verdict.odd.append(f"early {position.value}")


def _judge_money(verdict: Verdict, seat: SeatResult, limits: Limits) -> None:
    """An auction team: a dear kicker or defense, or money left unspent."""
    for _, player in seat.picks:
        paid = seat.paid.get(player.platform_id, 0)
        if player.position in SPARE and paid > limits.dear_share * AUCTION_BUDGET:
            verdict.odd.append(f"dear {player.position.value}")
    if (seat.money_left or 0) > limits.left_share * AUCTION_BUDGET:
        verdict.odd.append("money left")


def _judge_quarterbacks(
    verdict: Verdict,
    league: League,
    seat: SeatResult,
    *,
    deep: bool,
    roomy: int,
    limits: Limits,
) -> None:
    slots = league.roster.slots
    have = verdict.counts[Position.QB]
    qb_cap = slots.get(RosterSlot.QB, 0) + slots.get(RosterSlot.SUPER_FLEX, 0)
    # With two quarterbacks starting, a third and fourth are the usual bye and injury
    # cover (24 of the 32 NFL starters are on rosters); with one, a second is.
    qb_room = qb_cap + (1 if qb_cap >= 2 else 0) + roomy
    if have >= qb_room + 3:
        _pile_up(verdict, f"{have} QB ({qb_cap} can start)", deep=deep)
    elif have == qb_room + 2 and not (
        qb_cap == 1 and _cheapest(seat, Position.QB) <= limits.cheap_extra
    ):
        verdict.odd.append("QB +2")


def _cheapest(seat: SeatResult, position: Position) -> float:
    """What the team's cheapest player at ``position`` cost in an auction (the one
    past the others); infinite in a draft, where nobody pays."""
    if seat.money_left is None:
        return math.inf
    return min(
        (
            seat.paid.get(player.platform_id, 0)
            for _, player in seat.picks
            if player.position is position
        ),
        default=math.inf,
    )


def _judge_tight_ends(
    verdict: Verdict,
    league: League,
    seat: SeatResult,
    *,
    deep: bool,
    roomy: int,
    limits: Limits,
) -> None:
    slots = league.roster.slots
    have = verdict.counts[Position.TE]
    te_cap = slots.get(RosterSlot.TE, 0)
    if league.te_premium and any(
        Position.TE in slot.eligible and slots.get(slot, 0)
        for slot in (RosterSlot.FLEX, RosterSlot.REC_FLEX)  # a superflex goes to a QB
    ):
        # With a tight end premium the flex usually goes to a second tight end, so a
        # third is one backup for two starters, as a third back is behind two.
        te_cap += 1
    te_room = te_cap + roomy
    if have >= te_room + 3:
        _pile_up(verdict, f"{have} TE ({te_cap} start)", deep=deep)
    elif have == te_room + 2 and _cheapest(seat, Position.TE) > limits.cheap_extra:
        verdict.odd.append("TE +2")


def _bench(league: League, positions: list[Position | None]) -> list[Position | None]:
    """The players that start nowhere, taking players into the lineup in pick order
    (the earlier pick usually the better player)."""
    bench: list[Position | None] = []
    held: list[Position | None] = []
    for position in positions:
        before = fill_lineup(league.roster, held).open_starters
        held.append(position)
        if fill_lineup(league.roster, held).open_starters == before:
            bench.append(position)
    return bench
