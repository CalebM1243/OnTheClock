"""The draft room's own list of players, for the pick predictions.

A draft room lists the players in the platform's order, and the platform's autopick
takes the best player on that list that fits the team. The pick models rank players by
the draft positions of the drafts they were fitted on (``adp.json``), which is a
different order: last summer's drafts for a mock held in December, and never exactly
the platform's. So a seat on autopick is predicted much better from the room's list
(see :meth:`ontheclock.prediction.live.LivePredictor.predict`).

For Sleeper the list comes with the season projections the pick advice already reads
(:data:`~ontheclock.adapters.sleeper.projections.LIST_FIELDS`), so reading it costs the
platform no call of its own. For ESPN it is ESPN's own draft ranking for the league's
kind, which the extension sends with the player list when it starts a feed
(:mod:`ontheclock.adapters.espn.rankings`): no call of the server's either.

The list also names its players, so the ones the models' ADP table has never seen
(next season's rookies, in a draft that stands in last season's table) are predicted
from their place on it instead of being left off the board
(:func:`~ontheclock.prediction.adp.fill_from_list`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date

from ontheclock.adapters.espn.source import EspnFeeds
from ontheclock.adapters.sleeper.projections import LIST_FIELDS, listed_places, listed_players
from ontheclock.adapters.yahoo.source import YahooFeeds
from ontheclock.domain.enums import Platform
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.adp import RoomList
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.sessions.advice import (
    Payload,
    ProjectionStore,
    ProjectionsUnavailableError,
    current_date,
    seasons_with_projections,
    stand_in_season,
)
from ontheclock.sessions.predictions import RoomListSource
from ontheclock.sessions.sheet import SHEET_DRAFT_PREFIX

log = logging.getLogger(__name__)

MIN_LISTED = 50
"""A payload that places fewer players than this has no list worth the name."""


async def listed_payload(
    store: ProjectionStore, season: str, field: str, today: date
) -> Payload | None:
    """The payload whose ``field`` list gives the average picks for ``season``: its own when
    it can be read and places enough players, else (for a season not started) the one
    before; ``None`` when neither does. Every page that prints an average pick asks here, so
    that one player has one."""
    previous = stand_in_season(season, today)
    for one in (season,) if previous is None else (season, previous):
        try:
            payload = await store.payload(one)
        except ProjectionsUnavailableError:
            continue
        if len(listed_places(payload.rows, field)) >= MIN_LISTED:
            return payload
    return None


class SleeperRoomList:
    """The list a Sleeper draft room shows for a draft's scoring format (a
    :data:`~ontheclock.sessions.predictions.RoomListSource`). Also for a cheat sheet's
    made-up draft of any platform: it follows no feed, so no ESPN ranking exists for it,
    and its odds should stand on this year's list like the prep board's. A live ESPN
    draft never gets it: its odds were measured with ESPN's list or none."""

    def __init__(
        self,
        store: ProjectionStore,
        *,
        today: Callable[[], date] = current_date,
    ) -> None:
        """``today``: the date that decides which seasons the server reads."""
        self._store = store
        self._today = today

    async def __call__(self, context: DraftContext) -> RoomList | None:
        if context.platform is not Platform.SLEEPER and not context.draft_id.startswith(
            SHEET_DRAFT_PREFIX
        ):
            return None
        bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
        today = self._today()
        if context.season not in seasons_with_projections(today):
            return None  # which seasons the server reads is not the caller's choice
        # The same payloads the advice reads for this draft, so no call of its own (every
        # season's payload carries the platform's current list).
        field = LIST_FIELDS[bucket]
        payload = await listed_payload(self._store, context.season, field, today)
        if payload is not None:
            return RoomList(listed_players(payload.rows, field))
        log.info("draft %s: no list of the room's could be read", context.draft_id)
        return None


class EspnRoomList:
    """The list an ESPN draft room shows: ESPN's ranking, as the extension sent it with
    the feed (a :data:`~ontheclock.sessions.predictions.RoomListSource`). ``feeds``
    gives the server's ESPN feeds (``None`` before they exist)."""

    def __init__(self, feeds: Callable[[], EspnFeeds | None]) -> None:
        self._feeds = feeds

    async def __call__(self, context: DraftContext) -> RoomList | None:
        if context.platform is not Platform.ESPN:
            return None
        feeds = self._feeds()
        feed = feeds.get(context.draft_id) if feeds is not None else None
        if feed is None or len(feed.room_list) < MIN_LISTED:
            return None
        return feed.room_list


class YahooRoomList:
    """The list a Yahoo draft room shows: Yahoo's own rank (or average pick), as the
    extension sent it with the feed (a :data:`~ontheclock.sessions.predictions.RoomListSource`).
    ``feeds`` gives the server's Yahoo feeds (``None`` before they exist)."""

    def __init__(self, feeds: Callable[[], YahooFeeds | None]) -> None:
        self._feeds = feeds

    async def __call__(self, context: DraftContext) -> RoomList | None:
        if context.platform is not Platform.YAHOO:
            return None
        feeds = self._feeds()
        feed = feeds.get(context.draft_id) if feeds is not None else None
        if feed is None or len(feed.room_list) < MIN_LISTED:
            return None
        return feed.room_list


class RoomLists:
    """Each platform's room list source, as one source."""

    def __init__(self, *sources: RoomListSource) -> None:
        self._sources = sources

    async def __call__(self, context: DraftContext) -> Mapping[str, float] | None:
        for source in self._sources:
            places = await source(context)
            if places:
                return places
        return None
