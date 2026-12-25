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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.adapters.sleeper.history import load_league_history
from ontheclock.adapters.sleeper.source import SleeperDraftSource
from ontheclock.domain.enums import DraftStatus, DraftType
from ontheclock.domain.models import DraftContext
from ontheclock.engine.state import DraftEngine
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
from ontheclock.sessions.history import HistorySettings
from ontheclock.sessions.predictions import RoomListSource

log = logging.getLogger(__name__)

EARLY_ROUNDS = 2
KEEP_SECONDS = 30 * 60
MAX_KEPT = 64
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
ESPN_EARLY = (
    "Predicted picks for ESPN leagues are shown in the draft room's panel, "
    "once the draft order is set."
)

Loaded = Callable[[], tuple[PickModel, AdpBook, int | None]]
PredictorFor = Callable[[DraftContext], LivePredictor]


@dataclass(frozen=True)
class Models:
    loaded: Loaded
    predictor_for: PredictorFor


def leaguemates(context: DraftContext, *, order_set: bool = True) -> list[Leaguemate]:
    """``order_set``: without it the seats a platform fills in are nobody's yet."""
    return [
        Leaguemate(m.platform_id, m.user_id, m.team_name, m.draft_slot if order_set else None)
        for m in context.managers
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
        self._making: dict[str, asyncio.Future[ScoutingReport]] = {}

    async def sleeper(self, league_id: str) -> ScoutingReport:
        """The report for a Sleeper league (raises the adapter's errors when the league
        or Sleeper can't be read)."""
        kept = self._kept.get(league_id)
        if kept is not None and self._clock() - kept[0] < self._keep:
            return kept[1]
        making = self._making.get(league_id)
        if making is not None:
            return await asyncio.shield(making)
        future: asyncio.Future[ScoutingReport] = asyncio.get_running_loop().create_future()
        self._making[league_id] = future
        try:
            report = await self._make(league_id)
        except BaseException as exc:
            future.set_exception(exc)
            future.exception()  # read here: nobody else may be waiting
            raise
        finally:
            self._making.pop(league_id, None)
        future.set_result(report)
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
        notes = [*notes, ESPN_EARLY]
        book = await self._book(notes)
        return await asyncio.to_thread(
            build_report, "espn", mates, drafts, book, excluded=excluded, notes=notes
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
