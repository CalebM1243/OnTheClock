"""Is a researched board believable? The gate between the research cache and anything
that acts on it.

The findings a run stored are applied to the projections the run was planned from, the
players are ranked by the value that results, and the ranking is compared with where
those players are drafted (:mod:`ontheclock.valuation.checks`: rank agreement, how many
players moved far, whether each of those has a finding behind it, the position mix at
the top).

The same comparison is made **without the findings**, because projections ranked by
value over replacement do not match the market to begin with. (On Sleeper's 2026
payload as read in December 2026, with no findings at all, 11% to 26% of the top 150
sat more than two rounds from their draft position, depending on the format: the
design's 15% cap on such players was used up before any research. A payload read
before a season may agree better; none has been measured yet.) So the findings are
judged on what *they* change: how many players they move far on our own board, how
many they add to those far from the market, and whether they lower the agreement with
the market. A board that fails the market check on the projections alone is reported,
and not blamed on the research.

**Every limit is on a change, never on which side of a line the board ends up.** An
earlier rule failed findings when the board passed the market check without them and
failed it with them. On that 2026 payload the projections alone sat one player under
the 15% cap in PPR, so made-up findings that changed every player's points by about
one percent failed two times in three, while in standard scoring (already over the
cap) nothing was held against a whole position raised by a quarter.

Nothing here calls a model or the network. The league is a made-up standard one
(:func:`standard_lineup`), in the scoring the chosen draft positions are for: the
check is of the research, before any real league is known.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from statistics import median

from ontheclock.adapters.sleeper.projections import SleeperStatRow, season_baselines
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements, ScoringSettings
from ontheclock.research.plan import DEFAULT_CRITERIA, ResearchPlayer
from ontheclock.research.prompts import JUDGE_VERSION
from ontheclock.research.store import ResearchStore
from ontheclock.valuation.checks import CheckSettings, ConsensusCheck, consensus_check
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.replacement import Demand
from ontheclock.valuation.value import PlayerValue, value_board

MAX_TEAMS = 32
MAX_AGREEMENT_DROP = 0.05
"""The most the findings may lower the rank agreement with the market."""
MAX_NEWLY_FAR_SHARE = 0.10
"""The most players the findings may add to those far from the market, as a share of
the board (the count with the findings less the count without them)."""
MAX_POSITION_LEAN = 0.10
"""The most the findings may change the points of the typical (median) player of one
position. Research is about players: when half of a position or more is moved the same
way by more than this, the prompt leans, and nearly every rank within the position
stays where it was, so the other tests can miss it. Expected games are not counted: a
whole position can honestly be expected to miss a game or two."""
MIN_POSITION_PLAYERS = 5
"""Positions with fewer listed players than this have no typical player to speak of."""
MAX_EXTREME_SHARE = 0.10
"""The most players that may have a finding near the edge of what a finding may say."""
EXTREME: dict[str, float] = {
    "points_pct": 0.5,
    "spread_pct": 0.75,
    "upside_pct": 1.5,
    "games_expected": 4.0,
}
"""Where "near the edge" begins: a change to points of half or more either way, three
quarters of the points as extra spread, one and a half times the points as upside, or
four games or fewer. Single findings like these can be right. A pass full of them is a
prompt gone wrong, and it can leave the order of the board alone (every late pick given
the largest upside), which the other tests would not see."""
MAX_LISTED = 30
"""Lines of one list in the printed check; the JSON has them all."""


@dataclass(frozen=True)
class Format:
    """The league a list of draft positions is for."""

    label: str
    points_per_reception: float
    superflex: bool = False


FORMATS: dict[str, Format] = {
    "adp_ppr": Format("PPR", 1.0),
    "adp_half_ppr": Format("half PPR", 0.5),
    "adp_std": Format("standard", 0.0),
    # Sleeper's two-quarterback list. That it is PPR is an assumption.
    "adp_2qb": Format("PPR with a superflex", 1.0, superflex=True),
}


def standard_lineup(superflex: bool = False) -> RosterRequirements:
    """The usual lineup: QB, 2 RB, 2 WR, TE, a flex, K, DEF and six on the bench."""
    slots = {
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.WR: 2,
        RosterSlot.TE: 1,
        RosterSlot.FLEX: 1,
        RosterSlot.K: 1,
        RosterSlot.DEF: 1,
        RosterSlot.BENCH: 6,
    }
    if superflex:
        slots[RosterSlot.SUPER_FLEX] = 1
    return RosterRequirements(slots=slots)


@dataclass(frozen=True)
class Moved:
    """A player the findings moved far on our own board."""

    player_id: str
    name: str
    position: Position | None
    rank_before: int
    """Among the checked players, on the projections alone."""
    rank_after: int
    reasons: tuple[str, ...]
    """The summaries of the player's own findings. Empty when the player only moved
    because others were moved past him."""

    @property
    def spots(self) -> int:
        """Positive: the findings moved the player up."""
        return self.rank_before - self.rank_after


@dataclass(frozen=True)
class BoardCheck:
    """A researched board against the market, with and without its findings."""

    adp_key: str
    scoring: str
    teams: int
    players: int
    """The players checked: the top of the draft board, as a run would research it."""
    findings: int
    """Findings in the cache about those players."""
    players_with_findings: int
    findings_about_others: int
    """Findings in the cache about anyone else (they change nothing here)."""
    without_projection: tuple[str, ...]
    """Checked players the payload projects no points for (names). They cannot be
    ranked and are left out of both rankings."""
    researched: ConsensusCheck
    """The board with the findings applied, against the market."""
    projections_alone: ConsensusCheck
    """The same board with no findings, against the market."""
    moved: tuple[Moved, ...]
    """Players whose rank the findings changed by more than the mover distance,
    furthest first."""
    position_lean: dict[str, float]
    """The change the findings make to the points of the median player of each
    position, as a share (positions with enough listed players only)."""
    extreme: tuple[str, ...]
    """Players (names) with a finding near the edge of its range, best drafted first."""
    stale_left_out: int
    """Findings in the cache that were not checked because they are stale (judged from
    older notes or with an older prompt), as the caller counted them."""
    spots_before: dict[str, int]
    """How far each player now far from the market was from it before the findings, by
    player id (positive: we rated the player above the market already)."""
    failures: tuple[str, ...]
    """Why the findings are not to be used. Empty: they pass."""
    notes: tuple[str, ...]
    """Things to know that the findings did not cause."""

    @property
    def passed(self) -> bool:
        return not self.failures

    @property
    def moved_share(self) -> float:
        return len(self.moved) / self.researched.players if self.researched.players else 0.0


def _spots(board: Sequence[PlayerValue], consensus: Sequence[str]) -> dict[str, int]:
    """Market rank minus our rank, among the players on both lists."""
    ours = [player.player_id for player in board]
    valued = set(ours)
    market = {
        player_id: rank
        for rank, player_id in enumerate((p for p in consensus if p in valued), start=1)
    }
    return {player_id: market[player_id] - rank for rank, player_id in enumerate(ours, start=1)}


def _moved(
    before: Sequence[PlayerValue], after: Sequence[PlayerValue], spots: int
) -> tuple[Moved, ...]:
    was = {player.player_id: rank for rank, player in enumerate(before, start=1)}
    moved = [
        Moved(
            player_id=player.player_id,
            name=player.name,
            position=player.position,
            rank_before=was[player.player_id],
            rank_after=rank,
            reasons=tuple(reason.summary or reason.criterion for reason in player.reasons),
        )
        for rank, player in enumerate(after, start=1)
        if abs(was[player.player_id] - rank) > spots
    ]
    return tuple(sorted(moved, key=lambda one: (-abs(one.spots), one.rank_after)))


def check_board(
    rows: Sequence[SleeperStatRow],
    players: Sequence[ResearchPlayer],
    findings: Iterable[Finding],
    *,
    adp_key: str = "adp_ppr",
    teams: int = 12,
    settings: CheckSettings | None = None,
    max_agreement_drop: float = MAX_AGREEMENT_DROP,
    stale_left_out: int = 0,
) -> BoardCheck:
    """Check the board that ``findings`` make of the projections in ``rows``.

    ``players`` is the market's order (first drafted first): what
    :func:`~ontheclock.research.players.players_from_rows` returns for ``adp_key``.

    The findings fail when they move too many players far on our own board, when they
    lower the agreement with the market by more than ``max_agreement_drop``, when
    they add too many players to those far from the market
    (:data:`MAX_NEWLY_FAR_SHARE`), when they move the typical player of a position too
    much (:data:`MAX_POSITION_LEAN`), when too many players have a finding near the
    edge of its range (:data:`EXTREME`), or when there are findings and the board is
    too small to compare with the market at all. A board that fails the market check
    is noted, not failed: on the projections alone the findings did not do that, and
    with the findings the limits above have already judged what they changed.
    """
    if adp_key not in FORMATS:
        raise ValueError(f"adp_key must be one of {', '.join(FORMATS)}")
    if not 2 <= teams <= MAX_TEAMS:
        raise ValueError(f"teams must be between 2 and {MAX_TEAMS}")
    if not 0 <= max_agreement_drop <= 2:
        raise ValueError("max_agreement_drop must be between 0 and 2")
    settings = settings or CheckSettings()
    form = FORMATS[adp_key]
    consensus = [player.player_id for player in players]
    listed = set(consensus)
    if len(listed) != len(consensus):
        raise ValueError("the list of players names one twice")
    everything = list(findings)
    mine = [finding for finding in everything if finding.player_id in listed]
    scoring = ScoringSettings(points_per_reception=form.points_per_reception)
    baselines = season_baselines(rows, scoring).baselines
    demand = Demand.before_the_draft(standard_lineup(form.superflex), teams)
    # Replacement levels come from everyone the payload projects; the ranking that is
    # compared is of the listed players only.
    ours = [p for p in value_board(baselines, mine, demand).players if p.player_id in listed]
    plain = [p for p in value_board(baselines, (), demand).players if p.player_id in listed]
    valued = {player.player_id for player in ours}
    researched = consensus_check(ours, consensus, settings)
    alone = consensus_check(plain, consensus, settings)
    moved = _moved(plain, ours, settings.mover_spots)
    before = _spots(plain, consensus)

    failures: list[str] = []
    notes: list[str] = []
    share = len(moved) / len(ours) if ours else 0.0
    if share > settings.max_mover_share:
        failures.append(
            f"the findings moved {len(moved)} of {len(ours)} players ({share:.0%}) more than "
            f"{settings.mover_spots} spots on our board; at most "
            f"{settings.max_mover_share:.0%} may be"
        )
    if researched.correlation is not None and alone.correlation is not None:
        drop = alone.correlation - researched.correlation
        if drop > max_agreement_drop:
            failures.append(
                f"agreement with the market fell from {alone.correlation:.2f} to "
                f"{researched.correlation:.2f} with the findings; a fall of more than "
                f"{max_agreement_drop:.2f} is refused"
            )
    newly_far = len(researched.movers) - len(alone.movers)
    if newly_far > MAX_NEWLY_FAR_SHARE * len(ours):
        failures.append(
            f"the findings put {newly_far} more players more than {settings.mover_spots} "
            f"spots from the market ({len(alone.movers)} without them, "
            f"{len(researched.movers)} with them); at most {MAX_NEWLY_FAR_SHARE:.0%} of the "
            f"{len(ours)} players may be added"
        )
    lean = _position_lean(ours)
    for position, change in lean.items():
        if abs(change) > MAX_POSITION_LEAN:
            failures.append(
                f"the findings change the points of the typical {position} by {change:+.0%}; "
                f"a whole position moved by more than {MAX_POSITION_LEAN:.0%} is a prompt "
                "that leans, not research about players"
            )
    edge = {finding.player_id for finding in mine if _is_extreme(finding)}
    extreme = tuple(player.name for player in players if player.player_id in edge)
    if len(extreme) > MAX_EXTREME_SHARE * len(consensus):
        failures.append(
            f"{len(extreme)} of {len(consensus)} players "
            f"({len(extreme) / len(consensus):.0%}) have a finding near the edge of what a "
            f"finding may say; at most {MAX_EXTREME_SHARE:.0%} may"
        )
    if mine and researched.correlation is None:
        failures.append(
            "the findings cannot be checked against the market: " + "; ".join(researched.failures)
        )
    if not alone.passed:
        notes.append(
            "the projections alone do not pass the market check ("
            + "; ".join(alone.failures)
            + "). The findings did not cause that: look at the projections, the lineup "
            "assumed and the value settings."
        )
    elif not researched.passed:
        notes.append(
            "with the findings the board does not pass the market check ("
            + "; ".join(researched.failures)
            + "). The projections alone were close to that line already; what the "
            "findings changed is judged by the limits above."
        )
    return BoardCheck(
        adp_key=adp_key,
        scoring=form.label,
        teams=teams,
        players=len(consensus),
        findings=len(mine),
        players_with_findings=len({finding.player_id for finding in mine}),
        findings_about_others=len(everything) - len(mine),
        without_projection=tuple(
            player.name for player in players if player.player_id not in valued
        ),
        researched=researched,
        projections_alone=alone,
        moved=moved,
        position_lean=lean,
        extreme=extreme,
        stale_left_out=stale_left_out,
        spots_before={mover.player_id: before[mover.player_id] for mover in researched.movers},
        failures=tuple(failures),
        notes=tuple(notes),
    )


def current_findings(store: ResearchStore, season: str) -> tuple[list[Finding], int]:
    """The findings in ``store`` that today's prompts and notes stand behind, and how
    many stale ones were left out (see ``ResearchStore.current_findings``). What the
    check reads, and so what anything that uses the findings must read."""
    team = {spec.criterion for spec in DEFAULT_CRITERIA if spec.per_team}
    return store.current_findings(season, JUDGE_VERSION, team)


def _position_lean(ours: Sequence[PlayerValue]) -> dict[str, float]:
    """The findings' change to the points of each position's median player."""
    changes: dict[str, list[float]] = {}
    for player in ours:
        changes.setdefault(_place(player.position), []).append(player.points_change)
    return {
        position: float(median(of_position))
        for position, of_position in sorted(changes.items())
        if len(of_position) >= MIN_POSITION_PLAYERS
    }


def _is_extreme(finding: Finding) -> bool:
    points, games = finding.points_pct, finding.games_expected
    return (
        (points is not None and abs(points) >= EXTREME["points_pct"])
        or (finding.spread_pct or 0.0) >= EXTREME["spread_pct"]
        or (finding.upside_pct or 0.0) >= EXTREME["upside_pct"]
        or (games is not None and games <= EXTREME["games_expected"])
    )


def _place(position: Position | None) -> str:
    return position.value if position is not None else "?"


def _listed(lines: list[str], limit: int = MAX_LISTED) -> list[str]:
    more = len(lines) - limit
    return lines if more <= 0 else [*lines[:limit], f"  ... and {more} more (see --json)"]


def describe_check(check: BoardCheck, settings: CheckSettings | None = None) -> str:
    """The check, for a person."""
    settings = settings or CheckSettings()
    researched, alone = check.researched, check.projections_alone
    lines = [
        f"research check: the top {check.players} players by {check.adp_key}, in a "
        f"{check.teams}-team {check.scoring} league with the usual lineup",
    ]
    if check.findings:
        lines.append(
            f"findings in the cache: {check.findings} about {check.players_with_findings} "
            f"of these players ({check.players - check.players_with_findings} have none)"
        )
    else:
        lines.append(
            "there are no findings in the cache about these players: this checks the "
            "projections alone"
        )
    if check.findings_about_others:
        lines.append(f"  ({check.findings_about_others} more are about other players)")
    if check.stale_left_out:
        lines.append(
            f"  ({check.stale_left_out} stale findings were left out: judged from older "
            "notes or with an older prompt)"
        )
    if check.without_projection:
        lines.append(
            f"left out, no projected points: {len(check.without_projection)} ("
            + ", ".join(check.without_projection[:10])
            + (", ..." if len(check.without_projection) > 10 else "")
            + ")"
        )

    def agreement(one: ConsensusCheck) -> str:
        return "not measurable" if one.correlation is None else f"{one.correlation:.2f}"

    lines.append(
        f"rank agreement with the market: {agreement(researched)} "
        f"(projections alone: {agreement(alone)}; the floor is {settings.min_correlation:.2f})"
    )
    lines.append(
        f"moved more than {settings.mover_spots} spots by the findings: {len(check.moved)} of "
        f"{researched.players} ({check.moved_share:.0%}; at most "
        f"{settings.max_mover_share:.0%} may be)"
    )
    moved_lines: list[str] = []
    for one in check.moved:
        moved_lines.append(
            f"  {one.spots:+4d}  {_place(one.position):<3} {one.name or one.player_id}: "
            f"{one.rank_before} to {one.rank_after}"
        )
        moved_lines += [f"          {reason}" for reason in one.reasons[:6]]
        if not one.reasons:
            moved_lines.append("          no finding of his own: others were moved past him")
    lines += _listed(moved_lines)
    lines.append(
        f"more than {settings.mover_spots} spots from the market: {len(researched.movers)} of "
        f"{researched.players} ({researched.mover_share:.0%}; projections alone: "
        f"{len(alone.movers)})"
    )
    far = sorted(researched.movers, key=lambda one: (-abs(one.spots), one.our_rank))
    lines += _listed(
        [
            f"  {mover.spots:+4d}  {_place(mover.position):<3} {mover.name or mover.player_id}: "
            f"ours {mover.our_rank}, market {mover.consensus_rank} "
            f"({check.spots_before[mover.player_id]:+d} before the findings)"
            for mover in far
        ]
    )
    if check.findings and check.position_lean:
        lines.append(
            "change to the typical player's points, by position: "
            + ", ".join(
                f"{position} {change:+.0%}" for position, change in check.position_lean.items()
            )
            + f" (at most {MAX_POSITION_LEAN:.0%} either way)"
        )
    if check.extreme:
        lines.append(
            f"with a finding near the edge of its range: {len(check.extreme)} of "
            f"{check.players} players (at most {MAX_EXTREME_SHARE:.0%} may): "
            + ", ".join(check.extreme[:10])
            + (", ..." if len(check.extreme) > 10 else "")
        )
    for position, (ours, market) in researched.position_mix.items():
        lines.append(
            f"top {min(settings.top, researched.players)} by position, {position.value}: "
            f"ours {ours}, market {market}"
        )
    lines += [f"warning: {warning}" for warning in researched.warnings]
    lines += [f"note: {note}" for note in check.notes]
    if check.passed and check.findings:
        lines.append("PASSED: the findings may be used")
    elif check.passed:
        lines.append("PASSED: there is nothing here to refuse")
    else:
        lines += [f"FAILED: {failure}" for failure in check.failures]
        lines.append("  do not use these findings until the players above are understood")
    return "\n".join(lines)


__all__ = [
    "EXTREME",
    "FORMATS",
    "MAX_AGREEMENT_DROP",
    "MAX_EXTREME_SHARE",
    "MAX_NEWLY_FAR_SHARE",
    "MAX_POSITION_LEAN",
    "MAX_TEAMS",
    "BoardCheck",
    "Format",
    "Moved",
    "check_board",
    "current_findings",
    "describe_check",
    "standard_lineup",
]
