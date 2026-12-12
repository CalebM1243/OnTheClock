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
from statistics import fmean

from ontheclock.adapters.sleeper.projections import SleeperStatRow, season_baselines
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements, ScoringSettings
from ontheclock.research.plan import DEFAULT_CRITERIA, ResearchPlayer
from ontheclock.research.prompts import JUDGE_VERSION
from ontheclock.research.store import ResearchStore
from ontheclock.valuation.checks import CheckSettings, ConsensusCheck, consensus_check
from ontheclock.valuation.findings import SEASON_GAMES, Finding
from ontheclock.valuation.replacement import Demand
from ontheclock.valuation.value import PlayerValue, value_board

MAX_TEAMS = 32
MAX_AGREEMENT_DROP = 0.05
"""The most the findings may lower the rank agreement with the market."""
MAX_NEWLY_FAR_SHARE = 0.10
"""The most players the findings may add to those far from the market, as a share of
the board (the count with the findings less the count without them)."""
MAX_POSITION_LEAN = 0.10
"""The most the findings may change the points of a position's players on average
(the change to points itself; games are judged apart, below). Research is about
players. When much of a position is moved the same way the prompt leans, and since
nearly every rank within the position stays where it was, the other tests can miss
it."""
LEAN_MOVE = 0.10
MAX_ONE_WAY_SHARE = 1 / 3
"""The most players of one position whose points the findings may raise by more than
:data:`LEAN_MOVE`, and the most they may lower by more than that. The average alone
would let a prompt raise just under half of a position by a quarter."""
GAMES_ALLOWANCE = 2.0
"""The games a position's players may be expected to miss on average, and the most a
player may miss without counting towards :data:`MAX_ONE_WAY_SHARE` of the position
expected to miss more. A whole position can honestly be expected to miss a game or
two; expected to miss five, it has been marked down by a quarter by another name."""
MAX_TYPICAL_SPREAD = 0.35
MAX_TYPICAL_UPSIDE = 0.75
"""The most extra spread, and the most upside, the players of one position may be
given on average, as shares of their points: half of where a single finding counts as
near the edge (:data:`EXTREME`). A pass that gives everyone nearly the largest numbers
has no finding at the edge and says nothing about any one player."""
MIN_POSITION_PLAYERS = 5
"""Positions with fewer listed players than this are not judged as positions."""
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
four games or fewer. Points, upside and games are taken after the finding's
confidence, as they are when findings are combined (a finding nobody believes changes
nothing). Single findings like these can be right. A pass full of them is a prompt
gone wrong, and it can leave the order of the board alone (every late pick given the
largest upside), which the other tests would not see."""
MIN_JUDGED_PLAYERS = 30
"""Findings are not judged on a board shorter than this. Rank agreement among ten
players moves by 0.07 when one of them changes three places (the first paid pilot:
three researched players, one with a sprained ankle, failed the 0.05 limit on the top
10 and changed nothing measurable on the top 30 or the top 150). They are not passed
either: findings that cannot be judged are not findings that passed."""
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
class PositionChange:
    """What the findings do to the listed players of one position, taken together."""

    players: int
    points: float
    """The average change to points, as a share (games not counted)."""
    raised: float
    """The share of the players whose points go up by more than :data:`LEAN_MOVE`."""
    lowered: float
    games_missed: float
    """The average number of games the players are expected to miss."""
    short: float
    """The share expected to miss more than :data:`GAMES_ALLOWANCE` games."""
    spread: float
    """The average extra spread, as a share of the player's points."""
    upside: float

    def leans(self, position: str) -> list[str]:
        """Why this is a prompt that leans, not research about players (empty: it is
        not)."""
        found: list[str] = []
        share = f"{MAX_ONE_WAY_SHARE:.0%}"
        if abs(self.points) > MAX_POSITION_LEAN:
            found.append(
                f"the findings change the points of the average {position} by "
                f"{self.points:+.0%}; a whole position moved by more than "
                f"{MAX_POSITION_LEAN:.0%} is a prompt that leans, not research about players"
            )
        for moved, way in ((self.raised, "raise"), (self.lowered, "lower")):
            if moved > MAX_ONE_WAY_SHARE:
                found.append(
                    f"the findings {way} the points of {moved:.0%} of the {self.players} "
                    f"{position}s by more than {LEAN_MOVE:.0%}; at most {share} of a "
                    "position may be moved the same way"
                )
        if self.games_missed > GAMES_ALLOWANCE:
            found.append(
                f"the findings expect the average {position} to miss "
                f"{self.games_missed:.1f} games; more than {GAMES_ALLOWANCE:g} for a whole "
                "position is a prompt that leans"
            )
        if self.short > MAX_ONE_WAY_SHARE:
            found.append(
                f"the findings expect {self.short:.0%} of the {self.players} {position}s to "
                f"miss more than {GAMES_ALLOWANCE:g} games; at most {share} of a position may"
            )
        for amount, most, what in (
            (self.spread, MAX_TYPICAL_SPREAD, "extra spread"),
            (self.upside, MAX_TYPICAL_UPSIDE, "upside"),
        ):
            if amount > most:
                found.append(
                    f"the findings give the average {position} {amount:.0%} of his points "
                    f"as {what}; more than {most:.0%} for a whole position says nothing "
                    "about any one player"
                )
        return found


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
    positions: dict[str, PositionChange]
    """What the findings do to each position as a whole (positions with enough listed
    players only)."""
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
    disputed_left_out: int = 0
    """Current findings left out because a checker objected to them and no corrected
    finding replaced them, as the caller counted them."""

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
    disputed_left_out: int = 0,
) -> BoardCheck:
    """Check the board that ``findings`` make of the projections in ``rows``.

    ``players`` is the market's order (first drafted first): what
    :func:`~ontheclock.research.players.players_from_rows` returns for ``adp_key``.

    The findings fail when they move too many players far on our own board, when they
    lower the agreement with the market by more than ``max_agreement_drop``, when
    they add too many players to those far from the market
    (:data:`MAX_NEWLY_FAR_SHARE`), when they treat a position as a whole
    (:class:`PositionChange`: its average points, the share moved one way, the games
    missed, the spread and upside handed out), when too many players have a finding
    near the edge of its range (:data:`EXTREME`), or when there are findings and the
    board is too small to compare with the market at all. A board that fails the market check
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

    failures = _market_failures(ours, moved, researched, alone, settings, max_agreement_drop)
    positions = _positions(ours)
    for position, change in positions.items():
        failures += change.leans(position)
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
    elif mine and len(ours) < MIN_JUDGED_PLAYERS:
        # In place of the failures above: on a short list they measure the list.
        failures = [
            f"the board has {len(ours)} players, and findings are judged on "
            f"{MIN_JUDGED_PLAYERS} or more: on a short list one player changing places "
            "moves every measure. Check them on the board they will be used on"
        ]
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
        positions=positions,
        extreme=extreme,
        stale_left_out=stale_left_out,
        disputed_left_out=disputed_left_out,
        spots_before={mover.player_id: before[mover.player_id] for mover in researched.movers},
        failures=tuple(failures),
        notes=tuple(_notes(alone, researched)),
    )


def _market_failures(
    ours: Sequence[PlayerValue],
    moved: Sequence[Moved],
    researched: ConsensusCheck,
    alone: ConsensusCheck,
    settings: CheckSettings,
    max_agreement_drop: float,
) -> list[str]:
    """What the findings did to the board against the market, past its limits: too
    many players moved far on our board, agreement with the market fallen too far, too
    many players newly far from it."""
    failures: list[str] = []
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
    return failures


def _notes(alone: ConsensusCheck, researched: ConsensusCheck) -> list[str]:
    """Why a board that fails the market check is noted, not failed."""
    if not alone.passed:
        return [
            "the projections alone do not pass the market check ("
            + "; ".join(alone.failures)
            + "). The findings did not cause that: look at the projections, the lineup "
            "assumed and the value settings."
        ]
    if not researched.passed:
        return [
            "with the findings the board does not pass the market check ("
            + "; ".join(researched.failures)
            + "). The projections alone were close to that line already; what the "
            "findings changed is judged by the limits above."
        ]
    return []


def current_findings(store: ResearchStore, season: str) -> tuple[list[Finding], int, int]:
    """The findings in ``store`` that today's prompts and notes stand behind, how many
    stale ones were left out, and how many a checker objected to without a corrected
    finding taking their place (see ``ResearchStore.current_findings``). What the
    check reads, and so what anything that uses the findings must read."""
    team = {spec.criterion for spec in DEFAULT_CRITERIA if spec.per_team}
    return store.current_findings(season, JUDGE_VERSION, team)


def _positions(ours: Sequence[PlayerValue]) -> dict[str, PositionChange]:
    """What the findings do to each position's listed players, taken together."""
    by_position: dict[str, list[PlayerValue]] = {}
    for player in ours:
        by_position.setdefault(_place(player.position), []).append(player)

    def share(of_position: Sequence[PlayerValue], counted: Sequence[bool]) -> float:
        return sum(counted) / len(of_position)

    def of_points(player: PlayerValue, amount: float) -> float:
        return amount / abs(player.adjusted_points) if player.adjusted_points else 0.0

    return {
        position: PositionChange(
            players=len(players),
            points=fmean(player.points_change for player in players),
            raised=share(players, [player.points_change > LEAN_MOVE for player in players]),
            lowered=share(players, [player.points_change < -LEAN_MOVE for player in players]),
            games_missed=fmean(SEASON_GAMES - player.games for player in players),
            short=share(
                players, [SEASON_GAMES - player.games > GAMES_ALLOWANCE for player in players]
            ),
            spread=fmean(of_points(player, player.spread_points) for player in players),
            upside=fmean(of_points(player, player.upside_points) for player in players),
        )
        for position, players in sorted(by_position.items())
        if len(players) >= MIN_POSITION_PLAYERS
    }


def _is_extreme(finding: Finding) -> bool:
    """Near the edge of what a finding may say, after its confidence (as
    :func:`~ontheclock.valuation.combine.combine` applies it: spread is not shrunk)."""
    sure = finding.confidence
    missed = SEASON_GAMES - finding.games_expected if finding.games_expected is not None else 0.0
    return (
        sure * abs(finding.points_pct or 0.0) >= EXTREME["points_pct"]
        or (finding.spread_pct or 0.0) >= EXTREME["spread_pct"]
        or sure * (finding.upside_pct or 0.0) >= EXTREME["upside_pct"]
        or SEASON_GAMES - sure * missed <= EXTREME["games_expected"]
    )


def _place(position: Position | None) -> str:
    return position.value if position is not None else "?"


def _listed(lines: list[str], limit: int = MAX_LISTED) -> list[str]:
    more = len(lines) - limit
    return lines if more <= 0 else [*lines[:limit], f"  ... and {more} more (see --json)"]


def describe_check(check: BoardCheck, settings: CheckSettings | None = None) -> str:
    """The check, for a person."""
    settings = settings or CheckSettings()
    lines = [
        f"research check: the top {check.players} players by {check.adp_key}, in a "
        f"{check.teams}-team {check.scoring} league with the usual lineup",
        *_describe_findings(check),
        *_describe_market(check, settings),
        *_describe_positions(check),
    ]
    if check.extreme:
        lines.append(
            f"with a finding near the edge of its range: {len(check.extreme)} of "
            f"{check.players} players (at most {MAX_EXTREME_SHARE:.0%} may): "
            + ", ".join(check.extreme[:10])
            + (", ..." if len(check.extreme) > 10 else "")
        )
    researched = check.researched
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


def _describe_findings(check: BoardCheck) -> list[str]:
    """Which findings were read, and which were left out and why."""
    lines: list[str] = []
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
    if check.disputed_left_out:
        lines.append(
            f"  ({check.disputed_left_out} findings were left out: a checker objected to "
            "them and they were not given again; the next run checks them once more)"
        )
    if check.without_projection:
        lines.append(
            f"left out, no projected points: {len(check.without_projection)} ("
            + ", ".join(check.without_projection[:10])
            + (", ..." if len(check.without_projection) > 10 else "")
            + ")"
        )
    return lines


def _agreement(one: ConsensusCheck) -> str:
    return "not measurable" if one.correlation is None else f"{one.correlation:.2f}"


def _describe_market(check: BoardCheck, settings: CheckSettings) -> list[str]:
    """Agreement with the market, the players the findings moved on our board, and
    those far from the market."""
    researched, alone = check.researched, check.projections_alone
    lines = [
        f"rank agreement with the market: {_agreement(researched)} "
        f"(projections alone: {_agreement(alone)}; the floor is {settings.min_correlation:.2f})",
        f"moved more than {settings.mover_spots} spots by the findings: {len(check.moved)} of "
        f"{researched.players} ({check.moved_share:.0%}; at most "
        f"{settings.max_mover_share:.0%} may be)",
    ]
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
    return lines


def _describe_positions(check: BoardCheck) -> list[str]:
    """What the findings do to each position's players, taken together."""
    if not (check.findings and check.positions):
        return []
    return [
        "what the findings do to a position's players on average (points; games "
        "missed; extra spread; upside):",
        *(
            f"  {position:<3} {change.points:+.0%}; {change.games_missed:.1f}; "
            f"{change.spread:.0%}; {change.upside:.0%}   (points up by more than "
            f"{LEAN_MOVE:.0%}: {change.raised:.0%} of {change.players}, down: "
            f"{change.lowered:.0%}, missing more than {GAMES_ALLOWANCE:g} games: "
            f"{change.short:.0%})"
            for position, change in check.positions.items()
        ),
        f"  at most {MAX_POSITION_LEAN:.0%} either way; {GAMES_ALLOWANCE:g} games; "
        f"{MAX_TYPICAL_SPREAD:.0%}; {MAX_TYPICAL_UPSIDE:.0%}; and "
        f"{MAX_ONE_WAY_SHARE:.0%} of a position moved one way",
    ]


__all__ = [
    "EXTREME",
    "FORMATS",
    "GAMES_ALLOWANCE",
    "LEAN_MOVE",
    "MAX_AGREEMENT_DROP",
    "MAX_EXTREME_SHARE",
    "MAX_NEWLY_FAR_SHARE",
    "MAX_ONE_WAY_SHARE",
    "MAX_POSITION_LEAN",
    "MAX_TEAMS",
    "MAX_TYPICAL_SPREAD",
    "MAX_TYPICAL_UPSIDE",
    "MIN_JUDGED_PLAYERS",
    "BoardCheck",
    "Format",
    "Moved",
    "PositionChange",
    "check_board",
    "current_findings",
    "describe_check",
    "standard_lineup",
]
