"""The waiver helper on an ESPN league: from the snapshot the extension sends.

ESPN needs the person's own login for a private league, so the server never reads
ESPN itself here. The extension reads the league in the person's browser (settings,
every team's roster, this period's free agents, each with ESPN's projections in the
league's own scoring) and sends a trimmed snapshot (docs/WAIVERS.md); the same engine
as for Sleeper ranks the moves.

The snapshot carries no account ids and no manager or team names: teams are numbers,
players are ESPN's public player ids and names. Shapes were checked on two real
leagues (15 Dec 2026, /mnt/project-files/waivers/espn-league-shapes-1215.md).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Any

from pydantic import Field, model_validator

from ontheclock.adapters.espn.mapping import LINEUP_SLOTS, POSITIONS, defense_team, nfl_team
from ontheclock.domain.enums import Position
from ontheclock.domain.enums import RosterSlot as Slot
from ontheclock.domain.models import ExtensionModel
from ontheclock.waivers.addable import add_now_first, espn_addable
from ontheclock.waivers.last_week import with_last_week
from ontheclock.waivers.live import (
    HELPER,
    INACTIVES_OUT,
    MAX_SEATS,
    LiveAdvice,
    LivePlayer,
    advise,
    with_doubt,
)
from ontheclock.waivers.matchup import WeekLines, started_players
from ontheclock.waivers.season_end import (
    DEFAULT_PLAYOFF_TEAMS,
    DEFAULT_REGULAR_WEEKS,
    final_week,
    playoff_weeks,
)

MAX_TEAMS = 32
MAX_ROSTER = 60
MAX_PLAYERS = 2000
IR_SLOT = 21
MAX_PER_SLOT = 10
"""Most starters of one slot a lineup may have (real leagues have at most a few)."""
NFL_WEEKS = 18
"""Weeks in the NFL regular season, each team's bye included."""

INJURY: Mapping[str, str] = {
    "OUT": "Out",
    "DOUBTFUL": "Doubtful",
    "QUESTIONABLE": "Questionable",
    "INJURY_RESERVE": "IR",
    "SUSPENSION": "Sus",
}
"""ESPN's ``injuryStatus`` -> the status the live engine reads (``ACTIVE`` and
anything else: plays)."""


IR_ALLOWED = frozenset({"OUT", "INJURY_RESERVE"})
"""ESPN lets only Out and IR players sit in an IR slot (ESPN's help pages,
"Move a Player On or Off Injured Reserve")."""
NOT_IR_ALLOWED = frozenset({"ACTIVE", "NORMAL", "QUESTIONABLE", "DOUBTFUL", "SUSPENSION"})
"""Statuses that certainly may not. Any other (or none) is left alone."""


@dataclass(frozen=True)
class SleeperStatus:
    """What Sleeper says now about a player with news since the ESPN read."""

    injury: str | None
    projected: bool
    """Whether Sleeper projects him this week (not on a bye, say)."""
    newer: bool = True
    """``False``: no news since the ESPN read, so ESPN's status stays and only what
    is below is taken."""
    body_part: str | None = None
    """What a player on reserve hurt."""
    missed: int | None = None
    """Team games in a row a player on reserve had missed before this week."""
    word_at: datetime | None = None
    """Questionable players only: when Sleeper was read for ``number`` below (its
    answer on the doubt once the inactive list is out)."""
    number: bool = False
    """With ``word_at``: whether Sleeper has a number above 0 for him this week (it does
    not depend on the league's scoring). A row without one means he is not playing."""


AVERAGED = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})
"""Whose number this week is averaged with Sleeper's (not measured for kickers and
defenses)."""


Points = Annotated[float, Field(ge=-100, le=1000, allow_inf_nan=False)]


class EspnSnapshotTeam(ExtensionModel):
    id: Annotated[int, Field(ge=0, le=1000)]
    players: Annotated[list[int], Field(max_length=MAX_ROSTER)]
    reserve: Annotated[list[int], Field(default_factory=list, max_length=MAX_ROSTER)]
    """Players of ``players`` in an IR slot: still on the team (never free), but
    neither in the lineup nor offered as a drop."""
    name: Annotated[str, Field(max_length=60)] | None = None
    """The team's name as ESPN shows it (never a manager's name); ``None`` from older
    extensions."""
    wins: Annotated[int, Field(ge=0, le=30)] | None = None
    """The team's record so far (the trade analyzer's playoff odds); ``None`` when the
    extension didn't send it."""
    losses: Annotated[int, Field(ge=0, le=30)] | None = None
    ties: Annotated[int, Field(ge=0, le=30)] = 0
    starters: Annotated[list[int], Field(max_length=MAX_ROSTER)] | None = None
    """Players set in a starting slot; ``None`` from older extensions."""
    points_for: Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)] | None = None
    faab_spent: Annotated[int, Field(ge=-100_000, le=100_000)] | None = None
    """FAAB used, as ESPN counts it: budget traded between teams is netted in, so it
    can be below zero."""
    waiver_rank: Annotated[int, Field(ge=1, le=MAX_TEAMS)] | None = None
    """Place in the waiver order (1 = first)."""
    eliminated_in_week: Annotated[int, Field(ge=0, le=25)] | None = None
    """Knockout leagues: the week the team went out, 0 while still in; ``None`` when
    ESPN didn't say (or an older extension)."""


class EspnSnapshotSeat(ExtensionModel):
    """One of the person's own starters."""

    player_id: int
    slot_id: int
    locked: bool = False
    """ESPN's own ``lineupLocked``: he can't be moved."""


MAX_SCORING_ITEMS = 400
ScoringPoints = Annotated[float, Field(ge=-10_000, le=10_000, allow_inf_nan=False)]


class EspnSnapshotScoringItem(ExtensionModel):
    stat_id: Annotated[int, Field(ge=0, le=100_000)]
    points: ScoringPoints = 0.0
    points_overrides: Annotated[
        dict[Annotated[str, Field(pattern=r"^\d{1,3}$")], ScoringPoints], Field(max_length=40)
    ] = Field(default_factory=dict)
    """Points by lineup slot id where they differ."""


class EspnKeptRules(ExtensionModel):
    """A league's scoring rules and the season they are of, kept after the rest of a read
    has gone, so the pages that look back can still score it (issue #2496)."""

    season: Annotated[int, Field(ge=2000, le=2100)]
    scoring_items: Annotated[list[EspnSnapshotScoringItem], Field(max_length=MAX_SCORING_ITEMS)]


class EspnSnapshotPlayer(ExtensionModel):
    id: int
    full_name: Annotated[str, Field(max_length=80)]
    default_position_id: int
    pro_team_id: int | None = None
    injury_status: Annotated[str | None, Field(max_length=40)] = None
    projected: Points | None = None
    """ESPN's projection for this scoring period, in the league's scoring."""
    actual: Points | None = None
    """What he has scored this scoring period, in the league's scoring (the Lineup
    tab); ``None``: nothing yet."""
    season_projected: Annotated[float, Field(ge=-1000, le=10_000, allow_inf_nan=False)] | None = (
        None
    )
    """ESPN's season projection, in the league's scoring. During the season it covers
    only the games still to play."""
    season_per_game: Points | None = None
    """ESPN's own average per game for that projection (not for team defenses, see
    :func:`_per_game`); ``None`` from older extensions."""
    status: Annotated[str | None, Field(max_length=20)] = None
    """For a free player, ESPN's ``FREEAGENT`` or ``WAIVERS``; ``None`` for a rostered
    one, and from older extensions."""
    waiver_process_date: Annotated[int | None, Field(ge=0, le=4_102_444_800_000)] = None
    """When his waivers run (epoch ms)."""
    roster_locked: bool = False
    """ESPN's ``rosterLocked``, for the person's own players: his game has started, so he
    can't be dropped. ``False`` from older extensions, where the schedule says it."""


class EspnWaiverSnapshot(ExtensionModel):
    """What the extension sends: one ESPN league, read in the person's browser."""

    season: Annotated[int, Field(ge=2000, le=2100)]
    period: Annotated[int, Field(ge=1, le=25)]
    """ESPN's current scoring period (the NFL week the league is in)."""
    team_id: int
    """The person's own team (from the page's address or the one they picked)."""
    lineup_slot_counts: Annotated[
        dict[int, Annotated[int, Field(ge=0, le=20)]], Field(max_length=40)
    ]
    faab_budget: Annotated[int, Field(ge=0, le=100_000)] | None = None
    """The league's FAAB budget, ``None`` when it doesn't use one."""
    faab_spent: Annotated[int, Field(ge=-100_000, le=100_000)] = 0
    """The person's own team's FAAB counter (see ``EspnSnapshotTeam.faab_spent``)."""
    scoring_type: Annotated[str, Field(max_length=40)] | None = None
    """ESPN's ``scoringType``; ``None`` from older extensions."""
    scoring_items: (
        Annotated[list[EspnSnapshotScoringItem], Field(max_length=MAX_SCORING_ITEMS)] | None
    ) = None
    """The league's scoring rules, kept with the weekly copy of ESPN's numbers
    (:mod:`ontheclock.waivers.espn_numbers`); ``None`` from older extensions."""
    league_type: Annotated[int, Field(ge=0, le=100)] | None = None
    """ESPN's ``createdAsLeagueType`` (6: Knockout)."""
    drafted: bool | None = None
    """ESPN's ``draftDetail.drafted``; ``None`` from older extensions (kept as drafted:
    a week, not :data:`~ontheclock.keep_seconds.UNDRAFTED_SECONDS`)."""
    first_scoring_period: Annotated[int, Field(ge=1, le=25)] | None = None
    regular_weeks: Annotated[int, Field(ge=1, le=18)] | None = None
    """Matchup periods in the regular season (the trade analyzer's odds, the news
    alerts' weeks); ``None``: the common 14."""
    playoff_teams: Annotated[int, Field(ge=0, le=16)] | None = None
    opponent_team_id: int | None = None
    """The team the person's plays this matchup (the Lineup tab); ``None``: a bye, or
    the schedule couldn't be read."""
    matchup_weeks: Annotated[int, Field(ge=1, le=18)] | None = None
    """NFL weeks this matchup lasts (some playoffs take two)."""
    final_scoring_period: Annotated[int, Field(ge=1, le=25)] | None = None
    """The league's last scoring period, playoffs included (ESPN's
    ``status.finalScoringPeriod``); ``None`` from older extensions."""
    trade_deadline: Annotated[int, Field(ge=0, le=4_102_444_800_000)] | None = None
    """When the league's trades close, in epoch milliseconds; ``None``: no deadline, or
    an older extension."""
    actuals: bool = False
    """Whether the players' ``actual`` scores were read; ``False`` from older
    extensions."""
    lineup: Annotated[list[EspnSnapshotSeat], Field(max_length=MAX_ROSTER)] | None = None
    """The person's own starting lineup as ESPN has it; ``None`` from older
    extensions."""
    teams: Annotated[list[EspnSnapshotTeam], Field(min_length=1, max_length=MAX_TEAMS)]
    players: Annotated[list[EspnSnapshotPlayer], Field(max_length=MAX_PLAYERS)]
    """Every rostered player and this period's best free agents."""

    @model_validator(mode="after")
    def _own_team_listed(self) -> EspnWaiverSnapshot:
        if not any(t.id == self.team_id for t in self.teams):
            raise ValueError("the snapshot doesn't list the person's own team")
        starting = [n for k, n in self.lineup_slot_counts.items() if _starts(k)]
        if any(n > MAX_PER_SLOT for n in starting):
            raise ValueError(f"at most {MAX_PER_SLOT} starters of one lineup slot")
        if not 1 <= sum(starting) <= MAX_SEATS:
            # None at all is a league read before its settings loaded (or not ESPN's
            # lineup): the engine can't seat a team, so it's refused here, as a 422.
            raise ValueError(f"1 to {MAX_SEATS} starting seats")
        return self


def _starts(slot_id: int) -> bool:
    """Whether ESPN's lineup slot is a starting seat (not bench, IR or unknown)."""
    slot = LINEUP_SLOTS.get(slot_id)
    return slot is not None and slot is not Slot.BENCH


def season_shape(snapshot: EspnWaiverSnapshot) -> tuple[int, int, int]:
    """``(regular-season weeks, playoff teams, playoff weeks)``. The weeks run to ESPN's
    final scoring period when the extension sends it (two-week rounds counted), else
    one week a playoff round."""
    regular = snapshot.regular_weeks or DEFAULT_REGULAR_WEEKS
    teams = snapshot.playoff_teams or DEFAULT_PLAYOFF_TEAMS
    final = snapshot.final_scoring_period
    if final is not None and final >= regular:
        return regular, teams, final - regular
    return regular, teams, playoff_weeks(min(teams, len(snapshot.teams)) or 2)


def season_ended(snapshot: EspnWaiverSnapshot, week_now: int | None = None) -> bool:
    """Whether the league's last scoring period (``final_scoring_period``) is behind the
    read's period or behind the NFL week now (``week_now``; ``None``: not known). A
    league that doesn't say (an older extension) is never over."""
    final = snapshot.final_scoring_period
    if final is None:
        return False
    return snapshot.period > final or (week_now is not None and week_now > final)


def roster_positions(counts: Mapping[int, int]) -> list[str]:
    """ESPN's lineup slot counts as the engine's slot names (IR kept as ``IR``, slots
    we have no use for left out)."""
    names: list[str] = []
    for slot_id, count in sorted(counts.items()):
        if slot_id == IR_SLOT:
            names.extend(["IR"] * count)
            continue
        slot = LINEUP_SLOTS.get(slot_id)
        if slot is not None:
            names.extend([slot.value] * count)
    return names


def _per_game(player: EspnSnapshotPlayer, period: int, bye: int | None = None) -> float:
    """The larger of ESPN's average per game and the rest-of-season total over the weeks
    left. For a team defense ESPN's average stays the total over 17 games all season, so
    it falls far too low. The total over the weeks left counts missed games as zeros, and
    the bye too: a known ``bye`` still to come is left out of the divisor (its week is
    worth 0 on its own), an unknown one leaves this about one game too low. Without a
    usable average (an older extension) it is the value."""
    weeks = NFL_WEEKS + 1 - period - (bye is not None and bye >= period)
    doubt = (player.injury_status or "").upper() in ("QUESTIONABLE", "DOUBTFUL")
    if doubt and player.projected and player.season_projected:
        # ESPN's average divides such a player's total by a game too few (about 35% too
        # high in week 15). With no number this week the total already leaves it out.
        return player.season_projected / max(1, weeks)
    spread = (player.season_projected or 0.0) / max(1, weeks)
    average = player.season_per_game
    if average is not None and math.isfinite(average) and average > 0:
        return max(average, spread)
    return spread


def live_player(
    player: EspnSnapshotPlayer,
    period: int,
    news: SleeperStatus | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    read_at: datetime | None = None,
    sleeper: float | None = None,
) -> LivePlayer:
    """``period``: the snapshot's current scoring period. ``news``: a newer status.
    ``byes``: each team's bye week, and ``games`` this week's, when the schedule could
    be read; ``read_at``: when ESPN was read (for the inactive lists). ``sleeper``:
    Sleeper's projection this week in the league's scoring."""
    position = POSITIONS.get(player.default_position_id)
    team = defense_team(player.id) or nfl_team(player.pro_team_id)
    status = INJURY.get((player.injury_status or "").upper())
    bye = None if byes is None or team is None else byes.get(team)
    game = None if games is None or team is None else games.games.get(team)
    this_week = player.projected or 0.0
    # Only a number read before his game, with one from each source (docs/WAIVERS.md).
    averaged = bool(
        position in AVERAGED
        and this_week
        and sleeper
        and game is not None
        and read_at is not None
        and read_at < game.kickoff
    )
    if averaged and sleeper is not None:
        this_week = (this_week + sleeper) / 2
    read = LivePlayer(
        player_id=str(player.id),
        name=player.full_name or str(player.id),
        position=position,
        team=team,
        injury=status,
        this_week=this_week,
        averaged=averaged,
        per_game=_per_game(player, period, bye),
        bye_week=bye,
    )
    now = read
    if news is not None:
        if news.newer:
            now = _with_status(read, news)
        now = replace(now, body_part=news.body_part, missed=news.missed)
    kickoff = None if game is None else game.kickoff
    word_at = None if news is None else news.word_at
    # Sleeper read once the inactive list was out settles the doubt that an old ESPN visit
    # leaves (docs/WAIVERS.md, "Questionable players"), and so does a read since his game
    # started: the inactive list is long out and Sleeper keeps projecting a man who plays
    # (so a missing number then means he was scratched), so the number doesn't drop back
    # to ESPN's at kickoff (issue #893).
    if (
        now.status == "questionable"
        and kickoff is not None
        and word_at is not None
        and kickoff - INACTIVES_OUT <= word_at
    ):
        if news is not None and news.number:
            read_at = word_at if read_at is None else max(read_at, word_at)
            if not now.this_week and sleeper and sleeper > 0:
                # ESPN's 0 isn't a verdict on a man Sleeper still projects, and the
                # inactive list is out: 0 of a number or 1.0 of it is the same 0.
                now = replace(now, this_week=sleeper, averaged=False)
        else:
            now = _with_status(now, SleeperStatus("Out", projected=False))
    if now.status == "questionable" and not now.this_week and sleeper and sleeper > 0:
        # Before the inactives are out ESPN's 0 isn't a verdict on a man Sleeper projects
        # (issue #932): he counts at the Questionable share of Sleeper's number, as every
        # Questionable player does, instead of 0. ``sleeper_number`` keeps both numbers
        # in view (the Lineup tab says "ESPN projects 0, Sleeper 17.9").
        now = replace(now, this_week=sleeper, averaged=False, sleeper_number=sleeper)
        # The number is Sleeper's, so its doubt is judged by when Sleeper was read, not
        # ESPN (an older Sleeper number stays marked down, whenever ESPN was read).
        read_at = word_at
    return with_doubt(now, kickoff, read_at)


def _with_status(read: LivePlayer, news: SleeperStatus) -> LivePlayer:
    """``read`` with today's status. ESPN's projection stays, except that one ruled out
    since the read is 0, and one that was 0 because he couldn't play and is cleared is
    his per-game number."""
    now = replace(read, injury=news.injury)
    if now.status == read.status:
        return read
    points = read.this_week
    if now.chance == 0.0 and now.status != "doubtful":
        points = 0.0
    elif read.chance == 0.0 and not points and news.projected and now.chance == 1.0:
        # Only a clean bill brings a 0 back: "Questionable" keeps ESPN's 0.
        points = read.per_game
    return replace(now, this_week=points, status_changed=True)


def espn_players(
    snapshot: EspnWaiverSnapshot,
    news: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    read_at: datetime | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> dict[str, LivePlayer]:
    news = news or {}
    sleeper = sleeper or {}
    return {
        str(p.id): live_player(
            p, snapshot.period, news.get(p.id), byes, games, read_at, sleeper.get(p.id)
        )
        for p in snapshot.players
    }


def _ir_status(read: EspnSnapshotPlayer, player: LivePlayer) -> str:
    """ESPN's status code for the IR slot rules: the read's, unless newer news changed
    it (then the code ESPN would show; one it has none for is left alone)."""
    if not player.status_changed:
        return (read.injury_status or "").upper()
    if player.injury is None:
        return "ACTIVE"
    return next((code for code, ours in INJURY.items() if ours == player.injury), "")


def kickoffs(
    snapshot: EspnWaiverSnapshot, games: WeekLines | None, now: datetime
) -> tuple[frozenset[str], dict[str, Slot] | None]:
    """Who can score nothing more this week, and which of the person's starters are
    among them (by slot; ``None`` when the snapshot has no lineup, and then their own
    bench is left as it is)."""
    teams = {str(p.id): defense_team(p.id) or nfl_team(p.pro_team_id) for p in snapshot.players}
    started = started_players(games, teams, now)
    if not started:
        return started, None
    mine = next(t for t in snapshot.teams if t.id == snapshot.team_id)
    if snapshot.lineup is None:
        return started - {str(p) for p in mine.players}, None
    started |= {str(s.player_id) for s in snapshot.lineup if s.locked}
    locked: dict[str, Slot] = {
        str(s.player_id): slot
        for s in snapshot.lineup
        if str(s.player_id) in started
        and (slot := LINEUP_SLOTS.get(s.slot_id)) is not None
        and slot is not Slot.BENCH
    }
    return started, locked


KICKING = (Position.K, Position.DEF)
"""The positions an ESPN league takes the corrected estimate for."""


def _strict(
    players: Mapping[str, LivePlayer], mine: Iterable[str], corrected: Mapping[str, float]
) -> frozenset[str]:
    """Kickers and defenses a move for whom can't be held to the lower floor: he, or
    one of the team's own at his position, has no corrected value."""
    unsure = {p.position for pid in mine if (p := players.get(pid)) and pid not in corrected}
    return frozenset(
        pid
        for pid, p in players.items()
        if p.position in KICKING and (p.position in unsure or pid not in corrected)
    )


def locked_players(
    snapshot: EspnWaiverSnapshot, games: WeekLines | None, now: datetime
) -> frozenset[str]:
    """Who may not be dropped or moved now: ESPN locks a roster spot, bench included,
    once the player's game starts."""
    teams = {str(p.id): defense_team(p.id) or nfl_team(p.pro_team_id) for p in snapshot.players}
    locked = {str(p.id) for p in snapshot.players if p.roster_locked}
    return started_players(games, teams, now) | locked


def espn_advice(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    games: WeekLines | None = None,
    now: datetime | None = None,
    news: Mapping[int, SleeperStatus] | None = None,
    corrected: Mapping[str, float] | None = None,
    byes: Mapping[str, int] | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> LiveAdvice:
    """This period's lineup and moves for the person's team: :func:`espn_inputs`, advised."""
    inputs = espn_inputs(snapshot, read_at, games, now, news, corrected, byes, sleeper)
    advice = with_last_week(
        advise(**inputs), {"week": snapshot.period, "season_end": inputs["season_end"]}
    )
    mine = next(t for t in snapshot.teams if t.id == snapshot.team_id)
    return replace(advice, claim_place=None if snapshot.faab_budget else mine.waiver_rank)


def espn_inputs(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    games: WeekLines | None = None,
    now: datetime | None = None,
    news: Mapping[int, SleeperStatus] | None = None,
    corrected: Mapping[str, float] | None = None,
    byes: Mapping[str, int] | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> dict[str, Any]:
    """The arguments of :func:`~ontheclock.waivers.live.advise` for the person's team this
    period. ``read_at``: when the
    extension read ESPN (the age of everything shown). ``news``: statuses newer than
    that read, by ESPN id (:mod:`ontheclock.waivers.espn_news`). ``games``, ``byes``:
    from the schedule, when it could be read. ``corrected``: points per game in later
    weeks for kickers and defenses, by ESPN id (:mod:`ontheclock.waivers.espn_form`);
    with it the lower floor applies, without it (``None``) the answer is ESPN's numbers
    at the old floor. ``sleeper``: its numbers this week, by ESPN id."""
    players = espn_players(snapshot, news, byes, games, read_at, sleeper)
    mine = next(t for t in snapshot.teams if t.id == snapshot.team_id)
    rostered = frozenset(str(p) for t in snapshot.teams for p in t.players)
    budget = (
        None if snapshot.faab_budget is None else max(0, snapshot.faab_budget - snapshot.faab_spent)
    )
    status = {str(p.id): _ir_status(p, players[str(p.id)]) for p in snapshot.players}
    reserve = {str(p) for p in mine.reserve}
    active = [str(p) for p in mine.players if str(p) not in reserve]
    regular, _, playoffs = season_shape(snapshot)
    started, locked = kickoffs(snapshot, games, now or read_at)
    frozen = locked_players(snapshot, games, now or read_at)
    helper = None
    if corrected is not None:
        corrected = {
            pid: value
            for pid, value in corrected.items()
            # ESPN's 0 says he has no job left, which past games can't see.
            if (p := players.get(pid)) is not None and p.position in KICKING and p.per_game > 0
        }
        players = players | {
            pid: replace(players[pid], per_game=value) for pid, value in corrected.items()
        }
        helper = replace(HELPER, strict=_strict(players, [str(p) for p in mine.players], corrected))
    free = {
        str(p.id): (p.status, p.waiver_process_date, players[str(p.id)].team)
        for p in snapshot.players
        if str(p.id) not in rostered
    }
    set_lineup = (
        None
        if snapshot.lineup is None
        else frozenset(
            str(s.player_id)
            for s in snapshot.lineup
            if LINEUP_SLOTS.get(s.slot_id) not in (None, Slot.BENCH)
        )
    )
    return dict(
        set_lineup=set_lineup,
        addable=espn_addable(free, read_at, now or read_at, games),
        add_now_first=add_now_first(now or read_at, games),
        helper=helper,
        started=started,
        locked=locked,
        frozen=frozen,
        week=snapshot.period,
        roster_positions=roster_positions(snapshot.lineup_slot_counts),
        roster=active,
        returning=[p for p in sorted(reserve) if status.get(p) in NOT_IR_ALLOWED],
        stash=[p for p in active if status.get(p) in IR_ALLOWED],
        open_ir=max(0, snapshot.lineup_slot_counts.get(IR_SLOT, 0) - len(reserve)),
        rostered=rostered,
        players=players,
        budget_left=budget,
        budget_total=snapshot.faab_budget,
        projections_at=read_at,
        last_week=snapshot.regular_weeks,
        season=snapshot.season,
        season_end=final_week(regular, playoffs),
    )
