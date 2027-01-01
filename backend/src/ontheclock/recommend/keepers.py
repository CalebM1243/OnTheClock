"""The keeper calculator: which of a team's keeper candidates to keep, before the draft.

A keeper costs a draft pick (a snake draft: the pick in the round the player costs) or
money (an auction: his keeper price). Keeping him is worth it by what he brings over
what that pick, or that money, would have brought. That difference is his *surplus*.

**Snake.** The player's value is what he adds to this team's strength
(:class:`~ontheclock.recommend.team.TeamModel`, in this league's lineup, against the
league's replacement levels before the draft): the same value the pick advice uses.
The pick he costs is worth the best player the team can expect to take there. Every
player has a chance of still being on the board at that pick, from where the league
format's ADP list puts him (:data:`PLAYER_ODDS`, fitted on real drafts), and the
expected best is taken the way the pick advice takes it: the best player lasts with
his chance, the next best with his chance if the best is gone, and so on. That sum
treats players as lasting independently, which they do not (when one falls, others
went instead), and the best player there is worth more alone than he adds to a team
that goes on drafting: the later picks fill much of the hole an earlier one leaves. So
it is scaled to what the pick really added to the finished team when drafts were
replayed with the keeper kept and thrown back (:data:`WORTH_SCALE`). The candidate is
on the board too: a player who would last to his own cost round anyway has little
surplus.

**Together.** Keepers are not worth their separate surpluses added up: two backs and
one starting back slot, and the lineup takes one of them as a starter and the other as
a bench player. So every set of up to ``max_keepers`` candidates (each in a different
round) is valued as a whole: the team's strength with the set kept, less what each
pick spent would have brought. The best set is the one to keep, and each candidate's
*gain* is what the set loses without him. What the pick spent would have brought
is taken one pick at a time: a second quarterback kept does not make the later pick
worth less.

**Auction.** A keeper's price against what the room would pay for him
(:func:`~ontheclock.recommend.auction.money_shares`: his share of all the money in the
league by his place on the ADP list, with the :data:`PRICE_DECAY` of the league's
lineup). Surplus is dollars; together, a set is the sum of its surpluses, each counted
for the share of the player's strength the lineup still has use for with the others
kept, and the set must leave $1 for each of the team's other roster spots.

Nothing here fetches anything: the caller brings the baselines (projected season
points in the league's scoring, keyed by player key such as ``sleeper:4046``), the
findings, and ADP places.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import Field

from ontheclock.domain.draft_order import pick_no_for
from ontheclock.domain.enums import DraftType, Position
from ontheclock.domain.models import DomainModel, RosterRequirements
from ontheclock.recommend.auction import money_shares, price_decay
from ontheclock.recommend.team import Asset, TeamModel, TeamSettings
from ontheclock.valuation.combine import CombineSettings
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.replacement import Demand, replacement_levels
from ontheclock.valuation.value import Adjusted, Baseline, adjust

MAX_CANDIDATES = 16
"""Candidates compared. Every set of them is valued, so this bounds the work (at four
keepers, 2,517 sets)."""
MAX_KEEPERS = 6
MAX_TEAMS = 20
MAX_ROUNDS = 40
MAX_BUDGET = 1_000


@dataclass(frozen=True)
class Odds:
    """A player's draft pick as normal round his ADP place: ``place + shift`` with a
    spread, both growing with the place."""

    sd_base: float
    sd_rate: float
    shift_base: float = 0.0
    shift_rate: float = 0.0

    def __post_init__(self) -> None:
        values = (self.sd_base, self.sd_rate, self.shift_base, self.shift_rate)
        if not all(math.isfinite(v) for v in values):
            raise ValueError("odds must be numbers")
        if self.sd_base <= 0 or self.sd_rate < 0:
            raise ValueError("odds need sd_base > 0 and sd_rate >= 0")

    def sd(self, place: float) -> float:
        return self.sd_base + self.sd_rate * place

    def chance(self, place: float, pick_no: int) -> float:
        """The chance a player on ADP ``place`` is still on the board when ``pick_no``
        is made."""
        mean = place + self.shift_base + self.shift_rate * place
        return 1.0 - _normal_cdf((pick_no - 0.5 - mean) / self.sd(place))


PLAYER_ODDS = Odds(sd_base=7.9447, sd_rate=0.1601, shift_base=1.0129, shift_rate=0.029)
"""Fitted by ``ontheclock keepers fit`` (report: docs/KEEPERS.md) on the 2024 and 2025
Sleeper snake drafts of the crawled corpus (4,904 complete drafts) against Sleeper's ADP
list for each draft's format, by the log loss of "still on the board at pick n" for
listed players within 60 places of sampled picks. Checked on 2026's 3,023 drafts (2.2
million examples): log loss 0.411 against 0.501 for the first guess (sd 2 + 0.12 x
place, which was far too narrow), and within 0.04 of what happened in every band of
predicted chance; on 2026's keeper-league drafts alone, log loss 0.430 and within 0.03.
Players go slightly later than their place (1 + 0.03 x place) and the spread is 10
picks at place 12, 18 at 60 and 27 at 120."""
WORTH_SCALE = 0.62
WORTH_BASE = 0.0
"""A pick's worth is ``WORTH_SCALE * expected best + WORTH_BASE``: what having the pick
adds to the finished team. Fitted on 508 players kept in 38 real keeper drafts (2024 to
2026): each draft was replayed with him kept and with him thrown back and the pick
used, the rest drafted by the pick advice, and the two teams' projected strengths
compared. The scale came out at 0.60 to 0.63 whichever season was left out, and a base
didn't help. On 42 other drafts (781 kept players) the predicted gain was 0.4 points off on
average, where the line used before (0.763 x + 23.59, fitted to the best player left on
the board) was 31 too low and told teams to throw back players who helped them. See
docs/KEEPERS.md."""
POOL = 300
"""Players on the board compared at each pick (the best by their value)."""
MIN_AUCTION_PRICE = 1


class KeeperCandidate(DomainModel):
    """A player the team may keep, and what keeping him costs."""

    player_id: str = Field(min_length=1, max_length=64)
    round: int | None = Field(default=None, ge=1, le=MAX_ROUNDS)
    """The round his pick is lost in (a snake draft)."""
    price: int | None = Field(default=None, ge=0, le=MAX_BUDGET)
    """The money he costs (an auction)."""


@dataclass(frozen=True)
class KeeperSettings:
    max_keepers: int = 3
    odds: Odds = PLAYER_ODDS
    worth_scale: float = WORTH_SCALE
    worth_base: float = WORTH_BASE
    pool: int = POOL
    team: TeamSettings = field(default_factory=TeamSettings)

    def __post_init__(self) -> None:
        if not 1 <= self.max_keepers <= MAX_KEEPERS:
            raise ValueError(f"max_keepers must be 1..{MAX_KEEPERS}")
        if not (math.isfinite(self.worth_scale) and self.worth_scale > 0):
            raise ValueError("worth_scale must be a number > 0")
        if not math.isfinite(self.worth_base):
            raise ValueError("worth_base must be a number")
        if self.pool < 10:
            raise ValueError("pool must be at least 10")


class KeeperOption(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None = None
    round: int | None = None
    price: int | None = None
    points: float
    """Projected season points (research applied), in the league's scoring."""
    value: float
    """What he adds to the team's strength over the league's replacement level."""
    alternative: float
    """What the pick (or the money) he costs would otherwise bring, in the same unit
    as ``value``: snake, strength; auction, the room's price for him."""
    surplus: float
    """``value - alternative`` (auction: dollars, his worth to the room less his price)."""
    chance_there: float | None = None
    """Snake: the chance he is still on the board at his cost round's pick."""
    pick_no: int | None = None
    keep: bool = False
    """Whether he is in the best set."""
    gain: float = 0.0
    """What the best set loses without him (0 if he is not in it)."""


class KeepSet(DomainModel):
    players: tuple[str, ...]
    gain: float


class KeeperPlan(DomainModel):
    unit: str
    """``"points"`` (snake: strength) or ``"dollars"`` (auction)."""
    options: tuple[KeeperOption, ...]
    """Best surplus first."""
    best: KeepSet
    others: tuple[KeepSet, ...] = ()
    """The next best sets."""
    left_out: tuple[str, ...] = ()
    """Candidates not compared, with the reason (no projection, no cost, too many)."""
    replacement: dict[Position, float] = Field(default_factory=dict)


class KeeperError(ValueError):
    """The candidates or the league can't be compared (the message says why)."""


# --------------------------------------------------------------------------- odds


def _normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def chance_there(place: float | None, pick_no: int, settings: KeeperSettings) -> float:
    """The chance a player on ADP ``place`` is still on the board when ``pick_no`` is
    made: 1 for a player on no list."""
    if place is None:
        return 1.0
    return settings.odds.chance(place, pick_no)


def pick_number(
    round_no: int,
    teams: int,
    slot: int | None,
    *,
    draft_type: DraftType = DraftType.SNAKE,
    reversal_round: int = 0,
) -> int:
    """The overall pick of ``slot`` in round ``round_no`` (a snake draft, with a
    third-round reversal or any other from ``reversal_round``, or a linear one); the
    middle of the round when the slot is not known."""
    if slot is None:
        return (round_no - 1) * teams + (teams + 1) // 2
    return pick_no_for(
        round_no, slot, teams=teams, draft_type=draft_type, reversal_round=reversal_round
    )


def expected_best(values: Sequence[tuple[float, float]]) -> float:
    """The expected best of players with ``(value, chance there)``, best value first:
    0 for the share where none is there (the waiver wire, which the value is over)."""
    total = 0.0
    nobody_better = 1.0
    for value, chance in sorted(values, key=lambda pair: -pair[0]):
        if value <= 0:
            break
        total += nobody_better * chance * value
        nobody_better *= 1.0 - chance
    return total


# --------------------------------------------------------------------- the board


@dataclass(frozen=True)
class _Board:
    model: TeamModel
    assets: dict[str, Asset]
    adjusted: dict[str, Adjusted]
    solo: dict[str, float]
    spots: int
    empty: float

    def strength(self, keep: Iterable[str]) -> float:
        return self.model.strength([self.assets[k] for k in keep], self.spots) - self.empty


def _asset(one: Adjusted) -> Asset:
    return Asset(
        player_id=one.baseline.player_id,
        name=one.baseline.name,
        position=one.baseline.position,
        points=one.points,
        spread=one.spread_points,
        upside=one.upside_points,
    )


def _board(
    baselines: Sequence[Baseline],
    findings: Iterable[Finding],
    roster: RosterRequirements,
    teams: int,
    settings: KeeperSettings,
    combining: CombineSettings | None,
    wanted: Iterable[str],
) -> _Board:
    everyone, _ = adjust(baselines, findings, combining)
    levels = replacement_levels(
        ((one.baseline.position, one.points) for one in everyone.values()),
        Demand.before_the_draft(roster, teams),
        bench_filled=0,
    )
    model = TeamModel(roster, levels, settings.team)
    assets = {key: _asset(one) for key, one in everyone.items() if one.baseline.position}
    spots = roster.size
    empty = model.strength([], spots)
    ranked = sorted(assets, key=lambda k: (-(assets[k].points - levels.of(assets[k].position)), k))
    chosen = set(ranked[: settings.pool]) | {k for k in wanted if k in assets}
    solo = {k: model.strength([assets[k]], spots) - empty for k in sorted(chosen)}
    return _Board(model, assets, everyone, solo, spots, empty)


def team_values(
    baselines: Sequence[Baseline],
    roster: RosterRequirements,
    teams: int,
    settings: KeeperSettings | None = None,
) -> dict[str, float]:
    """What each of the best ``settings.pool`` players adds to a team in this league
    before the draft (the calculator's value): for fitting and checking it."""
    settings = settings or KeeperSettings()
    return dict(_board(baselines, (), roster, teams, settings, None, ()).solo)


# ------------------------------------------------------------------- the candidates


def _compare(
    candidates: Sequence[KeeperCandidate], known: Iterable[str]
) -> tuple[list[KeeperCandidate], list[str]]:
    """The candidates that can be compared (known, with a cost, once each, at most
    :data:`MAX_CANDIDATES`) and why the others can't."""
    have = set(known)
    kept: list[KeeperCandidate] = []
    left: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = candidate.player_id
        if key in seen:
            left.append(f"{key}: listed twice")
        elif key not in have:
            left.append(f"{key}: no projection")
        elif len(kept) >= MAX_CANDIDATES:
            left.append(f"{key}: more than {MAX_CANDIDATES} candidates")
        else:
            kept.append(candidate)
        seen.add(key)
    return kept, left


def _subsets(
    keys: Sequence[str], group: Mapping[str, int | None], most: int
) -> Iterable[tuple[str, ...]]:
    """Every set of up to ``most`` candidates, none empty, at most one a round."""
    for size in range(1, min(most, len(keys)) + 1):
        for combo in itertools.combinations(keys, size):
            rounds = [group[k] for k in combo if group[k] is not None]
            if len(rounds) == len(set(rounds)):
                yield combo


def _rank(sets: Sequence[KeepSet]) -> list[KeepSet]:
    return sorted(sets, key=lambda s: (-s.gain, len(s.players), s.players))


def _best_sets(scored: Sequence[KeepSet]) -> tuple[KeepSet, tuple[KeepSet, ...]]:
    """The best set, which may be keeping nobody, and the next three with a gain."""
    ranked = _rank([s for s in scored if s.gain > 0])
    if not ranked:
        return KeepSet(players=(), gain=0.0), ()
    return ranked[0], tuple(ranked[1:4])


def _with_kept(
    gain_of: Mapping[tuple[str, ...], float], kept: Sequence[str]
) -> tuple[KeepSet, tuple[KeepSet, ...]]:
    """:func:`_best_sets` among the sets that have every one of ``kept``, who are kept
    whatever they gain."""
    if not kept:
        return _best_sets([KeepSet(players=c, gain=g) for c, g in gain_of.items()])
    ranked = _rank([KeepSet(players=c, gain=g) for c, g in gain_of.items() if set(kept) <= set(c)])
    if not ranked:
        raise KeeperError("the players already kept can't all be kept")
    return ranked[0], tuple(ranked[1:4])


def _marginals(best: KeepSet, gain_of: Mapping[tuple[str, ...], float]) -> dict[str, float]:
    """What the best set loses without each player in it."""
    out: dict[str, float] = {}
    for key in best.players:
        rest = tuple(k for k in best.players if k != key)
        out[key] = best.gain - (gain_of.get(rest, 0.0) if rest else 0.0)
    return out


# ------------------------------------------------------------------------ snake


def _validate(teams: int, rounds: int, slot: int | None) -> None:
    if not 2 <= teams <= MAX_TEAMS:
        raise KeeperError(f"teams must be 2..{MAX_TEAMS}")
    if not 1 <= rounds <= MAX_ROUNDS:
        raise KeeperError(f"rounds must be 1..{MAX_ROUNDS}")
    if slot is not None and not 1 <= slot <= teams:
        raise KeeperError(f"draft slot must be 1..{teams}")


def plan_snake(
    candidates: Sequence[KeeperCandidate],
    baselines: Sequence[Baseline],
    roster: RosterRequirements,
    *,
    teams: int,
    rounds: int,
    slot: int | None = None,
    places: Mapping[str, float] | None = None,
    findings: Iterable[Finding] = (),
    settings: KeeperSettings | None = None,
    combining: CombineSettings | None = None,
    draft_type: DraftType = DraftType.SNAKE,
    reversal_round: int = 0,
    picks: Mapping[int, int] | None = None,
    kept: Sequence[str] = (),
) -> KeeperPlan:
    """Which candidates to keep in a snake draft: each one's surplus against the pick
    he costs, and the best set together (see the module docstring). ``places`` is the
    league format's ADP list by player key. A candidate with no round is left out.

    For a team with traded picks, ``picks`` is the overall pick it holds in each round:
    a candidate whose round it holds none in is left out. ``kept`` are candidates who
    are kept already: every set has them."""
    _validate(teams, rounds, slot)
    settings = settings or KeeperSettings()
    places = places or {}
    known = {b.player_id for b in baselines if b.position is not None}
    usable, left = _compare(candidates, known)
    costed = [c for c in usable if c.round is not None and c.round <= rounds]
    left += [f"{c.player_id}: no round in 1..{rounds}" for c in usable if c not in costed]
    if picks is not None:
        held = [c for c in costed if c.round in picks or c.player_id in kept]
        left += [f"{c.player_id}: no pick in that round" for c in costed if c not in held]
        costed = held
    if not costed:
        raise KeeperError("no candidate has a projection and a cost round")
    board = _board(
        baselines, findings, roster, teams, settings, combining, [c.player_id for c in costed]
    )
    pick_of = {
        c.player_id: (picks or {}).get(c.round or 1)
        or pick_number(
            c.round or 1, teams, slot, draft_type=draft_type, reversal_round=reversal_round
        )
        for c in costed
    }
    worth = {n: _pick_worth(board, places, n, settings) for n in set(pick_of.values())}
    keys = [c.player_id for c in costed]
    # Two already kept may share a round (the league let them).
    group = {c.player_id: None if c.player_id in kept else c.round for c in costed}
    gain_of = {
        combo: board.strength(combo) - sum(worth[pick_of[k]] for k in combo)
        for combo in _subsets(keys, group, settings.max_keepers)
    }
    best, others = _with_kept(gain_of, [k for k in kept if k in keys])
    marginal = _marginals(best, gain_of)
    options = [
        _option(c, board, pick_of[c.player_id], worth, places, settings, marginal) for c in costed
    ]
    options.sort(key=lambda o: (-o.surplus, o.player_id))
    return KeeperPlan(
        unit="points",
        options=tuple(options),
        best=KeepSet(players=best.players, gain=round(best.gain, 2)),
        others=tuple(KeepSet(players=s.players, gain=round(s.gain, 2)) for s in others),
        left_out=tuple(left),
        replacement=dict(board.model.levels.points),
    )


def _pick_worth(
    board: _Board, places: Mapping[str, float], pick_no: int, settings: KeeperSettings
) -> float:
    """What the pick is worth: the expected best of the players there, calibrated."""
    raw = expected_best(
        [(v, chance_there(places.get(k), pick_no, settings)) for k, v in board.solo.items()]
    )
    return settings.worth_scale * raw + settings.worth_base


def _option(
    candidate: KeeperCandidate,
    board: _Board,
    pick_no: int,
    worth: Mapping[int, float],
    places: Mapping[str, float],
    settings: KeeperSettings,
    marginal: Mapping[str, float],
) -> KeeperOption:
    key = candidate.player_id
    one = board.adjusted[key]
    value = board.solo[key]
    return KeeperOption(
        player_id=key,
        name=one.baseline.name,
        position=one.baseline.position,
        nfl_team=one.baseline.nfl_team,
        round=candidate.round,
        points=round(one.points, 1),
        value=round(value, 2),
        alternative=round(worth[pick_no], 2),
        surplus=round(value - worth[pick_no], 2),
        chance_there=round(chance_there(places.get(key), pick_no, settings), 3),
        pick_no=pick_no,
        keep=key in marginal,
        gain=round(marginal.get(key, 0.0), 2),
    )


# ---------------------------------------------------------------------- auction


def plan_auction(
    candidates: Sequence[KeeperCandidate],
    baselines: Sequence[Baseline],
    roster: RosterRequirements,
    *,
    teams: int,
    budget: int,
    places: Mapping[str, float],
    findings: Iterable[Finding] = (),
    settings: KeeperSettings | None = None,
    combining: CombineSettings | None = None,
    kept: Sequence[str] = (),
) -> KeeperPlan:
    """Which candidates to keep in an auction: his price against what the room would
    pay (see the module docstring). ``places`` is the league format's ADP list by
    player key; a player on no list is worth $1 to the room."""
    _validate(teams, roster.size, None)
    if not 1 <= budget <= MAX_BUDGET:
        raise KeeperError(f"budget must be 1..{MAX_BUDGET}")
    settings = settings or KeeperSettings()
    known = {b.player_id for b in baselines if b.position is not None}
    usable, left = _compare(candidates, known)
    costed = [c for c in usable if c.price is not None]
    left += [f"{c.player_id}: no price" for c in usable if c not in costed]
    if not costed:
        raise KeeperError("no candidate has a projection and a price")
    board = _board(
        baselines, findings, roster, teams, settings, combining, [c.player_id for c in costed]
    )
    market = _market(board, places, roster, teams, budget)
    keys = [c.player_id for c in costed]
    price = {c.player_id: c.price or 0 for c in costed}
    surplus = {k: market.get(k, MIN_AUCTION_PRICE) - price[k] for k in keys}
    gain_of = _auction_sets(keys, price, surplus, board, roster.size, budget, settings)
    best, others = _with_kept(gain_of, [k for k in kept if k in keys])
    marginal = _marginals(best, gain_of)
    options = [_auction_option(c, board, market, surplus, marginal) for c in costed]
    options.sort(key=lambda o: (-o.surplus, o.player_id))
    return KeeperPlan(
        unit="dollars",
        options=tuple(options),
        best=KeepSet(players=best.players, gain=round(best.gain, 2)),
        others=tuple(KeepSet(players=s.players, gain=round(s.gain, 2)) for s in others),
        left_out=tuple(left),
        replacement=dict(board.model.levels.points),
    )


def _market(
    board: _Board, places: Mapping[str, float], roster: RosterRequirements, teams: int, budget: int
) -> dict[str, float]:
    """What a room would pay for each player: $1 and his share of the money above $1 a
    roster spot, all teams' together."""
    spare = max(0, teams * (budget - roster.size))
    shares = money_shares(
        list(board.assets.values()), places, teams * roster.size, price_decay(roster)
    )
    return {k: MIN_AUCTION_PRICE + share * spare for k, share in shares.items()}


def _auction_sets(
    keys: Sequence[str],
    price: Mapping[str, int],
    surplus: Mapping[str, float],
    board: _Board,
    spots: int,
    budget: int,
    settings: KeeperSettings,
) -> dict[tuple[str, ...], float]:
    """Each affordable set's gain: its surpluses, each counted for the share of the
    player's strength the lineup still has use for with the others kept."""
    group: dict[str, int | None] = dict.fromkeys(keys)
    out: dict[tuple[str, ...], float] = {}
    for combo in _subsets(keys, group, settings.max_keepers):
        if sum(price[k] for k in combo) > budget - (spots - len(combo)) * MIN_AUCTION_PRICE:
            continue
        total = board.strength(combo)
        gain = 0.0
        for key in combo:
            solo = board.solo[key]
            rest = board.strength([k for k in combo if k != key])
            use = 1.0 if solo <= 0 else min(1.0, max(0.0, (total - rest) / solo))
            gain += surplus[key] * use if surplus[key] > 0 else surplus[key]
        out[combo] = gain
    return out


def _auction_option(
    candidate: KeeperCandidate,
    board: _Board,
    market: Mapping[str, float],
    surplus: Mapping[str, float],
    marginal: Mapping[str, float],
) -> KeeperOption:
    key = candidate.player_id
    one = board.adjusted[key]
    worth = market.get(key, MIN_AUCTION_PRICE)
    return KeeperOption(
        player_id=key,
        name=one.baseline.name,
        position=one.baseline.position,
        nfl_team=one.baseline.nfl_team,
        price=candidate.price,
        points=round(one.points, 1),
        value=round(board.solo[key], 2),
        alternative=round(worth, 2),
        surplus=round(surplus[key], 2),
        keep=key in marginal,
        gain=round(marginal.get(key, 0.0), 2),
    )
