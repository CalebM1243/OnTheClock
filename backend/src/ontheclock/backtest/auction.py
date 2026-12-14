"""Replay a finished auction with one seat bidding as the auction advice says.

The other teams buy what they really bought, at the prices they really paid. The seat
bids only on the player up for sale, up to the advice's most for him (``bid_up_to``,
if he is among the options the panel is sent), from a sheet made before the sale with
nothing known of how it went:

* The seat's real manager bought him for X: the advice buys him for X if its most is
  X or more. Otherwise he leaves the board unsold (as in the snake replay, the real
  manager's players leave at their real sale, so the advice can't pass on a player its
  manager paid up for and get him cheap later when nobody else bids).
* Another team bought him for X: that team was willing to pay X and maybe more; how
  much more nobody recorded. The replay takes its limit as X plus the headroom
  measured for his price band in real rooms (:data:`HEADROOM`), or X times
  (1 + ``margin``) when a flat margin is given, and always at least $1 over X. The
  advice gets him only if its most is over that limit, and then pays $1 over it, as
  an open auction ends (``pay="next"``), or its own most (``pay="max"``: as if the
  other team stopped just short of it, a doubly cautious reading). ``margin=0`` is
  the hopeful bound (the other team would not have paid a dollar more); an infinite
  margin the pessimistic one (the advice never outbids anyone, so it can only keep
  some of its manager's buys). Either way the other
  team's roster is still scored as it really was, so the advice never weakens a rival
  by outbidding it, and later sales keep their real prices although the team it
  outbid has that money left to spend.

Nominations stay in their real order: the replay tests the advice's bidding and
budget, not which players it puts up. Spots still open after the last sale are filled
at $1 each with the advice's best option nobody bought.

Only auctions that can be replayed faithfully are used (:func:`auction_left_out`):
complete auctions of real redraft leagues with every price known, without kept players
or defensive-player slots, no team over its budget, and sales in the order they
happened.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from ontheclock.backtest.replay import context_for, manager_id, player_key
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.domain.models import PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import MIN_AUCTION_BID
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import IDP_SLOTS
from ontheclock.recommend.auction import AuctionAdvice
from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.team import TeamSettings
from ontheclock.sanity.auction import SHOWN, sale_event
from ontheclock.valuation.value import Baseline

PAY_RULES = ("next", "max")
HEADROOM: tuple[tuple[float, float], ...] = (
    (40.0, 0.18),
    (20.0, 0.23),
    (10.0, 0.42),
    (5.0, 0.88),
    (3.0, 1.11),
    (0.0, 0.82),
)
"""How far over his price the real buyer of a player is taken to have been willing to
go, by price band: (lowest price in the band, headroom), the price counted in a
12-team, $200 room (:data:`REFERENCE_MONEY`). Measured from how much the same
player's price varies between rooms (1,123 Sleeper redraft auctions of 2024, a season
no replay uses): the price is the second-highest bidder's limit, so the spread of one
player's price between rooms (log sd, room heat removed: 0.19 for $40 and up, 0.23
$20-40, 0.39 $10-20, 0.70 $5-10, 0.83 $3-5, 0.66 under $3) says how far the winner's
limit tends to sit above it: these are the medians for 8 bidders (4 to 12 change them
by a few points). Rooms also differ in scoring and week, so the spread between rooms
overstates the spread within one; cheap players spread most because many go for $1
in one room and several dollars in another."""
REFERENCE_MONEY = 12 * 200
"""The room money the price bands of :data:`HEADROOM` are counted in."""
MAX_TEAMS = 20
MAX_ROUNDS = 30
MIN_BUDGET = 100
MAX_BUDGET = 1_000
"""Budgets outside these are typos or play money, not a league's auction."""
MIN_SPENT = 0.85
"""The least share of the room's money that must have been spent: less means many
sales were left off the board (or the room gave up), and the replay can't follow it."""
MAX_SAME_BUYER = 0.35
"""The most a buyer may follow himself in the sale order. In a live auction a team
buys about one sale in every ``teams`` in a row; boards typed in after the auction,
team by team, show long runs and their order says nothing about when players went."""


def auction_left_out(
    draft: CorpusDraft,
    *,
    include_mocks: bool = False,
    weeks: tuple[str, str] | None = None,
) -> str | None:
    """Why the auction ``draft`` can't be replayed, or ``None`` if it can.
    ``weeks``: the first and last ISO week a draft may start in."""
    return _league_left_out(draft, include_mocks, weeks) or _sales_left_out(draft)


def _league_left_out(
    draft: CorpusDraft, include_mocks: bool, weeks: tuple[str, str] | None
) -> str | None:
    if draft.draft_type is not DraftType.AUCTION:
        return "not an auction"
    if draft.is_mock and not include_mocks:
        return "mock draft"
    if draft.league_kind not in (LeagueKind.REDRAFT, LeagueKind.MOCK):
        return "keeper or dynasty league"
    if not 2 <= draft.teams <= MAX_TEAMS or draft.rounds > MAX_ROUNDS:
        return "board too large"
    if any(draft.roster_slots.get(slot) for slot in IDP_SLOTS):
        return "defensive-player slots"
    label = (draft.scoring_type or "").lower()
    if "idp" in label or "dynasty" in label:
        return "defensive-player or dynasty rankings"
    starters = sum(n for slot, n in draft.roster_slots.items() if slot.is_starter)
    if not 1 <= starters <= draft.rounds:
        return "fewer roster spots than starting slots"
    if draft.auction_budget is None or not MIN_BUDGET <= draft.auction_budget <= MAX_BUDGET:
        return "budget missing or odd"
    if weeks is not None:
        if draft.start_week is None:
            return "start week unknown"
        if not weeks[0] <= draft.start_week <= weeks[1]:
            return "outside the weeks asked for"
    return None


def _sales_left_out(draft: CorpusDraft) -> str | None:
    """Why the sales rule the auction out, if they do."""
    picks = draft.picks
    if any(pick.is_keeper for pick in picks):
        return "kept players"
    if [pick.pick_no for pick in picks] != list(range(1, draft.total_picks + 1)):
        return "incomplete board"
    if Counter(pick.team for pick in picks) != Counter(
        {team: draft.rounds for team in range(1, draft.teams + 1)}
    ):
        return "incomplete board"
    if len({pick.player_id for pick in picks}) != len(picks):
        return "a player sold twice"
    if any(pick.amount is None or pick.amount < 0 for pick in picks):
        return "prices missing"
    budget = draft.auction_budget or 0
    spent = Counter[int]()
    for pick in picks:
        spent[pick.team] += pick.amount or 0
    if max(spent.values()) > budget:
        return "a team over its budget"
    if sum(spent.values()) < MIN_SPENT * budget * draft.teams:
        return "too little of the money spent"
    same = sum(a.team == b.team for a, b in pairwise(picks))
    if same > MAX_SAME_BUYER * (len(picks) - 1):
        return "sales out of order"
    return None


class AuctionBidder:
    """The seat's bids: the live auction advice, as a person reading the panel
    follows it (only the first :data:`SHOWN` options)."""

    def __init__(
        self,
        baselines: Sequence[Baseline],
        adp: Mapping[str, float],
        *,
        team: TeamSettings | None = None,
    ) -> None:
        self.baselines = baselines
        self.adp = adp
        self.team = team
        self.fell_back = 0
        """Spots filled at the end with no option of the advice's to fill them."""

    def sheet(self, engine: DraftEngine, manager: str, gone: frozenset[str]) -> AuctionAdvice:
        """The panel's auction advice; ``gone`` players (platform ids) are off the
        board although no sale on the engine took them."""
        baselines = self.baselines
        if gone:
            baselines = [b for b in baselines if b.player_id.removeprefix("sleeper:") not in gone]
        advice = advise_draft(engine, manager, baselines, team=self.team, adp=self.adp)
        if advice.auction is None:
            raise ValueError("the advice gave no auction sheet")
        return advice.auction

    def most(
        self, engine: DraftEngine, manager: str, player: PlayerRef, gone: frozenset[str]
    ) -> int:
        """The most the panel says to bid on ``player`` (0 if he is not shown), no more
        than the team can bid."""
        sheet = self.sheet(engine, manager, gone)
        for option in sheet.options[:SHOWN]:
            if option.player_id == player.player_key:
                return min(option.bid_up_to, sheet.max_bid)
        return 0

    def last_pick(
        self,
        engine: DraftEngine,
        manager: str,
        gone: frozenset[str],
        left: Mapping[str, PlayerRef],
    ) -> PlayerRef:
        """The player to buy for $1 once every sale is over: the advice's first option
        among the unsold ``left`` (by player key), else the one projected best."""
        for option in self.sheet(engine, manager, gone).options:
            if option.player_id in left:
                return left[option.player_id]
        self.fell_back += 1
        points = {b.player_id: b.points for b in self.baselines}
        return max(left.values(), key=lambda p: (points.get(p.player_key, 0.0), p.platform_id))


@dataclass
class AuctionReplay:
    """A replayed auction."""

    seat: int
    rosters: dict[int, list[str]]
    """Board column -> the player ids it ended with, in the order bought. Other teams
    keep their real rosters, players the seat outbid them for included."""
    paid: dict[str, int] = field(default_factory=dict)
    """The seat's players (platform id) -> what it paid."""
    outbid: list[str] = field(default_factory=list)
    """Players the seat bought that another team really bought."""
    outbid_prices: dict[str, int] = field(default_factory=dict)
    """What the other team really paid for each of them."""
    gone: list[str] = field(default_factory=list)
    """The real manager's buys the seat passed on (they left the board unsold)."""
    filled: list[str] = field(default_factory=list)
    """Players bought for $1 after the last sale, for spots still open."""
    money_left: int = 0


def replay_auction(
    draft: CorpusDraft,
    seat: int,
    bidder: AuctionBidder | None,
    *,
    players: Mapping[str, PlayerRef],
    pay: str = "next",
    margin: float | None = None,
) -> AuctionReplay:
    """Replay the auction ``draft`` with ``bidder`` bidding for column ``seat`` (see
    the module docstring for ``pay`` and ``margin``; ``None``: the measured headroom
    by price band). ``bidder=None`` replays it as it happened. ``players``: what is
    known of every player by id (one missing is built from the sale)."""
    if pay not in PAY_RULES:
        raise ValueError(f"pay must be one of {', '.join(PAY_RULES)}")
    if margin is not None and not margin >= 0:
        raise ValueError("margin must be >= 0")
    if not 1 <= seat <= draft.teams:
        raise ValueError(f"seat {seat} is not a column of a {draft.teams}-team board")
    if draft.draft_type is not DraftType.AUCTION:
        raise ValueError("not an auction")
    known = _known(draft, players)
    real: dict[int, list[str]] = {slot: [] for slot in range(1, draft.teams + 1)}
    for pick in draft.picks:
        real[pick.team].append(pick.player_id)
    result = AuctionReplay(seat=seat, rosters=real)
    if bidder is None:
        result.paid = {p.player_id: p.amount or 0 for p in draft.picks if p.team == seat}
        spent = sum(result.paid.values())
        result.money_left = (draft.auction_budget or 0) - spent
        return result
    context = context_for(draft)
    engine = DraftEngine(context)
    me = manager_id(seat)
    result.rosters = {**real, seat: []}
    scale = REFERENCE_MONEY / ((draft.auction_budget or REFERENCE_MONEY) * draft.teams)
    for pick in draft.picks:
        player = known[pick.player_id]
        price = pick.amount or 0
        mine = engine.team(me).roster_spots_left > 0
        most = bidder.most(engine, me, player, frozenset(result.gone)) if mine else 0
        if pick.team == seat:
            winner = me if mine and most >= price else None
        else:
            limit = their_limit(price, margin, scale)
            winner = me if mine and most > limit else manager_id(pick.team)
            if winner == me:
                price = most if pay == "max" else int(limit) + 1
        if winner is None:
            result.gone.append(pick.player_id)
            continue
        engine.apply(sale_event(context, len(engine.picks) + 1, winner, player, price))
        if winner == me:
            result.rosters[seat].append(pick.player_id)
            result.paid[pick.player_id] = price
            if pick.team != seat:
                result.outbid.append(pick.player_id)
                result.outbid_prices[pick.player_id] = pick.amount or 0
    _fill(engine, me, bidder, known, result)
    result.money_left = engine.team(me).budget_left or 0
    return result


def headroom(price: float) -> float:
    """The measured headroom (:data:`HEADROOM`) of a player sold for ``price`` in a
    room of :data:`REFERENCE_MONEY`."""
    return next(room for low, room in HEADROOM if price >= low)


def their_limit(price: int, margin: float | None, scale: float = 1.0) -> float:
    """The most the team that really bought a player for ``price`` is taken to have
    been willing to pay, in whole dollars: ``price`` times 1 + ``margin`` (``None``:
    the measured headroom of his price band, the price times ``scale`` being his price
    in a room of :data:`REFERENCE_MONEY`), and at least $1 over ``price`` unless the
    margin is 0 (the hopeful bound)."""
    if margin is not None and math.isinf(margin):
        return math.inf
    if margin == 0:
        return float(price)
    share = headroom(price * scale) if margin is None else margin
    return float(max(price + 1, math.floor(price * (1 + share))))


def _known(draft: CorpusDraft, players: Mapping[str, PlayerRef]) -> dict[str, PlayerRef]:
    """``players``, plus every player sold that it does not know (built from the sale)."""
    known = dict(players)
    for pick in draft.picks:
        if pick.player_id not in known:
            known[pick.player_id] = PlayerRef(
                platform_id=pick.player_id,
                player_key=player_key(pick.player_id),
                name=pick.name,
                position=pick.position,
                nfl_team=pick.nfl_team,
            )
    return known


def _fill(
    engine: DraftEngine,
    me: str,
    bidder: AuctionBidder,
    known: Mapping[str, PlayerRef],
    result: AuctionReplay,
) -> None:
    """Buy the seat's open spots for $1 each, after the last sale."""
    sold = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()}
    sold |= {pid for roster in result.rosters.values() for pid in roster}
    sold |= set(result.gone)
    gone = frozenset(result.gone)
    while engine.team(me).roster_spots_left > 0:
        left = {p.player_key: p for pid, p in known.items() if pid not in sold}
        if not left:
            raise LookupError("nobody is left to fill the seat's spots")
        player = bidder.last_pick(engine, me, gone, left)
        engine.apply(sale_event(engine.context, len(engine.picks) + 1, me, player, MIN_AUCTION_BID))
        sold.add(player.platform_id)
        result.rosters[result.seat].append(player.platform_id)
        result.paid[player.platform_id] = MIN_AUCTION_BID
        result.filled.append(player.platform_id)
