"""A league's earlier drafts, so each manager can start from their own history.

Sleeper gives a renewed league a new id every season and links it to the one before
with ``previous_league_id``. This follows that chain back a few seasons and returns
each season's finished draft in the platform-free corpus format, which is what
:func:`ontheclock.prediction.priors.starting_points` replays.

Managers are identified by their Sleeper ``user_id`` (the draft's ``draft_order``, or
the roster's ``owner_id`` when the order is missing): the same key as
``Manager.user_id`` in the live draft's context. Team names, roster ids and draft slots
change between seasons and are never used to match. A co-managed team counts for its
main owner only.

Unlike the training corpus, ids here are **not** hashed, because they have to match the
live draft. So the result is for use in memory only: never write it to disk or a log.

Cost: four Sleeper calls per past season (league, its drafts, the draft, its picks),
plus one for rosters when the draft's order doesn't name every team. The walk is bounded
by ``max_seasons`` and never visits a league twice.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.corpus import NO_LEAGUE_IDS, to_corpus_draft
from ontheclock.adapters.sleeper.schemas import SleeperDraft
from ontheclock.prediction.corpus import CorpusDraft

log = logging.getLogger(__name__)

MAX_SEASONS = 5
"""Upper bound for ``max_seasons``. Older drafts count for almost nothing anyway."""

MAX_DRAFTS = 3
"""At most this many of a season's drafts are read to find one with picks."""


@dataclass(frozen=True)
class LeagueHistory:
    drafts: tuple[CorpusDraft, ...]
    """Finished drafts of earlier seasons, newest first. ``team_managers`` holds raw
    Sleeper user ids (see the module docstring)."""
    notes: tuple[str, ...] = ()
    """Why a season is missing, for the report shown to the user."""


def _same_id(raw: str | None) -> str | None:
    """Stands in for the corpus hasher: keeps ids as they are (in memory only)."""
    return raw.strip() if raw and raw.strip() else None


async def _with_order(client: SleeperClient, draft: SleeperDraft, league_id: str) -> SleeperDraft:
    """``draft`` with a ``draft_order`` for every slot we can name. Sleeper normally
    sends it; if it is missing or partial, the slot's roster owner fills in."""
    slots = draft.slot_to_roster_id or {}
    known = set((draft.draft_order or {}).values())
    if not slots or all(slot in known for slot in slots):
        return draft
    owner_of_roster = {
        roster.roster_id: roster.owner_id for roster in await client.get_league_rosters(league_id)
    }
    order = dict(draft.draft_order or {})
    for slot, roster_id in slots.items():
        owner = owner_of_roster.get(roster_id) if roster_id is not None else None
        if slot not in known and owner and owner not in order:
            order[owner] = slot
    return draft.model_copy(update={"draft_order": order})


async def load_league_history(
    client: SleeperClient, league_id: str, *, max_seasons: int = 3, include_own: bool = False
) -> LeagueHistory:
    """The finished drafts of the ``max_seasons`` seasons before ``league_id``'s.
    ``include_own``: ``league_id``'s own season too, when its draft is finished (it then
    counts toward ``max_seasons``), as before next season's league exists.

    Missing pieces (a season with no finished draft, a broken link) are noted and
    skipped; they never raise. Sleeper being unreachable does raise
    (:class:`PlatformUnavailableError`), so the caller can say history was not read.
    """
    if not 1 <= max_seasons <= MAX_SEASONS:
        raise ValueError(f"max_seasons must be in 1..{MAX_SEASONS}")
    drafts: list[CorpusDraft] = []
    notes: list[str] = []
    seen: set[str] = set() if include_own else {league_id}
    try:
        own = await client.get_league(league_id)
    except NotFoundError:
        return LeagueHistory((), (f"league {league_id} was not found",))
    previous: str | None = league_id if include_own else own.previous_league_id
    for _ in range(max_seasons):
        if previous is None or previous in NO_LEAGUE_IDS or previous in seen:
            break
        seen.add(previous)
        try:
            league = await client.get_league(previous)
            listed = await client.get_league_drafts(previous)
        except NotFoundError:
            notes.append("an earlier season of this league could not be found")
            break
        finished = [d for d in listed if d.status == "complete"]
        if not finished:
            if previous != league_id:  # the own season's draft is still to come
                notes.append(f"{league.season}: no finished draft")
            previous = league.previous_league_id
            continue
        # A league can have more than one draft in a season (a redo, a supplemental
        # draft): the main one is the longest, then the latest.
        finished.sort(
            key=lambda d: (d.settings.teams * d.settings.rounds, d.start_time or 0), reverse=True
        )
        try:
            # One set up and never held is "complete" with no picks: then the next.
            for listed_draft in finished[:MAX_DRAFTS]:
                picks = await client.get_draft_picks(listed_draft.draft_id)
                if picks:
                    break
            if not picks:
                notes.append(f"{league.season}: no finished draft")
                previous = league.previous_league_id
                continue
            draft = await client.get_draft(listed_draft.draft_id)
            draft = await _with_order(client, draft, previous)
            drafts.append(to_corpus_draft(draft, picks, league=league, hasher=_same_id))
        except (NotFoundError, UnexpectedPayloadError, ValueError, KeyError) as exc:
            # Never the raw error text: it can hold ids. The season is enough.
            log.warning(
                "league history: season %s could not be read (%s)",
                league.season,
                type(exc).__name__,
            )
            notes.append(f"{league.season}: the draft could not be read")
        previous = league.previous_league_id
    return LeagueHistory(tuple(drafts), tuple(notes))
