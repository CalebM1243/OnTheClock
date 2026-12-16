"""Advice for one team in a draft the engine is following.

This is where the pieces meet: the engine says who is on which team and what is still
open, the baselines and findings say what the players are worth, and an availability
report (if the draft can be predicted) says who will last.

Nothing here fetches or stores anything. The caller brings the baselines (projected
season points per player, in this league's scoring, keyed by our player key such as
``sleeper:4046``) and the findings.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from urllib.parse import urlsplit

from pydantic import Field

from ontheclock.domain.enums import DraftType, Platform, Position, RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import TeamState
from ontheclock.prediction.live import AvailabilityReport, PlayerOdds
from ontheclock.recommend.auction import AuctionAdvice, AuctionUnavailableError, advise_auction
from ontheclock.recommend.picks import (
    LATER_WEIGHT,
    MAX_FINDING_LINKS,
    MAX_LINK_LENGTH,
    MAX_OPTION_FINDINGS,
    TOO_CLOSE,
    OddsLean,
    Advice,
    AdviceSettings,
    Candidate,
    Option,
    OptionFinding,
    advise,
)
from ontheclock.recommend.team import Asset, TeamModel, TeamSettings
from ontheclock.valuation.combine import CombineSettings, Effect
from ontheclock.valuation.findings import SEASON_GAMES, Finding
from ontheclock.valuation.replacement import Demand, replacement_levels
from ontheclock.valuation.value import Adjusted, Baseline, adjust

LIVE_TEAM = TeamSettings()
"""The team settings of the live advice: the defaults. (The measured tables
``ABSENCE`` and ``LEAD_KEPT`` cost points when replayed on real drafts and are left
out; see their notes.)"""
LIVE_ADVICE = AdviceSettings(later_weight=LATER_WEIGHT, too_close=TOO_CLOSE)
"""The advice settings of the live advice: later turns weighed, near ties settled."""


class AdviceUnavailableError(Exception):
    """This draft can't be advised on (yet): the message says why."""


class DraftAdvice(DomainModel):
    draft_id: str
    engine_version: int
    manager_id: str
    on_the_clock: bool
    pick_no: int | None
    """The pick the advice is for: the team's next one. ``None`` if it has none left."""
    following_pick_no: int | None
    odds_engine_version: int | None
    """The state of the draft the pick predictions were made for (``None``: none were
    given). When it is behind ``engine_version`` the chances are a pick or two old."""
    replacement: dict[Position, float]
    """Replacement-level points per position on the board as it stands."""
    waiver: dict[Position, float]
    roster_without_projection: tuple[str, ...] = ()
    """Players on the team with no baseline here (names). They are counted at their
    position's replacement level, which is a guess."""
    findings_without_a_player: int = 0
    advice: Advice = Field(default_factory=lambda: Advice(options=(), looked_ahead=False))
    """The pick advice. Empty in an auction, which has ``auction`` instead."""
    auction: AuctionAdvice | None = None
    """In an auction draft: what each player still unsold is worth to the team, what
    the room is likely to pay and the most to bid (``None`` in any other draft)."""


def _asset(player_id: str, one: Adjusted, fallback: Position | None = None) -> Asset:
    """A player at the position his baseline gives him, on a team or on the board, so
    that he is valued as the same player before and after he is picked. ``fallback``
    is the platform's position, for a baseline that has none."""
    return Asset(
        player_id=player_id,
        name=one.baseline.name,
        position=one.baseline.position or fallback,
        points=one.points,
        spread=one.spread_points,
        upside=one.upside_points,
    )


def _link(text: str) -> str | None:
    """``text`` if it is a plain web address a client can safely link to, else
    ``None``: http or https, a host, no spaces or control characters, not too long.
    (Research findings quote what the sources gave; a ``javascript:`` or ``data:``
    address must never reach a page as a link.)"""
    if len(text) > MAX_LINK_LENGTH or any(c.isspace() or not c.isprintable() for c in text):
        return None
    try:
        parts = urlsplit(text)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    return text


def _weight(effect: Effect) -> float:
    """How much a finding moves a player, to choose which to show: its change to
    points, the share of the season it expects him to miss, his swing and upside."""
    missed = 0.0 if effect.games is None else max(0.0, 1.0 - effect.games / SEASON_GAMES)
    return abs(effect.points_change) + missed + effect.spread + effect.upside


def option_findings(one: Adjusted) -> tuple[OptionFinding, ...]:
    """The findings behind one player's numbers that are worth showing: those that
    change anything and say why, the ones that move him most first, at most
    :data:`MAX_OPTION_FINDINGS`."""
    shown = [
        effect
        for effect in one.adjustment.effects
        if effect.moves_anything and effect.summary.strip()
    ]
    shown.sort(key=lambda effect: (-_weight(effect), effect.criterion))
    out = []
    for effect in shown[:MAX_OPTION_FINDINGS]:
        links: list[str] = []
        for text in effect.evidence:
            link = _link(text)
            if link is not None and link not in links:
                links.append(link)
            if len(links) == MAX_FINDING_LINKS:
                break
        out.append(
            OptionFinding(
                criterion=effect.criterion,
                summary=effect.summary.strip(),
                confidence=effect.confidence,
                points_change=round(effect.points_change, 4),
                games=None if effect.games is None else round(effect.games, 1),
                links=tuple(links),
            )
        )
    return tuple(out)


def _explained(option: Option, one: Adjusted | None) -> Option:
    """``option`` with its NFL team and the findings behind it."""
    if one is None:
        return option
    return option.model_copy(
        update={"nfl_team": one.baseline.nfl_team, "findings": option_findings(one)}
    )


def _leaned(
    players: Sequence[PlayerOdds], everyone: Mapping[str, Adjusted], lean: OddsLean
) -> tuple[PlayerOdds, ...]:
    """``players`` (best ADP first) with the chances of the first ``lean.board`` of them
    corrected for how the projections rank them against ADP, within their position
    (a player without a projection ranks last)."""
    board = players[: lean.board]
    by_position: dict[Position | None, list[int]] = {}
    for n, one in enumerate(board):
        by_position.setdefault(one.position, []).append(n)
    tilt = [0.0] * len(board)
    for group in by_position.values():

        def projected(n: int) -> float:
            known = everyone.get(f"{Platform.SLEEPER.value}:{board[n].player_id}")
            return 0.0 if known is None else known.points

        by_points = sorted(group, key=lambda n: -projected(n))  # (stable: ADP order on ties)
        projection_rank = {n: rank for rank, n in enumerate(by_points)}
        for adp_rank, n in enumerate(group):
            tilt[n] = math.log((adp_rank + 1) / (projection_rank[n] + 1))
    leaned = [
        one.model_copy(
            update={
                "p_next": lean.lean(one.p_next, g),
                "p_following": None if one.p_following is None else lean.lean(one.p_following, g),
                "p_after": None if one.p_after is None else lean.lean(one.p_after, g),
            }
        )
        for one, g in zip(board, tilt, strict=True)
    ]
    return (*leaned, *players[lean.board :])


def _later(chance: PlayerOdds, paired: bool) -> float | None:
    """The chance that counts as "still there at the following pick": at the first of
    two back-to-back picks, the chance for the pick after the pair."""
    return chance.p_after if paired else chance.p_following


def _room(
    teams: Iterable[TeamState],
    me: TeamState,
    limits: Mapping[Position, int],
    report: AvailabilityReport | None,
) -> dict[Position, int]:
    """Per limited position, how many more of it this team may draft.

    The limits are the ones the prediction held every team to, when there is a
    prediction, so that the advice and the odds it uses describe the same draft. Either
    way a limit that any team has gone past is dropped for everyone, as the prediction
    does: the draft room is evidently not holding teams to it. Kept players do not
    count towards a limit (see ``BatchState.open_to``)."""
    if report is not None:
        limits = report.position_limits
    if not limits:
        return {}
    most: Counter[Position] = Counter()
    mine: Counter[Position] = Counter()
    for team in teams:
        drafted = Counter(
            entry.player.position
            for entry in team.entries
            if entry.player.position is not None and not entry.is_keeper
        )
        if team.manager_id == me.manager_id:
            mine = drafted
        for position, count in drafted.items():
            most[position] = max(most[position], count)
    return {
        position: limit - mine[position]
        for position, limit in limits.items()
        if most[position] <= limit
    }


def _auction_advice(
    engine: DraftEngine,
    manager_id: str,
    baselines: Sequence[Baseline],
    findings: Iterable[Finding],
    combining: CombineSettings | None,
    team: TeamSettings | None,
    adp: Mapping[str, float] | None,
) -> DraftAdvice:
    try:
        auction, levels, unknown, stray = advise_auction(
            engine,
            manager_id,
            baselines,
            findings,
            adp=adp or {},
            combining=combining,
            team=team or LIVE_TEAM,
        )
    except AuctionUnavailableError as exc:
        raise AdviceUnavailableError(str(exc)) from None
    return DraftAdvice(
        draft_id=engine.context.draft_id,
        engine_version=engine.version,
        manager_id=manager_id,
        on_the_clock=False,
        pick_no=None,
        following_pick_no=None,
        odds_engine_version=None,
        replacement=dict(levels.points),
        waiver=dict(levels.waiver),
        roster_without_projection=unknown,
        findings_without_a_player=stray,
        auction=auction,
    )


def advise_draft(
    engine: DraftEngine,
    manager_id: str,
    baselines: Sequence[Baseline],
    findings: Iterable[Finding] = (),
    report: AvailabilityReport | None = None,
    *,
    combining: CombineSettings | None = None,
    team: TeamSettings | None = None,
    settings: AdviceSettings | None = None,
    adp: Mapping[str, float] | None = None,
) -> DraftAdvice:
    """Advice for ``manager_id`` at their next pick.

    Raises ``KeyError`` for a manager who is not in the draft and
    :class:`AdviceUnavailableError` for a draft with no pick order. An auction is
    advised on by :func:`~ontheclock.recommend.auction.advise_auction`, which prices
    the players by ``adp`` (the league format's ADP list, by player key) and uses no
    odds: the report is not used.
    """
    context = engine.context
    if context.settings.draft_type is DraftType.AUCTION:
        return _auction_advice(engine, manager_id, baselines, findings, combining, team, adp)
    if not engine.has_pick_order:
        raise AdviceUnavailableError("the draft order has not been set")
    snapshot = engine.snapshot()
    states = {state.manager_id: state for state in snapshot.teams}
    if manager_id not in states:
        raise KeyError(f"no manager {manager_id!r} in draft {context.draft_id}")
    if report is not None and (
        report.manager_id != manager_id or report.draft_id != context.draft_id
    ):
        raise ValueError("the availability report is for another team or draft")
    me = states[manager_id]
    my_picks = [pick.pick_no for pick in engine.remaining_picks() if pick.manager_id == manager_id]
    current = snapshot.on_the_clock
    on_the_clock = current is not None and current.manager_id == manager_id
    team = team or LIVE_TEAM
    settings = settings or LIVE_ADVICE

    everyone, stray = adjust(baselines, findings, combining)
    taken = engine.taken_player_keys()
    available = {key: one for key, one in everyone.items() if key not in taken}
    demand = Demand.from_open_slots((state.open_slots for state in snapshot.teams), context.roster)
    levels = replacement_levels(
        ((one.baseline.position, one.points) for one in available.values()),
        demand,
        bench_filled=max(
            0,
            len(snapshot.teams) * context.roster.slots.get(RosterSlot.BENCH, 0) - demand.bench,
        ),
    )
    model = TeamModel(context.roster, levels, team)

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
    room = _room(snapshot.teams, me, context.roster.position_limits, report)

    odds = {}
    if report is not None:
        # The odds name players by Sleeper id on every platform (the ADP tables are
        # Sleeper's), and so do the projections the candidates come from.
        players = report.players
        if settings.odds_lean is not None:
            players = _leaned(players, everyone, settings.odds_lean)
        odds = {f"{Platform.SLEEPER.value}:{one.player_id}": one for one in players}
    # Two picks back to back (either end of a snake draft's order) are one turn: nobody
    # can be lost between them, so what waiting costs is who is gone at the pick after
    # the pair. The first of the two is advised by that wait, as the second will be.
    paired = (
        report is not None
        and report.after_pick_no is not None
        and report.picks_before_following == report.picks_before_next
    )
    candidates: list[Candidate] = []
    for key, one in available.items():
        asset = _asset(key, one)
        chance = odds.get(key)
        over = asset.points - levels.of(asset.position)
        candidates.append(
            Candidate(
                asset=asset,
                p_here=1.0 if chance is None or on_the_clock else chance.p_next,
                p_later=None if chance is None else _later(chance, paired),
                p_after=None if chance is None else chance.p_after,
                # Over replacement, at this team's taste for risk and upside.
                value=over
                - team.risk_aversion * asset.spread
                + team.upside_appetite * asset.upside,
            )
        )
    advice = advise(
        model,
        mine,
        candidates,
        spots=len(mine) + len(my_picks),
        on_the_clock=on_the_clock,
        later_pick=len(my_picks) >= 2,
        room=room,
        settings=settings,
    )
    advice = advice.model_copy(
        update={
            "options": tuple(
                _explained(option, available.get(option.player_id)) for option in advice.options
            )
        }
    )
    return DraftAdvice(
        draft_id=context.draft_id,
        engine_version=engine.version,
        manager_id=manager_id,
        on_the_clock=on_the_clock,
        pick_no=my_picks[0] if my_picks else None,
        following_pick_no=my_picks[1] if len(my_picks) > 1 else None,
        odds_engine_version=None if report is None else report.engine_version,
        replacement=dict(levels.points),
        waiver=dict(levels.waiver),
        roster_without_projection=tuple(unknown),
        findings_without_a_player=stray,
        advice=advice,
    )
