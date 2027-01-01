"""Advice for an auction draft: what each player still unsold is worth to one team, what
the room is likely to pay for him, and the most to bid.

**The room's prices.** A team with a full roster can buy no one, so its leftover money
counts nowhere. Every team still has to fill each open roster spot, at $1 a
player at least, so only the money above that is spent on value: a team's spare
money, its budget left minus $1 for every spot it still has open. Rooms spend it by
draft position: a player's share falls off as
``exp(-adp / (decay * teams * roster spots))`` down the ADP list for the league's
format, over the shares of the players still unsold, and a player on no list goes for
$1. The decay is flatter where two quarterbacks can start (:func:`price_decay`):
superflex rooms pay less for the first players and more for the middle of the list.
The price this team has to beat is what the other teams would pay: $1 plus his share
of the money a room would spend if every team had as much spare money per open spot
as they do, and never more than the most any of them can bid. A room that overspends
early makes the players left cheaper, and one that holds back makes them dearer.
Kickers and defenses are priced the same way, with no rule about them: where rooms
take them late they go for $1 or $2.

**The room's heat.** Rooms differ, and a room keeps to its habits: one that has paid
over these prices so far goes on paying over them, and one that has paid under goes on
paying under. Every price is scaled by the room's heat (:func:`room_heat`), worked out
from what it has paid for the players sold so far against what these prices said at
each sale. Before the first sale it is 1. In real Sleeper auctions the room's own
earlier sales say more about its later prices than the stage of the draft, or how
many teams still need the position, once the money left is counted. The players to
put up are still chosen at the usual prices: in simulated auctions that ran hot,
choosing them at the heated prices left the team holding more spare kickers and tight
ends nobody bid on.

**Position limits.** Where the league's draft room holds teams to a limit on a position
(as :func:`~ontheclock.recommend.limits.room_left` reads it) and the team is at it, a
player of that position is worth nothing to it and is not put up; he is still priced.

**Worth to a team, and the most to bid.** A player is worth what the team can pay for
him and still end with as good a roster as if it passed: worked out from a plan for the
whole roster and budget at the room's likely prices
(:mod:`ontheclock.recommend.auction_plan`). A bid is never more than the team can bid and
still fill every other spot at $1 (``TeamState.max_bid``). In an auction the winner pays
about the second-highest bid, so bidding up to the worth costs nothing when nobody else
values the player as much. Once a team has no more spots than open starting slots, only
a player who fills one is worth anything to it, and each such player at least $1: anyone
else would leave a starting slot empty at the end, and the slot must be bought. On a
bench too deep for the plan, once it has a use for fewer players than the team has spots
left, the best of the others, one for each spot over, are worth the $1 a spot costs.
``gain`` stays what the player adds to the team's strength as it stands
(:class:`~ontheclock.recommend.team.TeamModel`).

**Where the plan does not reach** (a lineup it does not cover, a very deep roster, a plan
out of time), a player's worth is what he adds to the team's strength (his place in the
lineup or on the bench, against the replacement level of the slot he fills) at the team's
own price of a point: what a room would pay for the points above replacement of the
players its open starting slots will take (``ReplacementLevels.starters``), if every team
had as much spare money per open spot as this one. Money still unspent when the auction
ends buys nothing, so there the price of a point is never less than the one at which the
spare money would buy the best players for the open spots twice over
(:data:`SPEND_DOWN`).

There are no pick odds here: an auction has no order of picks to predict, and the
pick model does not predict auctions.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import NamedTuple

from pydantic import Field

from ontheclock.domain.enums import DraftType, Platform, Position, RosterSlot
from ontheclock.domain.models import DomainModel, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.lineup import fill_lineup
from ontheclock.engine.state import MIN_AUCTION_BID, TeamState
from ontheclock.recommend.auction_plan import bench_room, plan_bids
from ontheclock.recommend.limits import room_left
from ontheclock.recommend.taken import found_by_name, gone_keys
from ontheclock.recommend.team import Asset, TeamModel, TeamSettings
from ontheclock.valuation.combine import CombineSettings
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.replacement import Demand, ReplacementLevels, replacement_levels
from ontheclock.valuation.value import Adjusted, Baseline, adjust

PRICE_DECAY = 0.215
"""How fast the room's money falls off down the ADP list, per player on the league's
rosters (see the module docstring), in a one-QB league. Fitted to two 12-team $100
auctions of experts at CBS (2024 half PPR, 15 players a team, defenses included; 2025
PPR, 14) against Sleeper's ADP for each format: within about $2 a player (root mean
square) on a $100 budget, defenses at $1 to $2. Fitted alone they give 0.203 and
0.226. Real Sleeper one-QB redraft auctions agree (1,562 rooms of 2024 to 2026, each
sale priced from the room as it stood just before it): fitted to those of 2024 and
2025 it is still 0.215, within $5.81 of $200 a sale on 2026's rooms. Rooms have
drifted toward their first players (0.22, 0.205 and 0.20 fitted to each season alone),
but 2026's own best, 0.20, does only $0.22 better there, so it stays where the experts
put it (the rooms' price curve is ``tests/fixtures/auction/sleeper_rooms.json``)."""
SUPERFLEX_PRICE_DECAY = 0.24
"""The same in a superflex or two-QB league, where rooms spread their money flatter:
the first players go for less and the middle of the list for more, as a second
quarterback starts. Fitted to 1,162 real Sleeper superflex redraft auctions: 0.24 for
those of 2024 and 2025 together (0.24, 0.23 and 0.24 for each season alone). On
2026's rooms it priced within $5.88 of $200 a sale, against $6.04 at 0.26 (fitted to
103 rooms before) and $6.17 with the one-QB decay. At 0.26 the first 24 players came
out about $3 of $200 too cheap."""
ROOM_HEAT_POWER = 1.3
"""How strongly a room's prices so far carry over to the rest of its auction (see
:func:`room_heat`). Fitted to 2024's real Sleeper redraft auctions it is 1.3 for
one-QB rooms and 1.15 for superflex ones, and to 2025's 1.4 and 1.25; one figure for
both costs almost nothing. On 2026's rooms (577 one-QB, 507 superflex, at most 18
roster spots; fitted on 2024 and 2025) it cut the price error per sale from $5.81 to
$4.77 of $200 (root mean square) in one-QB rooms and from $5.88 to $5.32 in superflex
ones; for the one-QB players priced at $30 or more, from $10.48 to $8.39. 495 of the
577 one-QB auctions and 409 of the 507 superflex ones came out closer."""
ROOM_HEAT_LIMITS = (0.5, 2.0)
"""The least and most a room's heat can be: a guard against a board with odd prices."""
PRICE_RANGE = {
    False: ((3, 0.26, 2.04), (6, 0.41, 1.85), (10, 0.60, 1.59), (20, 0.77, 1.33), (40, 0.82, 1.17)),
    True: ((3, 0.43, 2.37), (6, 0.53, 2.03), (10, 0.68, 1.63), (20, 0.79, 1.28), (40, 0.80, 1.18)),
}
"""What a room pays against the likely price, by the price in dollars of a $200 budget
(``(from, low, high)`` rows) for one-QB (False) and superflex (True) leagues: the 10% and
90% quantiles of paid over priced (with room heat, as :func:`advise_auction` prices) in
real Sleeper redraft auctions of 2025 (1QB 69k, superflex 61k sales). Scored on 2026's
rooms, 80% ranges should cover 80%: they covered 78.5% to 83.0% of sales in all ten
price bands (the $3 to $6 one-QB band: 82.6%, $20 to $40: 83.0%), where a flat 40% either
way covered 44% to 56% of sales under $10 and 92% to 96% over $20 (issue 370)."""
PRICE_RANGE_MIN = 3
"""Under this price (of a $200 budget) there is no range: a player there goes for $1 to a
few dollars on a coin toss."""
SPEND_DOWN = 2.0
"""How many times over a team's price of a point must let its spare money buy the best
players for its open spots (see :func:`spend_down_rate`). Measured in the fair replay of
real Sleeper redraft auctions (``backtest run --auction``: the other teams buy what they
really bought and go up to the headroom measured for each price band, always $1 or more
over the price; wire lineups), paired against no such floor on the same seats. On the
tune part (158 auctions of 2025 and 121 of 2026, two seats each) 1 gained 14.0 and 2.5
points a season, 2 gained 27.4 [18.9, 36.0] and 8.4 [2.2, 14.8] (95% intervals), and 3
gained 30.4 and 13.3; 3 over 2 is within the noise (3.0 [-6.4, 12.6] and 4.9 [-3.4,
13.1]) and it already raises the bids of half the teams with 10 to 12 spots open, so 2
it is. Run once on the test part (218 and 224 auctions) it gained 13.9 [7.3, 20.6] and
9.9 [4.7, 15.0], and the money a team left fell from $10.0 to $3.1 and from $9.1 to
$4.0 of $200 (the real managers leave $2.5 and $2.7). With every other team going up
to 50% over its price instead (tune part) it gained 14.6 [7.3, 22.0] and 7.6 [2.0,
13.5]. It changes the bids of 2% of the teams with 13 or more spots open and of most
once fewer than seven are."""
AUCTION_OPTIONS = 60
"""Players listed, most worth to the team first: enough to find most players someone
nominates."""
NOMINATIONS = 5
"""Players suggested to nominate."""
NOMINATION_MIN_PRICE = 3
"""A player the room would pay less than this for drains nobody's budget."""
MAX_VALUED = 400
"""Players valued for the team, best by points first: past this the rest of a pool is
worth $1 to anyone, and each one valued costs a lineup solve."""


class AuctionOption(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None = None
    """His NFL team, as the projections list it."""
    points: float
    """Projected season points (after research findings)."""
    gain: float
    """What he adds to the team's strength, in season points."""
    worth: int
    """What he is worth to the team, in dollars (0: nothing, the team has no use for
    him)."""
    price: int
    """What the room is likely to pay for him, in dollars."""
    bid_up_to: int
    """The most to bid: his worth, no more than the team can bid."""
    price_low: int | None = None
    price_high: int | None = None
    """What the room pays him 80% of the time: between these (see :data:`PRICE_RANGE`).
    ``None`` for a cheap player, and where the price model is not the Sleeper one."""


class AuctionAdvice(DomainModel):
    budget_left: int
    spots_left: int
    max_bid: int
    """The most the team can bid and still fill every other spot at $1."""
    others_max_bid: int
    """The most any other team can bid: no player goes for more unless this team
    bids it."""
    room_money: int
    """The room's spare money: the budgets left of the teams with a spot open, less $1
    for every open spot."""
    dollars_per_point: float = Field(ge=0)
    """The other teams' price of a point over replacement (see the module docstring)."""
    my_dollars_per_point: float = Field(ge=0)
    """The team's own price of a point. Worth is worked out from it only where the roster
    plan does not reach."""
    room_heat: float = Field(default=1.0, gt=0)
    """How far over (above 1) or under the usual prices this room has paid so far
    (:func:`room_heat`). The prices here already include it."""
    prices_missing: int = 0
    """Players sold whose price the board does not have. Their teams' budgets then look
    fuller than they are, and every price here is too high by about their share."""
    options: tuple[AuctionOption, ...] = ()
    """Most worth to the team first."""
    unlisted: tuple[AuctionOption, ...] = Field(default=(), exclude=True)
    """The valued players past ``options``, in the same order. Never sent: the one up for
    bids is looked up here (:meth:`row_of`) so he has a row whatever his rank."""
    on_block: AuctionOption | None = None
    """The row of the player up for bids, whatever his rank (``None``: nobody is up, or
    he has no row: no projection for him). Filled by whoever serves the advice."""
    nominate: tuple[AuctionOption, ...] = ()
    """Players the room will pay well for and the team has little use for: put up, they
    take money from the others. Only players who add as much to the team as the best
    player the room leaves at $1, since the one who puts a player up opens the bidding
    at $1 and keeps him, in that spot, if nobody bids more."""

    def named(self, typed: Callable[[str], bool], most: int) -> tuple[AuctionOption, ...]:
        """Up to ``most`` rows, listed or not, whose name ``typed`` takes, in the
        sheet's own order."""
        rows = (row for row in (*self.options, *self.unlisted) if typed(row.name))
        return tuple(itertools.islice(rows, most))

    def row_of(self, player_id: str) -> AuctionOption | None:
        """The row of a player, listed or not, as the same calculation gave it; ``None``
        for a player it did not value."""
        for row in (*self.options, *self.unlisted):
            if row.player_id == player_id:
                return row
        return None


class AuctionUnavailableError(Exception):
    """Raised when there is nothing to advise: not an auction, or no budget known."""


def price_range(price: int, budget: int, superflex: bool, ceiling: int) -> dict[str, int | None]:
    """``price_low`` and ``price_high`` for a likely ``price`` in a room with ``budget`` each
    (see :data:`PRICE_RANGE`; no more than any team can bid, ``ceiling``)."""
    if budget <= 0:
        return {}
    scaled = price * 200 / budget
    if scaled < PRICE_RANGE_MIN:
        return {}
    low = high = 1.0
    for start, lower, upper in PRICE_RANGE[superflex]:
        if scaled >= start:
            low, high = lower, upper
    return {
        "price_low": max(MIN_AUCTION_BID, min(price, round(price * low))),
        "price_high": max(price, min(ceiling, round(price * high))),
    }


def price_decay(roster: RosterRequirements | None) -> float:
    """How fast a room's money falls off down the list for a league with ``roster``:
    :data:`SUPERFLEX_PRICE_DECAY` where more than one quarterback can start, else
    :data:`PRICE_DECAY` (and with no roster known)."""
    return SUPERFLEX_PRICE_DECAY if roster is not None and roster.is_superflex else PRICE_DECAY


def money_shares(
    available: Sequence[Asset],
    adp: Mapping[str, float],
    pool: int,
    decay: float = PRICE_DECAY,
) -> dict[str, float]:
    """Each unsold player's share of the room's spare money, by player id (see the
    module docstring): ``adp`` is each player's draft position on the league format's
    ADP list, ``pool`` how many players the league's rosters hold and ``decay`` the
    league's :func:`price_decay`. The shares of the players on the list add up to 1; a
    player on no list has none."""
    scale = decay * max(1, pool)
    weights = {
        asset.player_id: math.exp(-adp[asset.player_id] / scale)
        for asset in available
        if asset.player_id in adp
    }
    total = sum(weights.values())
    return {key: weight / total for key, weight in weights.items()} if total > 0 else {}


def share_per_point(
    available: Sequence[Asset], levels: ReplacementLevels, shares: Mapping[str, float]
) -> float:
    """The share of the room's money that goes to the players its open starting slots
    will take, over the points they bring above replacement: times the money, the
    room's price of a point."""
    by_position: dict[Position, list[Asset]] = {}
    for asset in available:
        if asset.position is not None:
            by_position.setdefault(asset.position, []).append(asset)
    share = over = 0.0
    for position, players in by_position.items():
        bar = levels.of(position)
        best = sorted(players, key=lambda a: (-a.points, a.player_id))
        for asset in best[: levels.starters.get(position, 0)]:
            share += shares.get(asset.player_id, 0.0)
            over += max(0.0, asset.points - bar)
    return share / over if over > 0 else 0.0


def spend_down_rate(money: int, spots: int, gains: Iterable[float]) -> float:
    """The price of a point at which a team's spare ``money`` would buy the best players
    for its ``spots`` open spots :data:`SPEND_DOWN` times over: ``gains`` are what each
    player the team could use adds to it (as :class:`TeamModel` scores him against the
    team as it is), and the ``spots`` largest of them count. 0 when there is no money
    or nobody adds anything."""
    best = heapq.nlargest(max(0, spots), (gain for gain in gains if gain > 0))
    total = sum(best)
    return SPEND_DOWN * money / total if money > 0 and total > 0 else 0.0


def spare(team: TeamState) -> int:
    """A team's money above $1 for each open spot: 0 if it has no budget known, or no
    spot open (what a full team has left can buy nothing)."""
    if team.budget_left is None or team.roster_spots_left <= 0:
        return 0
    return max(0, team.budget_left - MIN_AUCTION_BID * team.roster_spots_left)


def per_spot(teams: Iterable[TeamState]) -> float:
    """The spare money of ``teams`` for each of their open spots (0 with none open)."""
    money = spots = 0
    for team in teams:
        money += spare(team)
        spots += team.roster_spots_left
    return money / spots if spots else 0.0


class Sale(NamedTuple):
    """One player won, in the order the room bought them."""

    team: str
    """The team that won him (any key that is the same for each of its sales)."""
    player_id: str
    amount: int | None
    """What he went for; ``None`` when the board does not say."""
    keeper: bool = False


class _Room:
    """Every team's money and open spots as an auction goes, from its sales."""

    def __init__(self, teams: int, budget: int, roster_size: int) -> None:
        self.teams, self.budget, self.size = teams, budget, roster_size
        self.left: dict[str, int] = {}
        self.spots: dict[str, int] = {}

    def spare(self) -> int:
        """The money above $1 a spot of every team with a spot open."""
        unseen = max(0, self.teams - len(self.left))
        seen = sum(max(0, self.left[t] - self.spots[t]) for t in self.left if self.spots[t] > 0)
        return seen + unseen * max(0, self.budget - self.size * MIN_AUCTION_BID)

    def ceiling(self) -> int:
        """The most any team with a spot open can bid."""
        bids = [self.left[t] - self.spots[t] + 1 for t in self.left if self.spots[t] > 0]
        if len(self.left) < self.teams:
            bids.append(self.budget - self.size + 1)
        return max(bids, default=MIN_AUCTION_BID)

    def buy(self, team: str, amount: int | None) -> None:
        self.left[team] = self.left.get(team, self.budget) - (amount or 0)
        self.spots[team] = self.spots.get(team, self.size) - 1


def room_heat(
    sales: Sequence[Sale],
    adp: Mapping[str, float],
    *,
    teams: int,
    budget: int,
    roster_size: int,
    decay: float = PRICE_DECAY,
) -> float:
    """How far over (above 1) or under the usual prices a room has paid: its ``sales``
    so far, in order, priced at each sale as the module docstring prices players, from
    ``adp`` (as :func:`money_shares` takes it) and every team's money and open spots
    then (``teams`` teams of ``roster_size`` spots, ``budget`` each).

    It is the money paid over $1 for the players sold, against the money over $1 the
    prices said, with one team's budget added to both so that the first few sales move
    it little, to the power :data:`ROOM_HEAT_POWER`, within :data:`ROOM_HEAT_LIMITS`.
    Keepers, players on no list and sales with no price known are left out of both
    sums, but every sale that has a price is still taken off its team's money."""
    if teams <= 0 or budget <= 0 or roster_size <= 0:
        return 1.0
    scale = decay * teams * roster_size
    weights = {key: math.exp(-place / scale) for key, place in adp.items()}
    total = sum(weights.values())
    room = _Room(teams, budget, roster_size)
    paid = said = 0.0
    for sale in sales:
        weight = weights.pop(sale.player_id, None)
        if weight is not None:
            if sale.amount is not None and not sale.keeper and total > 0:
                price = MIN_AUCTION_BID + room.spare() * weight / total
                paid += sale.amount - MIN_AUCTION_BID
                said += max(MIN_AUCTION_BID, min(price, room.ceiling())) - MIN_AUCTION_BID
            total -= weight
        room.buy(sale.team, sale.amount)
    if paid + budget <= 0 or said + budget <= 0:
        return 1.0
    heat: float = math.pow((paid + budget) / (said + budget), ROOM_HEAT_POWER)
    low, high = ROOM_HEAT_LIMITS
    return min(high, max(low, heat))


def advise_auction_team(
    model: TeamModel,
    levels: ReplacementLevels,
    mine: Sequence[Asset],
    available: Sequence[Asset],
    teams: Sequence[TeamState],
    me: TeamState,
    *,
    adp: Mapping[str, float],
    pool: int,
    prices_missing: int = 0,
    options: int = AUCTION_OPTIONS,
    roster: RosterRequirements | None = None,
    heat: float = 1.0,
) -> AuctionAdvice:
    """The auction advice for team ``me`` (holding ``mine``) with ``available`` unsold.
    ``teams`` are all the teams, ``me`` among them; ``adp`` and ``pool`` are as
    :func:`money_shares` takes them. ``roster``: the league's, for the last spots and
    the price decay (see the module docstring); without it no player is held to
    filling a slot and prices fall off as in a one-QB league. ``heat``: the room's
    (:func:`room_heat`), which scales every price over $1."""
    if me.budget_left is None or me.max_bid is None:
        raise AuctionUnavailableError("the auction budget is not known")
    others = [team for team in teams if team.manager_id != me.manager_id]
    ceiling = max((team.max_bid or 0 for team in others if team.roster_spots_left > 0), default=0)
    # The money a room would spend if every team had as much per open spot as the
    # other teams have, or as this one has.
    spots = sum(team.roster_spots_left for team in teams)
    theirs, own = per_spot(others) * spots, per_spot([me]) * spots
    shares = money_shares(available, adp, pool, price_decay(roster))
    per_point = share_per_point(available, levels, shares)
    rate, my_rate = theirs * per_point, own * per_point

    def priced(heat: float) -> dict[str, float]:
        return {
            asset.player_id: max(
                MIN_AUCTION_BID,
                min(MIN_AUCTION_BID + heat * theirs * shares.get(asset.player_id, 0.0), ceiling),
            )
            for asset in available
        }

    prices = priced(heat)
    # Players to put up are chosen at the usual prices: the heat was measured on what
    # rooms pay, not on what a team is left holding when nobody bids on its nominee.
    usual = {key: round(price) for key, price in priced(1.0).items()}
    spots = len(mine) + me.roster_spots_left
    starts_only = _starts_only(roster, mine, me)
    limits = roster.position_limits if roster is not None else {}
    room = room_left(teams, me, limits, None)
    closed = {position for position, left in room.items() if left <= 0}
    valued: list[AuctionOption] = []
    if me.roster_spots_left > 0:
        base = model.strength(mine, spots)
        gains = [
            (asset, asset.position, model.strength([*mine, asset], spots) - base)
            for asset in sorted(available, key=lambda a: (-a.points, a.player_id))[:MAX_VALUED]
            if asset.position is not None
        ]
        # Money left at the end buys nothing: spend it on the best players left.
        usable = (
            gain
            for _, position, gain in gains
            if position not in closed and (starts_only is None or starts_only(position))
        )
        bids = None
        if roster is not None:
            bids = plan_bids(
                model,
                levels,
                mine,
                [asset for asset, position, _ in gains if position not in closed],
                prices,
                roster=roster,
                spots=me.roster_spots_left,
                money=spare(me),
                budget_room=(me.budget_left + (me.budget_spent or 0)) * len(teams),
            )
        if bids is None:
            my_rate = max(my_rate, spend_down_rate(spare(me), me.roster_spots_left, usable))
        elif roster is not None and roster.count(RosterSlot.BENCH) > bench_room(roster):
            # A bench deeper than the plan fills: late on it has a use for fewer players
            # than there are spots left, and the $1 kept for a spot over buys nothing else.
            # It goes on the best of the others, never on a second kicker or defense.
            over = me.roster_spots_left - _planned_uses(gains, bids, roster, mine)
            unplanned = (
                (gain, asset.player_id)
                for asset, position, gain in gains
                if gain > 0
                and position not in closed
                and position not in (Position.K, Position.DEF)
                and round(bids.get(asset.player_id, 0.0)) < MIN_AUCTION_BID
            )
            for _, player_id in heapq.nlargest(over, unplanned):
                bids[player_id] = MIN_AUCTION_BID
        for asset, position, gain in gains:
            if bids is not None:
                worth = round(bids.get(asset.player_id, 0.0))
            else:
                worth = round(MIN_AUCTION_BID + my_rate * gain) if gain > 0 else 0
            if starts_only is not None:
                # The slot has to be filled, at $1 at least, whatever a later sale
                # might bring; nobody else is of any use.
                worth = max(worth, MIN_AUCTION_BID) if starts_only(position) else 0
            if position in closed:
                worth = 0
            valued.append(
                AuctionOption(
                    player_id=asset.player_id,
                    name=asset.name,
                    position=position,
                    points=round(asset.points, 1),
                    gain=round(gain, 2),
                    worth=worth,
                    price=round(prices[asset.player_id]),
                    bid_up_to=min(worth, me.max_bid),
                )
            )
    ranked = sorted(valued, key=lambda o: (-o.worth, -o.gain, o.price, o.player_id))
    # The one who puts a player up keeps him at the opening bid if nobody bids more.
    # Stuck with him, the team has spent a roster spot on him that the best player the
    # room leaves at $1 could have filled, so only a player who adds at least as much
    # is put up.
    spot = max(
        (
            o.gain
            for o in valued
            if usual[o.player_id] <= MIN_AUCTION_BID and o.position not in closed
        ),
        default=0.0,
    )
    drains = sorted(
        (
            o
            for o in valued
            if usual[o.player_id] >= NOMINATION_MIN_PRICE
            and o.worth >= MIN_AUCTION_BID
            and usual[o.player_id] > o.worth
            and o.gain >= spot
        ),
        key=lambda o: (o.worth - usual[o.player_id], -usual[o.player_id], o.player_id),
    )
    return AuctionAdvice(
        budget_left=me.budget_left,
        spots_left=me.roster_spots_left,
        max_bid=me.max_bid,
        others_max_bid=ceiling,
        room_money=sum(spare(team) for team in teams),
        room_heat=round(heat, 3),
        dollars_per_point=round(rate, 4),
        my_dollars_per_point=round(my_rate, 4),
        prices_missing=prices_missing,
        options=tuple(ranked[:options]),
        unlisted=tuple(ranked[options:]),
        nominate=tuple(drains[:NOMINATIONS]),
    )


def _planned_uses(
    gains: Sequence[tuple[Asset, Position, float]],
    bids: Mapping[str, float],
    roster: RosterRequirements,
    mine: Sequence[Asset],
) -> int:
    """How many of the team's open spots already have a use: one for each player the plan
    bids on, and one for each open kicker and defense slot, which has to be filled whoever
    is left (and holds one, however many of them are worth a bid)."""
    fill = fill_lineup(roster, [asset.position for asset in mine])
    late = (Position.K, Position.DEF)
    wanted = sum(
        position not in late and round(bids.get(asset.player_id, 0.0)) >= MIN_AUCTION_BID
        for asset, position, _ in gains
    )
    return wanted + sum(fill.open_dedicated_slots_for(position) for position in late)


def _starts_only(
    roster: RosterRequirements | None, mine: Sequence[Asset], me: TeamState
) -> Callable[[Position], bool] | None:
    """Once the team has no more spots than open starting slots: whether a player of a
    position fills one. ``None`` while it has spots to spare (or with no roster)."""
    if roster is None:
        return None
    held = [asset.position for asset in mine]
    open_now = fill_lineup(roster, held).open_starters
    if me.roster_spots_left > open_now:
        return None
    return lambda position: fill_lineup(roster, [*held, position]).open_starters < open_now


def _asset(player_id: str, one: Adjusted, fallback: Position | None = None) -> Asset:
    return Asset(
        player_id=player_id,
        name=one.baseline.name,
        position=one.baseline.position or fallback,
        points=one.points,
        spread=one.spread_points,
        upside=one.upside_points,
    )


def _board_levels(
    engine: DraftEngine, available: Mapping[str, Adjusted], teams: Sequence[TeamState]
) -> ReplacementLevels:
    """The replacement levels for the players unsold and every team's open slots, as
    the snake advice works them out (``recommend.live.advise_draft``)."""
    roster = engine.context.roster
    demand = Demand.from_open_slots((team.open_slots for team in teams), roster)
    return replacement_levels(
        ((one.baseline.position, one.points) for one in available.values()),
        demand,
        bench_filled=max(0, len(teams) * roster.slots.get(RosterSlot.BENCH, 0) - demand.bench),
    )


def open_levels(
    engine: DraftEngine, baselines: Sequence[Baseline], findings: Iterable[Finding] = ()
) -> ReplacementLevels:
    """The replacement levels of the draft as it stands for these players' points, as the
    advice works them out."""
    everyone, _ = adjust(baselines, findings)
    taken = gone_keys(engine, everyone)
    available = {key: one for key, one in everyone.items() if key not in taken}
    return _board_levels(engine, available, engine.snapshot().teams)


def advise_auction(
    engine: DraftEngine,
    manager_id: str,
    baselines: Sequence[Baseline],
    findings: Iterable[Finding] = (),
    *,
    adp: Mapping[str, float],
    combining: CombineSettings | None = None,
    team: TeamSettings | None = None,
    options: int = AUCTION_OPTIONS,
) -> tuple[AuctionAdvice, ReplacementLevels, tuple[str, ...], int]:
    """Auction advice for ``manager_id``, with the replacement levels it used, the
    team's players that have no projection (names; counted at their replacement
    level) and how many findings were about players with no baseline. ``adp``: each
    player's draft position on the ADP list for the league's format, by player key
    (the same keys as the baselines). ``options``: how many players to list, most
    worth first.

    Raises ``KeyError`` for a manager not in the draft and
    :class:`AuctionUnavailableError` for a draft that is not an auction or with no
    ADP list."""
    context = engine.context
    if context.settings.draft_type is not DraftType.AUCTION:
        raise AuctionUnavailableError("not an auction draft")
    if not adp:
        raise AuctionUnavailableError("there is no ADP list to price the players by")
    snapshot = engine.snapshot()
    states = {state.manager_id: state for state in snapshot.teams}
    if manager_id not in states:
        raise KeyError(f"no manager {manager_id!r} in draft {context.draft_id}")
    me = states[manager_id]
    everyone, stray = adjust(baselines, findings, combining)
    taken = gone_keys(engine, everyone)
    available = {key: one for key, one in everyone.items() if key not in taken}
    levels = _board_levels(engine, available, snapshot.teams)
    mine: list[Asset] = []
    unknown: list[str] = []
    by_name = found_by_name(engine, snapshot.teams, everyone)
    for entry in me.entries:
        player = entry.player
        known = everyone.get(player.player_key) or by_name.get(player.player_key)
        if known is not None:
            mine.append(_asset(player.player_key, known, fallback=player.position))
        else:
            unknown.append(player.name or player.player_key)
            mine.append(
                Asset(
                    player_id=player.player_key,
                    name=player.name,
                    position=player.position,
                    points=levels.of(player.position),
                )
            )
    missing = sum(
        1 for pick in snapshot.picks if pick.auction_amount is None and not pick.is_keeper
    )
    sales = [
        Sale(pick.manager.platform_id, pick.player.player_key, pick.auction_amount, pick.is_keeper)
        for pick in sorted(snapshot.picks, key=lambda pick: pick.pick_no)
    ]
    heat = room_heat(
        sales,
        adp,
        teams=context.settings.teams,
        budget=context.settings.auction_budget or 0,
        roster_size=context.roster.size,
        decay=price_decay(context.roster),
    )
    sheet = advise_auction_team(
        TeamModel(context.roster, levels, team),
        levels,
        mine,
        [_asset(key, one) for key, one in available.items()],
        snapshot.teams,
        me,
        adp=adp,
        pool=context.settings.teams * context.roster.size,
        prices_missing=missing,
        options=options,
        roster=context.roster,
        heat=heat,
    )

    def with_team(option: AuctionOption) -> AuctionOption:
        update: dict[str, str | int | None] = {
            "nfl_team": available[option.player_id].baseline.nfl_team
        }
        if context.platform is Platform.SLEEPER and context.dynasty_kind is None:
            update.update(
                price_range(
                    option.price,
                    context.settings.auction_budget or 0,
                    context.roster.is_superflex,
                    sheet.others_max_bid,
                )
            )
        return option.model_copy(update=update)

    sheet = sheet.model_copy(
        update={
            "options": tuple(map(with_team, sheet.options)),
            "unlisted": tuple(map(with_team, sheet.unlisted)),
            "nominate": tuple(map(with_team, sheet.nominate)),
        }
    )
    return sheet, levels, tuple(unknown), stray
