"""Advice for an auction draft: what each player still unsold is worth to one team, what
the room is likely to pay for him, and the most to bid.

**The room's prices.** Every team still has to fill each open roster spot, at $1 a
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

**Worth to a team.** A player's worth to a team is what he adds to its strength
(:class:`~ontheclock.recommend.team.TeamModel`: his place in the lineup or on the bench,
against the replacement level of the slot he fills) at the team's own price of a
point: what a room would pay for the points above replacement of the players its open
starting slots will take (``ReplacementLevels.starters``), if every team had as much
spare money per open spot as this one. A team with more money per spot than the
others can pay more for the same points, and one that has spent big less. Two players
at one position are not worth the sum of their worths: each is valued against the
roster as it is now. Once a team has no more spots than open starting slots, only a
player who fills one is worth anything to it, and each such player at least $1: anyone
else would leave a starting slot empty at the end, and the slot must be bought.

Worth comes from the projections and price from the draft positions, so they differ
where the two disagree: that difference is the edge, as the pick odds are in a snake
draft. They differ for other reasons too. A team's worth counts a bench player (what
he covers, and his chance to break out), so a backup can be worth a few dollars to a
team and still go for $1. And worth is linear in points while rooms pay less per point
for the very best players, so a star can be worth more than he goes for.

**The most to bid** is the worth, never more than the team can bid and still fill
every other spot at $1 (``TeamState.max_bid``). In an auction the winner pays about
the second-highest bid, so bidding up to the worth costs nothing when nobody else
values the player as much.

There are no pick odds here: an auction has no order of picks to predict, and the
pick model does not predict auctions.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence

from pydantic import Field

from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.domain.models import DomainModel, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.lineup import fill_lineup
from ontheclock.engine.state import MIN_AUCTION_BID, TeamState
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


class AuctionAdvice(DomainModel):
    budget_left: int
    spots_left: int
    max_bid: int
    """The most the team can bid and still fill every other spot at $1."""
    others_max_bid: int
    """The most any other team can bid: no player goes for more unless this team
    bids it."""
    room_money: int
    """The room's spare money: the budgets left, less $1 for every open spot."""
    dollars_per_point: float = Field(ge=0)
    """The other teams' price of a point over replacement (see the module docstring)."""
    my_dollars_per_point: float = Field(ge=0)
    """The team's own price of a point."""
    prices_missing: int = 0
    """Players sold whose price the board does not have. Their teams' budgets then look
    fuller than they are, and every price here is too high by about their share."""
    options: tuple[AuctionOption, ...] = ()
    """Most worth to the team first."""
    nominate: tuple[AuctionOption, ...] = ()
    """Players the room will pay well for and the team has little use for: put up, they
    take money from the others. Only players who add as much to the team as the best
    player the room leaves at $1, since the one who puts a player up opens the bidding
    at $1 and keeps him, in that spot, if nobody bids more."""


class AuctionUnavailableError(Exception):
    """Raised when there is nothing to advise: not an auction, or no budget known."""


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


def spare(team: TeamState) -> int:
    """A team's money above $1 for each open spot (0 if it has no budget known)."""
    if team.budget_left is None:
        return 0
    return max(0, team.budget_left - MIN_AUCTION_BID * team.roster_spots_left)


def per_spot(teams: Iterable[TeamState]) -> float:
    """The spare money of ``teams`` for each of their open spots (0 with none open)."""
    money = spots = 0
    for team in teams:
        money += spare(team)
        spots += team.roster_spots_left
    return money / spots if spots else 0.0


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
) -> AuctionAdvice:
    """The auction advice for team ``me`` (holding ``mine``) with ``available`` unsold.
    ``teams`` are all the teams, ``me`` among them; ``adp`` and ``pool`` are as
    :func:`money_shares` takes them. ``roster``: the league's, for the last spots and
    the price decay (see the module docstring); without it no player is held to
    filling a slot and prices fall off as in a one-QB league."""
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
    prices = {
        asset.player_id: max(
            MIN_AUCTION_BID,
            min(MIN_AUCTION_BID + theirs * shares.get(asset.player_id, 0.0), ceiling),
        )
        for asset in available
    }
    spots = len(mine) + me.roster_spots_left
    starts_only = _starts_only(roster, mine, me)
    valued: list[AuctionOption] = []
    if me.roster_spots_left > 0:
        base = model.strength(mine, spots)
        for asset in sorted(available, key=lambda a: (-a.points, a.player_id))[:MAX_VALUED]:
            if asset.position is None:
                continue
            gain = model.strength([*mine, asset], spots) - base
            worth = round(MIN_AUCTION_BID + my_rate * gain) if gain > 0 else 0
            if starts_only is not None:
                # The slot has to be filled, at $1 at least, whatever a later sale
                # might bring; nobody else is of any use.
                worth = max(worth, MIN_AUCTION_BID) if starts_only(asset.position) else 0
            valued.append(
                AuctionOption(
                    player_id=asset.player_id,
                    name=asset.name,
                    position=asset.position,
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
    spot = max((o.gain for o in valued if o.price <= MIN_AUCTION_BID), default=0.0)
    drains = sorted(
        (
            o
            for o in valued
            if o.price >= NOMINATION_MIN_PRICE
            and o.worth >= MIN_AUCTION_BID
            and o.price > o.worth
            and o.gain >= spot
        ),
        key=lambda o: (o.worth - o.price, -o.price, o.player_id),
    )
    return AuctionAdvice(
        budget_left=me.budget_left,
        spots_left=me.roster_spots_left,
        max_bid=me.max_bid,
        others_max_bid=ceiling,
        room_money=sum(spare(team) for team in teams),
        dollars_per_point=round(rate, 4),
        my_dollars_per_point=round(my_rate, 4),
        prices_missing=prices_missing,
        options=tuple(ranked[:options]),
        nominate=tuple(drains[:NOMINATIONS]),
    )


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


def advise_auction(
    engine: DraftEngine,
    manager_id: str,
    baselines: Sequence[Baseline],
    findings: Iterable[Finding] = (),
    *,
    adp: Mapping[str, float],
    combining: CombineSettings | None = None,
    team: TeamSettings | None = None,
) -> tuple[AuctionAdvice, ReplacementLevels, tuple[str, ...], int]:
    """Auction advice for ``manager_id``, with the replacement levels it used, the
    team's players that have no projection (names; counted at their replacement
    level) and how many findings were about players with no baseline. ``adp``: each
    player's draft position on the ADP list for the league's format, by player key
    (the same keys as the baselines).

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
    taken = engine.taken_player_keys()
    available = {key: one for key, one in everyone.items() if key not in taken}
    levels = _board_levels(engine, available, snapshot.teams)
    mine: list[Asset] = []
    unknown: list[str] = []
    for entry in me.entries:
        player = entry.player
        known = everyone.get(player.player_key)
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
        roster=context.roster,
    )

    def with_team(option: AuctionOption) -> AuctionOption:
        return option.model_copy(update={"nfl_team": available[option.player_id].baseline.nfl_team})

    sheet = sheet.model_copy(
        update={
            "options": tuple(map(with_team, sheet.options)),
            "nominate": tuple(map(with_team, sheet.nominate)),
        }
    )
    return sheet, levels, tuple(unknown), stray
