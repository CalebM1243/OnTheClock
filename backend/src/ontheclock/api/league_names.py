"""What one ESPN read of a league tells another tab of the same league (issue #812): the
team names of the history read or the waivers upload, and the person's own team from the
waivers read or, once that is gone, the history read. Always the same person's own reads
(never another account's), ESPN's team names only (never a manager's), and nothing when
neither read says."""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import ValidationError

from ontheclock.waivers.espn import EspnWaiverSnapshot


def own_team(app: FastAPI, caller: str, league_id: str) -> int | None:
    """The person's team for the pages made from the history read: from their kept waivers
    read of this league, or what the history itself said when the waivers read is gone or is
    another season's (issue #1616)."""
    from ontheclock.api.powerrank import get_store_of
    from ontheclock.api.waivers import get_espn_store_of

    kept = get_espn_store_of(app).get(caller, league_id)
    history = get_store_of(app).get(caller, league_id)
    same = kept is not None and (history is None or history.season == kept.season)
    if kept is not None and kept.snapshot is not None and same:
        return kept.snapshot.team_id
    return None if history is None else history.team


def team_names_of_league(app: FastAPI, caller: str, league_id: str) -> dict[int, str]:
    """Team number -> ESPN's name for it, from the kept history read, else from the
    waivers upload; empty when neither is kept or neither names the teams."""
    from ontheclock.api.powerrank import get_store_of
    from ontheclock.api.waivers import get_espn_store_of

    history = get_store_of(app).get(caller, league_id)
    if history is not None and history.league.names:
        return dict(history.league.names)
    kept = get_espn_store_of(app).get(caller, league_id)
    sent = b"" if kept is None else kept.sent()
    if not sent:
        return {}
    try:
        snapshot = EspnWaiverSnapshot.model_validate_json(sent)
    except ValidationError:
        return {}
    return {t.id: t.name.strip() for t in snapshot.teams if t.name and t.name.strip()}
