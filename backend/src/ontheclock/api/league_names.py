"""What one ESPN read of a league tells another tab of the same league (issue #812): the
team names of the history read or the waivers upload, and the person's own team from the
waivers read. Always the same person's own reads (never another account's), ESPN's team
names only (never a manager's), and nothing when the other read isn't there."""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import ValidationError

from ontheclock.waivers.espn import EspnWaiverSnapshot


def own_team(app: FastAPI, caller: str, league_id: str) -> int | None:
    """The person's team from their kept waivers read of this league."""
    from ontheclock.api.waivers import get_espn_store_of

    kept = get_espn_store_of(app).get(caller, league_id)
    return None if kept is None or kept.snapshot is None else kept.snapshot.team_id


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
