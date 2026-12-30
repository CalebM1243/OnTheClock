"""Advice for one team in a draft the engine is following.

This is where the pieces meet: the engine says who is on which team and what is still
open, the baselines and findings say what the players are worth, and an availability
report (if the draft can be predicted) says who will last.

Nothing here fetches or stores anything. The caller brings the baselines (projected
season points per player, in this league's scoring, keyed by our player key such as
``sleeper:4046``) and the findings.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from urllib.parse import urlsplit

from pydantic import Field

from ontheclock.domain.enums import DraftType, Platform, Position, RosterSlot
from ontheclock.domain.models import DomainModel, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import TeamState
from ontheclock.prediction.live import AvailabilityReport, PlayerOdds
from ontheclock.recommend.auction import AuctionAdvice, AuctionUnavailableError, advise_auction
from ontheclock.recommend.limits import has_a_use, room_left
from ontheclock.recommend.picks import (
    LATER_WEIGHT,
    MAX_FINDING_LINKS,
    MAX_LINK_LENGTH,
    MAX_OPTION_FINDINGS,
    TOO_CLOSE,
    Advice,
    AdviceSettings,
    Candidate,
    Option,
    OptionFinding,
    advise,
    expected_best,
)
from ontheclock.recommend.taken import found_by_name, gone_keys
from ontheclock.recommend.team import Asset, TeamModel, TeamSettings
from ontheclock.recommend.waiting import LAST_PICKS, PositionWait, position_waits
from ontheclock.valuation.combine import CombineSettings, Effect
from ontheclock.valuation.findings import SEASON_GAMES, Finding
from ontheclock.valuation.replacement import Demand, ReplacementLevels, replacement_levels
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
    waiting_pick_no: int | None = None
    """The pick that the options' ``stays`` is about: ``following_pick_no``, except at the
    first of two back-to-back picks, where it is the pick after the pair. ``None``
    without odds."""
    odds_engine_version: int | None
    """The state of the draft the pick predictions were made for (``None``: none were
    given). When it is behind ``engine_version`` the chances are a pick or two old."""
    replacement: dict[Position, float]
    """Replacement-level points per position on the board as it stands; with pick
    predictions, never above what the position is expected to offer at the team's
    following pick."""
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
    waiting: tuple[PositionWait, ...] | None = None
    """What waiting costs at each position (see :mod:`.waiting`). ``None`` without
    pick predictions, in an auction and after the last turn. Shown only."""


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


def _later(chance: PlayerOdds, paired: bool) -> float | None:
    """The chance that counts as "still there at the following pick": at the first of
    two back-to-back picks, the chance for the pick after the pair."""
    return chance.p_after if paired else chance.p_following


def _waiting_costs(
    me: TeamState,
    roster: RosterRequirements,
    available: Mapping[str, Adjusted],
    odds: Mapping[str, PlayerOdds],
    paired: bool,
    on_the_clock: bool,
    picks_left: int,
) -> tuple[PositionWait, ...]:
    """The table of :mod:`.waiting` for this team. Kickers and defenses hardly move, so
    they have a row only in its last picks."""
    starts = {
        position
        for position in (
            Position.QB,
            Position.RB,
            Position.WR,
            Position.TE,
            Position.K,
            Position.DEF,
        )
        if any(
            slot.is_starter and count > 0 and position in slot.eligible
            for slot, count in roster.slots.items()
        )
    }
    if picks_left > LAST_PICKS:
        starts -= {Position.K, Position.DEF}

    def players() -> Iterable[tuple[Position | None, float, float, float]]:
        for key, one in available.items():
            chance = odds.get(key)
            # A player without odds is taken to be there, as everywhere else here.
            sooner = 1.0 if chance is None or on_the_clock else chance.p_next
            later = None if chance is None else _later(chance, paired)
            yield one.baseline.position, one.points, sooner, 1.0 if later is None else later

    return tuple(
        PositionWait(
            position=position,
            now=round(now, 1),
            later=round(later, 1),
            have=me.position_counts.get(position, 0),
            spots=roster.count(RosterSlot(position.value)),
            full=not any(
                count > 0 and slot.is_starter and position in slot.eligible
                for slot, count in me.open_slots.items()
            ),
        )
        for position, now, later in position_waits(players(), starts)
    )


def _within_reach(
    levels: ReplacementLevels,
    available: Iterable[Adjusted],
    odds: Mapping[str, PlayerOdds],
    paired: bool,
) -> ReplacementLevels:
    """``levels`` with no position above what it is expected to offer at the team's
    following pick.

    An open starting slot counts the replacement level: the player the team can expect
    to get for it later. When nobody in the league has the slot open, that level is the
    best player left, and the team would be credited with him before drafting him, so
    drafting him would add nothing. What the team can expect is the best of those
    still there at its following pick (a player without odds is taken to be there).
    """
    players: dict[Position | None, list[tuple[float, float]]] = {}
    for one in available:
        chance = odds.get(one.baseline.player_id)
        there = None if chance is None else _later(chance, paired)
        players.setdefault(one.baseline.position, []).append(
            (one.points, 1.0 if there is None else there)
        )
    points = {
        position: min(level, expected_best(players[position])[0])
        for position, level in levels.points.items()
    }
    waiver = {position: min(level, points[position]) for position, level in levels.waiver.items()}
    return replace(levels, points=points, waiver=waiver)


def open_levels(
    roster: RosterRequirements, teams: Sequence[TeamState], available: Iterable[Adjusted]
) -> ReplacementLevels:
    """The replacement and waiver levels of the board as it is: what the players still
    ``available`` leave once every team's open spots are filled, before anything about
    who will still be there later."""
    demand = Demand.from_open_slots((state.open_slots for state in teams), roster)
    return replacement_levels(
        ((one.baseline.position, one.points) for one in available),
        demand,
        bench_filled=max(0, len(teams) * roster.slots.get(RosterSlot.BENCH, 0) - demand.bench),
    )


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


def _my_players(
    me: TeamState,
    everyone: Mapping[str, Adjusted],
    by_name: Mapping[str, Adjusted],
    levels: ReplacementLevels,
) -> tuple[list[Asset], list[str]]:
    """The advised team's players as the model counts them, and the names of those with
    no projection (counted at replacement level). ``by_name``: the projections of the
    ones drafted under another key (:func:`found_by_name`)."""
    mine: list[Asset] = []
    unknown: list[str] = []
    held: set[str] = set()
    for entry in me.entries:
        player = entry.player
        if player.player_key in held:
            # The source listed one player twice for this team (the engine notes it as
            # an anomaly). He is one player on the roster: count him once.
            continue
        held.add(player.player_key)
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
    return mine, unknown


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
    also: Collection[str] = (),
) -> DraftAdvice:
    """Advice for ``manager_id`` at their next pick.

    ``also``: players to list even if they are too far down to be shown (the
    whole-draft planner's options); they come after the others.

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
    taken = gone_keys(engine, everyone)
    available = {key: one for key, one in everyone.items() if key not in taken}
    levels = open_levels(context.roster, snapshot.teams, available.values())
    odds = {}
    if report is not None:
        # The odds name players by Sleeper id on every platform (the ADP tables are
        # Sleeper's), and so do the projections the candidates come from.
        odds = {f"{Platform.SLEEPER.value}:{one.player_id}": one for one in report.players}
    # Two picks back to back (either end of a snake draft's order) are one turn: nobody
    # can be lost between them, so what waiting costs is who is gone at the pick after
    # the pair. The first of the two is advised by that wait, as the second will be.
    paired = (
        report is not None
        and report.after_pick_no is not None
        and report.picks_before_following == report.picks_before_next
    )
    following = my_picks[1] if len(my_picks) > 1 else None
    waiting = None if report is None else report.after_pick_no if paired else following
    if report is not None and len(my_picks) > 1:
        levels = _within_reach(levels, available.values(), odds, paired)
    model = TeamModel(context.roster, levels, team)

    by_name = found_by_name(engine, snapshot.teams, everyone)
    mine, unknown = _my_players(me, everyone, by_name, levels)
    room = room_left(snapshot.teams, me, context.roster.position_limits, report)

    candidates: list[Candidate] = []
    for key, one in available.items():
        asset = _asset(key, one)
        if not has_a_use(asset.position, context.roster.slots):
            continue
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
        also=also,
    )
    advice = advice.model_copy(
        update={
            "options": tuple(
                _explained(option, available.get(option.player_id)) for option in advice.options
            )
        }
    )
    waits = None
    if report is not None and len(my_picks) > 1:
        waits = _waiting_costs(
            me, context.roster, available, odds, paired, on_the_clock, len(my_picks)
        )
    return DraftAdvice(
        draft_id=context.draft_id,
        engine_version=engine.version,
        manager_id=manager_id,
        on_the_clock=on_the_clock,
        pick_no=my_picks[0] if my_picks else None,
        following_pick_no=following,
        waiting_pick_no=waiting,
        odds_engine_version=None if report is None else report.engine_version,
        replacement=dict(levels.points),
        waiver=dict(levels.waiver),
        roster_without_projection=tuple(unknown),
        findings_without_a_player=stray,
        advice=advice,
        waiting=waits,
    )
