"""An ESPN league as its season ended, kept until the August draft (issue #3044).

Only its member's browser can read an ESPN league, and nobody opens a finished one. So the
server makes one small copy from the reads it already has: the season's history
(``HISTORY_OVER``), the practice read (settings and teams) and the scoring rules. It holds
the teams and the person's own, the settings a practice draft uses, the draft, how the teams
finished and their last rosters. It holds no weekly scores and no owner keys; a keyed hash of
each owner is kept only so that a person who asks not to be profiled is still left out
(:meth:`ontheclock.privacy.ExclusionList.mark`).

It feeds practice drafts, "Your first rounds" and Scouting, and only when the newer reads
have run out; and "This week in your league" (#3046), which is about last season's teams.
No page about the season being played may read it: it is last season's.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import ValidationError

from ontheclock.adapters.espn.history import EspnPastSeason
from ontheclock.adapters.espn.schemas import (
    EspnDraftDetail,
    EspnDraftPick,
    EspnDraftSettings,
    EspnLeague,
    EspnPlayer,
    EspnRosterSettings,
    EspnSettings,
    EspnTeam,
)
from ontheclock.domain.models import ExtensionModel
from ontheclock.practice.espn import EspnPracticeSnapshot
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    league_name,
    regular_last_week,
    sent_team,
    without_later_weeks,
)
from ontheclock.waivers.espn import EspnKeptRules

Mark = Callable[[str | None], str | None]


SEASONS = range(2000, 2101)


class LastSeason(ExtensionModel):
    """The copy as it is saved."""

    season: int
    team_id: int
    """The person's own team."""
    read_at: datetime
    """The newest ESPN read it was made from."""
    league: EspnLeague
    """Settings, teams (number and name) and the draft, nothing else."""
    players: list[EspnPlayer]
    """Who was drafted: number, name, position."""
    owners: dict[int, str]
    """Team -> its owner's mark for the list of people who asked not to be profiled."""
    places: list[int]
    """Teams as they finished, first to last (empty: not known)."""
    rosters: dict[int, list[int]]
    """Team -> ESPN player numbers of the last week."""

    def saved(self) -> bytes:
        return self.model_dump_json(by_alias=True, exclude_defaults=True).encode()

    @property
    def past(self) -> EspnPastSeason:
        """The season as one of the league's past drafts. A team's number stands for its
        owner."""
        teams = [t.model_copy(update={"owner_key": seat_key(t.id)}) for t in self.league.teams]
        return EspnPastSeason(
            season=str(self.season),
            league=self.league.model_copy(update={"teams": teams}),
            players=self.players,
        )

    def for_practice(self) -> EspnPracticeSnapshot:
        """The league to practice in: its draft order was for the draft that was held."""
        settings = self.league.settings
        draft = settings.draft_settings.model_copy(update={"pick_order": []})
        league = self.league.model_copy(
            update={"settings": settings.model_copy(update={"draft_settings": draft})}
        )
        return EspnPracticeSnapshot(season=self.season, team_id=self.team_id, league=league)


def seat_key(team: int) -> str:
    """A stand-in owner key: the same person in the same team."""
    return f"{team:032x}"


@dataclass(frozen=True)
class Reads:
    """What the server holds of one league now, with when each was read."""

    history: tuple[EspnHistorySnapshot, datetime] | None = None
    """Of a finished season only."""
    practice: tuple[EspnPracticeSnapshot, datetime] | None = None
    rules: EspnKeptRules | None = None
    before: LastSeason | None = None


def last_season(reads: Reads, mark: Mark) -> LastSeason | None:
    """The copy these reads make, each part from the newest read that has it. ``None``: no
    finished season in them, or too little of it to draft with."""
    season = _finished(reads)
    if season is None:
        return None
    before = reads.before if reads.before and reads.before.season == season else None
    history = reads.history if reads.history and reads.history[0].season == season else None
    practice = reads.practice if reads.practice and reads.practice[0].season == season else None
    rules = reads.rules if reads.rules and reads.rules.season == season else None
    told = None if history is None else without_later_weeks(history[0])
    if practice is not None:
        league, team = practice[0].league, practice[0].team_id
    elif before is not None:
        league, team = before.league, before.team_id
    else:
        found = None if told is None or rules is None else _from_history(told, rules)
        mine = None if told is None else sent_team(told)
        if found is None or mine is None:
            return None
        league, team = found, mine
    league = _only_needed(league, None if told is None else _picks(told))
    if not any(t.id == team for t in league.teams):
        return None
    owners = {} if before is None else dict(before.owners)
    if practice is not None:
        marks = {t.id: mark(t.owner_key) for t in practice[0].league.teams}
        owners |= {t: m for t, m in marks.items() if m is not None}
    drafted = {p.player_id for p in league.draft_detail.picks}
    ats = [r[1] for r in (history, practice) if r is not None]
    return LastSeason(
        season=season,
        team_id=team,
        read_at=max([*ats, *([before.read_at] if before else [])]),
        league=league,
        players=[
            EspnPlayer.model_validate(
                {"id": p.id, "fullName": p.full_name, "defaultPositionId": p.default_position_id}
            )
            for p in told.players
            if p.id in drafted
        ]
        if told is not None
        else (before.players if before else []),
        owners=owners,
        places=final_places(told) if told is not None else (before.places if before else []),
        rosters=_rosters(told) if told is not None else (before.rosters if before else {}),
    )


def _finished(reads: Reads) -> int | None:
    """The newest season these reads show as finished. A saved read may hold any number, so
    only :data:`SEASONS` count."""
    seasons = []
    if reads.history is not None:
        seasons.append(reads.history[0].season)
    if reads.before is not None:
        seasons.append(reads.before.season)
    if reads.practice is not None:
        snapshot, at = reads.practice
        # A league page read in the new year, of a league that drafted: that season is over
        # or in its last game, even if no history of it was sent.
        new_year = snapshot.season in SEASONS and at.astimezone(UTC).year > snapshot.season
        if snapshot.league.draft_detail.drafted and new_year:
            seasons.append(snapshot.season)
    return max((season for season in seasons if season in SEASONS), default=None)


def _only_needed(league: EspnLeague, picks: Sequence[EspnDraftPick] | None) -> EspnLeague:
    """The league without what nobody needs in August (owner keys above all). ``picks``:
    the history's, which win over the league page's."""
    draft = league.settings.draft_settings
    if not picks:
        picks = [
            EspnDraftPick.model_validate(
                p.model_dump(by_alias=True, exclude={"auto_draft_type_id"})
            )
            for p in league.draft_detail.picks
            if p.player_id not in (None, 0, -1)
        ]
    return EspnLeague(
        settings=EspnSettings(
            name=league.settings.name,
            size=league.settings.size,
            draftSettings=EspnDraftSettings(
                type=draft.type,
                pickOrder=draft.pick_order,
                timePerSelection=draft.time_per_selection,
                auctionBudget=draft.auction_budget,
                keeperCount=draft.keeper_count,
            ),
            rosterSettings=league.settings.roster_settings,
            scoringSettings=league.settings.scoring_settings,
        ),
        teams=[EspnTeam(id=t.id, name=t.display_name) for t in league.teams],
        draftDetail=EspnDraftDetail(drafted=True, picks=list(picks)),
    )


def _picks(history: EspnHistorySnapshot) -> list[EspnDraftPick]:
    teams = len(history.teams)
    return [
        EspnDraftPick(
            overallPickNumber=p.pick,
            roundId=p.round,
            roundPickNumber=None if teams == 0 else (p.pick - 1) % teams + 1,
            teamId=p.team,
            playerId=p.player,
            keeper=p.keeper,
            bidAmount=p.amount,
        )
        for p in history.draft
    ]


def _from_history(history: EspnHistorySnapshot, rules: EspnKeptRules) -> EspnLeague | None:
    """The league from its season's history alone (its practice read has run out). Not in
    it: the auction's budget (ESPN's usual 200 stands in), the limits per position, the time
    a pick may take and whether an undrafted order was set."""
    teams = [EspnTeam(id=t.id, name=t.name) for t in history.teams if 1 <= t.id <= 64]
    if not teams or not history.draft:
        return None
    first = sorted((p.pick, p.team) for p in history.draft if p.round == 1)
    try:
        return EspnLeague.model_validate(
            {
                "settings": {
                    "name": league_name(history),
                    "size": len(teams),
                    "draftSettings": {
                        "type": "AUCTION" if history.draft_auction else "SNAKE",
                        "pickOrder": [] if history.draft_auction else [team for _, team in first],
                        "keeperCount": history.keeper_count,
                    },
                    "rosterSettings": EspnRosterSettings(
                        lineupSlotCounts=history.lineup_slot_counts
                    ),
                    "scoringSettings": {
                        "scoringItems": [
                            item.model_dump(mode="json", by_alias=True)
                            for item in rules.scoring_items
                        ]
                    },
                },
                "teams": teams,
            }
        )
    except ValidationError:
        return None


def _rosters(history: EspnHistorySnapshot) -> dict[int, list[int]]:
    if not history.weeks:
        return {}
    last = max(history.weeks, key=lambda w: w.week)
    return {team.id: list(team.players) for team in last.teams}


def final_places(history: EspnHistorySnapshot) -> list[int]:
    """The teams as they finished: those of the winners bracket by how far they came, the
    rest behind them, each group by the regular season (wins, then points). Empty without
    the games."""
    regular = regular_last_week(history)
    wins: dict[int, float] = {}
    points: dict[int, float] = {}
    for game in history.games:
        if regular is not None and game.week > regular:
            continue
        home, away = game.home_score, game.away_score
        for team, mine, theirs in ((game.home, home, away), (game.away, away, home)):
            points[team] = points.get(team, 0.0) + mine
            wins[team] = wins.get(team, 0.0) + (1.0 if mine > theirs else 0.5 * (mine == theirs))
    reached = _reached(history)
    return sorted(
        points,
        key=lambda t: (reached.get(t, (0, False)), wins[t], points[t]),
        reverse=True,
    )


def _reached(history: EspnHistorySnapshot) -> Mapping[int, tuple[int, bool]]:
    """Team -> the last round of the bracket it was in, and whether it won there."""
    reached: dict[int, tuple[int, bool]] = {}
    for game in history.bracket:
        for team, side in ((game.home, "HOME"), (game.away, "AWAY")):
            if team is not None:
                won = game.winner == side or game.away is None
                reached[team] = max(reached.get(team, (0, False)), (game.week, won))
    return reached
