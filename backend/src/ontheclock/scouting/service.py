"""Makes scouting reports for Sleeper leagues, a few at a time, and keeps each a while.

A report reads the league's current draft, up to three earlier seasons of the league
(the patient Sleeper client: a dozen calls), and, when the coming draft's order is set
and the server has a pick model, simulates rounds 1-2 once. While the pick model's draft
positions are an earlier season's than the draft's, the draft room's current list brings
them up to date, as for a live draft. Reports are kept for :data:`KEEP_SECONDS` per league
(a page reload doesn't read Sleeper again), at most :data:`MAX_KEPT` of them, and one
league's report is made once however many ask at the same time.

The rules of the pick predictions' history apply (:mod:`ontheclock.sessions.history`):
without the list of people who asked not to be profiled, no past drafts are read.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.espn.schemas import EspnTeam
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.adapters.sleeper.history import load_league_history
from ontheclock.adapters.sleeper.schemas import SleeperRoster, SleeperUser
from ontheclock.adapters.sleeper.source import SleeperDraftSource
from ontheclock.domain.enums import DraftStatus, DraftType
from ontheclock.domain.models import DraftContext
from ontheclock.engine.state import DraftEngine
from ontheclock.practice.last_season import LastSeason, seat_key
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.live import (
    LivePredictor,
    PredictionUnavailableError,
    UpcomingPickOutlook,
)
from ontheclock.prediction.models import PickModel
from ontheclock.prediction.priors import PastDraft, starting_points
from ontheclock.privacy import ExclusionList
from ontheclock.scouting.report import Leaguemate, ScoutingReport, build_report
from ontheclock.scouting.styles import TeamStyles, model_mark, team_styles
from ontheclock.sessions.history import HistorySettings
from ontheclock.sessions.predictions import RoomListSource
from ontheclock.shared_read import SharedReads

log = logging.getLogger(__name__)

EARLY_ROUNDS = 2
KEEP_SECONDS = 30 * 60
MAX_KEPT = 64
MAX_OWN = 10
"""Reports kept for one person's own reader."""
EARLY_SECONDS = 30.0
"""Longest the round 1-2 simulation may take; past it the report goes out without."""
LIST_SECONDS = 10.0
"""Longest the report waits for the draft room's list; past it the simulation runs
without."""
OFF = "Past drafts are turned off on this server."
UNREADABLE = (
    "The report can't be shown right now: the list of people who asked not to be "
    "profiled can't be read."
)
ESPN_EARLY = "Open your league's page on ESPN with the extension on, and the likely picks appear."
ESPN_KEEPERS = (
    "ESPN doesn't say who is kept before the draft, so likely picks are left out of a keeper "
    "league."
)

YAHOO_NOTES = (
    "Predicted picks aren't made for Yahoo leagues yet.",
    "Yahoo doesn't say which players were kept: in a keeper league they count as picks.",
)

Loaded = Callable[[], tuple[PickModel, AdpBook, int | None]]
PredictorFor = Callable[[DraftContext], LivePredictor]


@dataclass(frozen=True)
class Models:
    loaded: Loaded
    predictor_for: PredictorFor


class LastRead(NamedTuple):
    report: ScoutingReport
    styles: TeamStyles | None


def leaguemates(context: DraftContext, *, order_set: bool = True) -> list[Leaguemate]:
    """``order_set``: without it the seats a platform fills in are nobody's yet."""
    return [
        Leaguemate(m.platform_id, m.user_id, m.team_name, m.draft_slot if order_set else None)
        for m in context.managers
    ]


def own_mates(
    rosters: Sequence[SleeperRoster], users: Sequence[SleeperUser], seats: Mapping[str, int]
) -> list[Leaguemate]:
    """A league's teams without a draft room to name them."""
    names = {u.user_id: u.metadata.team_name for u in users if u.metadata is not None}
    return [
        Leaguemate(
            str(r.roster_id),
            r.owner_id,
            names.get(r.owner_id or "") or f"Team {r.roster_id}",
            seats.get(r.owner_id or ""),
        )
        for r in rosters
    ]


def early_picks(
    models: Models,
    context: DraftContext,
    drafts: Sequence[CorpusDraft],
    excluded: frozenset[str],
    rounds: int = EARLY_ROUNDS,
    room_list: Mapping[str, float] | None = None,
) -> tuple[UpcomingPickOutlook, ...]:
    """Rounds 1-``rounds`` of the coming draft, each manager started from the league's
    past drafts (as the live predictions start them). ``room_list``: see
    :meth:`LivePredictor.early_picks`. Runs the simulation: call it off
    the event loop. Raises :class:`PredictionUnavailableError` (or ``ValueError``) when
    the draft can't be predicted."""
    model, book, max_rounds = models.loaded()
    predictor = models.predictor_for(context)
    priors, _ = starting_points(
        model,
        context,
        [PastDraft(d) for d in drafts],
        book,
        dataset=DatasetConfig(max_rounds=max_rounds),
        exclude=excluded,
    )
    return predictor.early_picks(DraftEngine(context), rounds, priors=priors, room_list=room_list)


def _early_note(context: DraftContext) -> str | None:
    """Why the coming draft's first rounds are not predicted, or ``None``."""
    if context.status is DraftStatus.COMPLETE:
        return "Next season's draft isn't set up yet: predicted picks appear once it is."
    if context.status is not DraftStatus.PRE_DRAFT:
        return "The draft has started: the draft panel has the live predictions."
    if context.settings.draft_type is DraftType.AUCTION:
        return "Auction drafts have no pick order to predict."
    if not context.slot_to_manager_id:
        return "Predicted picks appear once the league sets its draft order."
    return None


class ScoutingService:
    def __init__(
        self,
        client: SleeperClient,
        history: HistorySettings | None,
        models: Models | None,
        *,
        room_list: RoomListSource | None = None,
        keep_seconds: float = KEEP_SECONDS,
        max_kept: int = MAX_KEPT,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``client``: a patient Sleeper client (this is background reading).
        ``history``: ``None`` when past drafts are off on this server. ``models``:
        ``None`` without a pick model (no predicted picks). ``room_list``: the draft
        room's current list; ``None`` when it isn't read."""
        self._client = client
        self._history = history
        self._models = models
        self._room_list = room_list
        self._keep = keep_seconds
        self._max = max_kept
        self._clock = clock
        self._kept: OrderedDict[str, tuple[float, ScoutingReport]] = OrderedDict()
        self._making = SharedReads[ScoutingReport]()

    async def sleeper(self, league_id: str) -> ScoutingReport:
        """The report for a Sleeper league (raises the adapter's errors when the league
        or Sleeper can't be read)."""
        return await self._once(league_id, lambda: self._make(league_id))

    def for_client(self, client: SleeperClient) -> ScoutingService:
        """The same service on one person's own reader (Yahoo): what it keeps is theirs."""
        return ScoutingService(
            client, self._history, self._models, keep_seconds=self._keep, max_kept=MAX_OWN
        )

    async def _once(
        self, league_id: str, make: Callable[[], Awaitable[ScoutingReport]]
    ) -> ScoutingReport:
        """The kept report, else the one being made, else ``make``'s."""
        kept = self._kept.get(league_id)
        if kept is not None and self._clock() - kept[0] < self._keep:
            return kept[1]
        return await self._making.get(league_id, lambda: self._make_and_keep(league_id, make))

    async def _make_and_keep(
        self, league_id: str, make: Callable[[], Awaitable[ScoutingReport]]
    ) -> ScoutingReport:
        report = await make()
        self._kept[league_id] = (self._clock(), report)
        self._kept.move_to_end(league_id)
        while len(self._kept) > self._max:
            self._kept.popitem(last=False)
        return report

    async def _make(self, league_id: str) -> ScoutingReport:
        with redacting_logs():
            try:
                source = await SleeperDraftSource.for_league(self._client, league_id)
            except NotFoundError:
                # A league with no draft set up has nothing to read; one that isn't there
                # raises again here.
                await self._client.get_league(league_id)
                return build_report("sleeper", (), (), None)
            context = await source.load_context()
            order_set = source.order_set
            mates = leaguemates(context, order_set=order_set)
            if self._history is None:
                return build_report("sleeper", mates, (), None, notes=(OFF,))
            try:
                history = await load_league_history(
                    self._client,
                    league_id,
                    max_seasons=self._history.seasons,
                    include_own=context.status is DraftStatus.COMPLETE,
                )
                drafts, notes = list(history.drafts), list(history.notes)
            except AdapterError as exc:
                drafts, notes = [], [f"Past seasons could not be read ({type(exc).__name__})."]
        excluded = await self._excluded(self._history, mates, drafts)
        if excluded is None:
            # Nobody is shown: anyone could be on the list.
            return build_report("sleeper", (), (), None, notes=(UNREADABLE,))
        # Without an order no pick has a manager, so none of their habits may count in it.
        early, early_note = await (
            self._early(context, drafts, excluded, EARLY_ROUNDS)
            if order_set
            else self._early(context, (), excluded, 1)
        )
        if early_note:
            notes.append(early_note)
        book = await self._book(notes)
        return await asyncio.to_thread(
            build_report,
            "sleeper",
            mates,
            drafts,
            book,
            excluded=excluded,
            early=early if order_set else (),
            open_picks=() if order_set else early,
            early_rounds=EARLY_ROUNDS,
            notes=notes,
        )

    async def espn(
        self, mates: Sequence[Leaguemate], drafts: Sequence[CorpusDraft], notes: Sequence[str]
    ) -> ScoutingReport:
        """The report for an ESPN league from the past drafts the extension read with
        the person's login (``account`` = owner key). No predicted picks: the coming
        draft's order and settings are read only in the draft room."""
        if self._history is None:
            return build_report("espn", mates, (), None, notes=(OFF,))
        excluded = await self._excluded(self._history, mates, drafts)
        if excluded is None:
            return build_report("espn", (), (), None, notes=(UNREADABLE,))
        return await self._espn_report(mates, drafts, notes, excluded)

    async def _espn_report(
        self,
        mates: Sequence[Leaguemate],
        drafts: Sequence[CorpusDraft],
        notes: Sequence[str],
        excluded: frozenset[str],
    ) -> ScoutingReport:
        notes = [*notes, ESPN_EARLY]
        book = await self._book(notes)
        return await asyncio.to_thread(
            build_report, "espn", mates, drafts, book, excluded=excluded, notes=notes
        )

    async def espn_styles(
        self,
        mates: Sequence[Leaguemate],
        drafts: Sequence[CorpusDraft],
        season: str,
    ) -> TeamStyles | None:
        """Each ESPN team's starting style for a practice draft of ``season`` (``None``:
        no past drafts are used here, or they say nothing)."""
        if self._history is None or self._models is None:
            return None
        excluded = await self._excluded(self._history, mates, drafts)
        return None if excluded is None else await self._styles(mates, drafts, excluded, season)

    async def _styles(
        self,
        mates: Sequence[Leaguemate],
        drafts: Sequence[CorpusDraft],
        excluded: frozenset[str],
        season: str,
    ) -> TeamStyles | None:
        if self._models is None:
            return None
        models = self._models

        def work() -> TeamStyles | None:
            model, book, max_rounds = models.loaded()
            return team_styles(model, book, max_rounds, mates, drafts, excluded, season)

        try:
            return await asyncio.to_thread(work)
        except (PredictionUnavailableError, ValueError) as exc:
            log.warning("scouting: no starting styles (%s)", type(exc).__name__)
            return None

    async def last_season(
        self,
        last: LastSeason,
        teams: Sequence[EspnTeam],
        draft: CorpusDraft | None,
        notes: Sequence[str],
    ) -> LastRead:
        """The report and the starting styles from last season's draft alone, for ``teams``:
        the league's now, when a newer read has them, else last season's. A team counts as
        the same manager's, unless both seasons' owners are known and differ."""
        if self._history is None:
            return LastRead(build_report("espn", (), (), None, notes=(OFF,)), None)
        people = await asyncio.to_thread(self._people, self._history)
        if people is None:
            return LastRead(build_report("espn", (), (), None, notes=(UNREADABLE,)), None)
        old = {t.id for t in last.league.teams}
        mates, excluded = [], set[str]()
        for team in sorted(teams, key=lambda t: t.id):
            key: str | None = seat_key(team.id) if team.id in old else None
            was, now = last.owners.get(team.id), people.mark(team.owner_key)
            if was is not None and now is not None and was != now:
                key = None  # someone else has the team now
            if key and (people.excludes_mark(was) or people.excludes(team.owner_key)):
                excluded.add(key)
            mates.append(Leaguemate(str(team.id), key, team.display_name, None))
        drafts = () if draft is None else (draft,)
        gone = frozenset(excluded | {seat_key(i) for i in old - {t.id for t in teams}})
        report = await self._espn_report(mates, drafts, notes, gone)
        styles = await self._styles(mates, drafts, gone, str(last.season + 1))
        return LastRead(report, None if styles is None else replace(styles, last_year=True))

    @staticmethod
    def _people(settings: HistorySettings) -> ExclusionList | None:
        try:
            return ExclusionList.load(settings.exclusions_file, salt_file=settings.salt_file)
        except (OSError, ValueError) as exc:
            log.warning("scouting: exclusion list unreadable (%s)", type(exc).__name__)
            return None

    async def owner_mark(self) -> Callable[[str | None], str | None]:
        """What to keep of an owner in a last season's copy; nothing while past drafts are
        off or the list can't be read."""
        if self._history is None:
            return lambda _: None
        people = await asyncio.to_thread(self._people, self._history)
        return (lambda _: None) if people is None else people.mark

    async def model_mark(self) -> str | None:
        """The mark of the pick model in use; ``None`` without one."""
        if self._models is None:
            return None
        models = self._models
        try:
            return await asyncio.to_thread(lambda: model_mark(models.loaded()[0]))
        except (PredictionUnavailableError, ValueError):
            return None

    async def espn_early(
        self,
        context: DraftContext,
        styles: TeamStyles | None,
        order_set: bool,
    ) -> tuple[tuple[UpcomingPickOutlook, ...], str | None]:
        """An ESPN draft's first rounds as they'll likely go, or why not. Each team starts
        from ``styles``; without an order, round 1 is told by pick from nobody's habits."""
        if self._models is None:
            return (), "No pick model on this server: predicted picks are left out."
        note = _early_note(context)
        if note is not None:
            return (), note
        models = self._models
        rounds = EARLY_ROUNDS if order_set else 1

        def work(room_list: Mapping[str, float] | None) -> tuple[UpcomingPickOutlook, ...]:
            model, _, _ = models.loaded()
            priors = styles.starts(model) if styles is not None and order_set else None
            return models.predictor_for(context).early_picks(
                DraftEngine(context), rounds, priors=priors, room_list=room_list
            )

        listed = await self._listed(context)
        try:
            early = await asyncio.wait_for(asyncio.to_thread(work, listed), EARLY_SECONDS)
        except (PredictionUnavailableError, ValueError, KeyError) as exc:
            log.info("scouting: no predicted picks (%s)", type(exc).__name__)
            return (), "This draft can't be predicted (its settings are outside the model's)."
        except TimeoutError:
            return (), "Predicted picks took too long this time; reload in a minute."
        return early, None

    async def yahoo(
        self, league_id: str, left_out: Callable[[], Collection[str]]
    ) -> ScoutingReport:
        """The report for a Yahoo league, on the reader that shows it in Sleeper's shape
        (:meth:`for_client`). Its managers are marks with nothing of their account in them,
        so the reader says who asked not to be profiled (``left_out``, asked once the
        drafts are read). An error of the reader is raised, not noted: no half report is
        kept."""
        return await self._once(league_id, lambda: self._make_yahoo(league_id, left_out))

    async def _make_yahoo(
        self, league_id: str, left_out: Callable[[], Collection[str]]
    ) -> ScoutingReport:
        with redacting_logs():
            league = await self._client.get_league(league_id)
            users = await self._client.get_league_users(league_id)
            rosters = await self._client.get_league_rosters(league_id)
            if self._history is None:
                mates = own_mates(rosters, users, {})
                return build_report("yahoo", mates, (), None, notes=(OFF,))
            history = await load_league_history(
                self._client, league_id, max_seasons=self._history.seasons, include_own=True
            )
        drafts = history.drafts
        last = next((d for d in drafts if d.season == league.season), None)
        seats = {} if last is None else {a: s for s, a in last.team_managers.items() if a}
        mates = own_mates(rosters, users, seats)
        if await self._excluded(self._history, (), ()) is None:
            return build_report("yahoo", (), (), None, notes=(UNREADABLE,))
        notes = [*history.notes, *YAHOO_NOTES]
        book = await self._book(notes)
        return await asyncio.to_thread(
            build_report, "yahoo", mates, drafts, book, excluded=frozenset(left_out()), notes=notes
        )

    async def _book(self, notes: list[str]) -> AdpBook | None:
        book = None
        if self._models is not None:
            try:
                _, book, _ = await asyncio.to_thread(self._models.loaded)
            except PredictionUnavailableError:
                book = None
        if book is None:
            notes.append("No ADP tables on this server: the ADP habit is left out.")
        return book

    @staticmethod
    async def _excluded(
        settings: HistorySettings, mates: Sequence[Leaguemate], drafts: Sequence[CorpusDraft]
    ) -> frozenset[str] | None:
        """The accounts that asked not to be profiled; ``None`` when the list can't be
        read (then no past draft may be used)."""
        accounts = {m.account for m in mates if m.account}
        accounts |= {a for d in drafts for a in d.team_managers.values() if a}

        def load() -> frozenset[str]:
            exclusions = ExclusionList.load(settings.exclusions_file, salt_file=settings.salt_file)
            return exclusions.excluded(accounts)

        try:
            return await asyncio.to_thread(load)
        except (OSError, ValueError) as exc:
            log.warning("scouting: exclusion list unreadable (%s)", type(exc).__name__)
            return None

    async def _early(
        self,
        context: DraftContext,
        drafts: Sequence[CorpusDraft],
        excluded: frozenset[str],
        rounds: int,
    ) -> tuple[tuple[UpcomingPickOutlook, ...], str | None]:
        if self._models is None:
            return (), "No pick model on this server: predicted picks are left out."
        note = _early_note(context)
        if note is not None:
            return (), note
        listed = await self._listed(context)
        try:
            early = await asyncio.wait_for(
                asyncio.to_thread(
                    early_picks,
                    self._models,
                    context,
                    drafts,
                    excluded,
                    rounds,
                    room_list=listed,
                ),
                EARLY_SECONDS,
            )
        except (PredictionUnavailableError, ValueError, KeyError) as exc:
            log.info("scouting: no predicted picks (%s)", type(exc).__name__)
            return (), "This draft can't be predicted (its settings are outside the model's)."
        except TimeoutError:
            return (), "Predicted picks took too long this time; reload in a minute."
        return early, None

    async def _listed(self, context: DraftContext) -> Mapping[str, float] | None:
        """The draft room's current list; ``None`` when there is none to be had."""
        if self._room_list is None:
            return None
        try:
            return await asyncio.wait_for(self._room_list(context), LIST_SECONDS)
        except Exception as exc:  # the report must not fail for want of the list
            log.warning("scouting: the room's list could not be read (%s)", type(exc).__name__)
            return None
