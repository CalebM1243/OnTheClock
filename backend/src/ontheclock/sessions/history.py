"""Starting styles for a followed draft, from its managers' past drafts.

On the command line every ``sleeper predict`` reads the league's earlier drafts and the
managers' drafts in their other leagues again. A server that did that per request would
spend the Sleeper budget many times over, so here it happens **once per followed
draft**, in the background, and every report for that draft uses the result.

The rules are the command line's (:mod:`ontheclock.prediction.priors`,
:mod:`ontheclock.adapters.sleeper.profiles`): only finished drafts of kinds the models
were fitted on, capped weights, nothing written anywhere. Two things differ:

* **The exclusion list is required.** People can ask not to be profiled, and the list of
  who did is a file. A server with no such file configured can't know who asked, so it
  uses no past drafts at all; so does one whose list can't be read.
* **ESPN leagues** (:class:`EspnHistory`) use the earlier seasons the extension read
  with the person's own ESPN login and sent with the feed; the server reads nothing
  from ESPN. Same exclusion list, same weights, no cross-league profiles.
* **Every manager of the draft is looked up**, the team a report is for included. The
  server does not know which teams are its users' until there are accounts; a draft it
  is asked about is one of our users' drafts, and every other team in it is their
  opponent. (A report never uses the style of the team it is for.)

Nothing here can fail a prediction: whatever can't be read is left out and noted.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.adapters.sleeper.history import MAX_SEASONS, LeagueHistory, load_league_history
from ontheclock.adapters.sleeper.profiles import ProfileLimits, load_other_drafts
from ontheclock.domain.enums import Platform
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.models import PickModel
from ontheclock.prediction.priors import HistoryReport, PastDraft, starting_points
from ontheclock.privacy import ExclusionList
from ontheclock.sessions.habits import with_habits

log = logging.getLogger(__name__)

Array = NDArray[np.float64]
Starts = tuple[Mapping[str, Array], HistoryReport]
"""Starting log-probabilities per manager id, and the report of what they came from."""

HistorySource = Callable[[DraftContext], Awaitable[Starts]]
"""Reads a draft's past drafts and turns them into starting styles. May raise; the
prediction service turns any failure into a note."""

Loaded = Callable[[], tuple[PickModel, AdpBook, int | None]]
"""The fitted model, its ADP tables and the deepest board it was fitted on."""


def no_history(context: DraftContext, note: str) -> HistoryReport:
    """A report that says why no past drafts are in use."""
    return HistoryReport(
        managers_total=len(context.managers), managers_matched=0, drafts_used=0, notes=(note,)
    )


SERVER_PROFILE_LIMITS = ProfileLimits(
    drafts_per_manager=2, tries_per_manager=4, max_calls=120, max_seconds=100.0
)
"""The command line reads other leagues at Sleeper's full pace; the server reads them
at a small share of its budget (the rest follows live drafts), so it asks for less: two
usable drafts per manager, and at most 120 calls in 100 seconds per followed draft."""


@dataclass(frozen=True)
class HistorySettings:
    exclusions_file: Path
    """The list of accounts that asked not to be profiled (it may not exist yet: that
    is an empty list)."""
    salt_file: Path | None = None
    seasons: int = 3
    """Earlier seasons of the league to read."""
    profiles: ProfileLimits = SERVER_PROFILE_LIMITS

    def __post_init__(self) -> None:
        if not 1 <= self.seasons <= MAX_SEASONS:
            raise ValueError(f"seasons must be in 1..{MAX_SEASONS}")


def _load_exclusions(settings: HistorySettings, context: DraftContext) -> frozenset[str]:
    exclusions = ExclusionList.load(settings.exclusions_file, salt_file=settings.salt_file)
    return exclusions.excluded(manager.user_id for manager in context.managers)


class SleeperHistory:
    """The :data:`HistorySource` for Sleeper drafts."""

    def __init__(self, client: SleeperClient, loaded: Loaded, settings: HistorySettings) -> None:
        """``client`` should be a patient one: this reads a few dozen to a couple of
        hundred responses and is in no hurry."""
        self._client = client
        self._loaded = loaded
        self.settings = settings

    def _excluded(self, context: DraftContext) -> frozenset[str]:
        return _load_exclusions(self.settings, context)

    async def __call__(self, context: DraftContext) -> Starts:
        if context.platform is not Platform.SLEEPER:
            # ESPN team ids mean nothing to Sleeper, and ESPN keeps no past drafts we
            # can read without the user's login.
            return {}, no_history(context, "past drafts are read for Sleeper leagues only")
        if context.league_id is None:
            return {}, no_history(context, "this draft has no league to read past drafts of")
        # Files and the replay of past drafts are kept off the event loop.
        model, book, max_rounds = await asyncio.to_thread(self._loaded)
        try:
            excluded = await asyncio.to_thread(self._excluded, context)
        except (OSError, ValueError) as exc:
            # Without the list we can't tell who asked to be left out: nobody is read.
            log.warning("the exclusion list could not be read (%s)", type(exc).__name__)
            return {}, no_history(
                context, "the exclusion list could not be read, so no past drafts are used"
            )
        dataset = DatasetConfig(max_rounds=max_rounds)
        notes: list[str] = []
        with redacting_logs():
            try:
                league = await load_league_history(
                    self._client, context.league_id, max_seasons=self.settings.seasons
                )
            except AdapterError as exc:
                league = LeagueHistory(())
                notes.append(f"league history could not be read ({type(exc).__name__})")
            notes.extend(league.notes)
            past = [PastDraft(draft) for draft in league.drafts]
            other = await load_other_drafts(
                self._client,
                context,
                exclude=excluded,
                # What the league's own history already covers.
                skip_draft_ids={draft.draft_hash for draft in league.drafts},
                skip_league_ids={d.league_hash for d in league.drafts if d.league_hash},
                limits=self.settings.profiles,
                dataset=dataset,
            )
        notes.extend(other.notes)
        past.extend(other.drafts)
        priors, report = await asyncio.to_thread(
            starting_points, model, context, past, book, dataset=dataset, exclude=excluded
        )
        report = with_habits(report, context, [p.draft for p in past], book, excluded)
        return priors, report.model_copy(update={"notes": (*notes, *report.notes)})


FeedHistory = Callable[[str], tuple[Sequence[CorpusDraft], Sequence[str]] | None]
"""The past drafts the extension sent with an ESPN feed, and the notes on seasons it
left out, by feed id (the draft id of an ESPN context); ``None`` for no such feed."""


class EspnHistory:
    """The :data:`HistorySource` for ESPN drafts: the league's earlier seasons, which the
    extension read with the person's own ESPN login and sent with the feed (see
    :mod:`ontheclock.adapters.espn.history`). It reads nothing from ESPN itself.

    The same rules as Sleeper's: the exclusion list is required and applied (ESPN
    managers are named by owner key, so an entry for an ESPN manager is the keyed hash
    of their owner key), only kinds of draft the models were fitted on, capped weights,
    nothing stored. There are no cross-league profiles: ESPN lists no one's other
    leagues."""

    def __init__(self, feeds: FeedHistory, loaded: Loaded, settings: HistorySettings) -> None:
        self._feeds = feeds
        self._loaded = loaded
        self.settings = settings

    async def __call__(self, context: DraftContext) -> Starts:
        sent = self._feeds(context.draft_id)
        if sent is None:
            return {}, no_history(context, "this ESPN draft is no longer followed")
        drafts, sent_notes = sent
        if not drafts:
            note = "the extension found no earlier seasons of this league"
            return {}, no_history(context, sent_notes[0] if sent_notes else note)
        model, book, max_rounds = await asyncio.to_thread(self._loaded)
        try:
            excluded = await asyncio.to_thread(_load_exclusions, self.settings, context)
        except (OSError, ValueError) as exc:
            log.warning("the exclusion list could not be read (%s)", type(exc).__name__)
            return {}, no_history(
                context, "the exclusion list could not be read, so no past drafts are used"
            )
        used = drafts[: self.settings.seasons]
        priors, report = await asyncio.to_thread(
            starting_points,
            model,
            context,
            [PastDraft(draft) for draft in used],
            book,
            dataset=DatasetConfig(max_rounds=max_rounds),
            exclude=excluded,
        )
        report = with_habits(report, context, used, book, excluded)
        return priors, report.model_copy(update={"notes": (*sent_notes, *report.notes)})


class PlatformHistory:
    """One :data:`HistorySource` for every platform: each draft goes to its platform's
    reader, and a platform without one gets a note."""

    def __init__(self, readers: Mapping[Platform, HistorySource]) -> None:
        self.readers: Mapping[Platform, HistorySource] = dict(readers)

    async def __call__(self, context: DraftContext) -> Starts:
        reader = self.readers.get(context.platform)
        if reader is None:
            note = f"past drafts are not read for {context.platform} drafts"
            return {}, no_history(context, note)
        return await reader(context)
