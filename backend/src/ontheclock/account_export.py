"""The copy of what is kept about a person that they can download (issue #2114).

Every holder of :mod:`ontheclock.account_data` is either in :data:`EXPORTS`, which gives
what it keeps in words a person can read, or in :data:`ONLY_COUNTED` with the reason its
contents are left out. ``test_account_export.py`` fails on a holder that is in neither, and
on a database table that is in neither :data:`TABLES` nor :data:`TABLES_LEFT_OUT`.

Never a secret: no export returns an access key or its print, a session, a phone's push
address or keys, or a Yahoo or connector token. Other people's text (league and team names,
in messages say) goes in as it was sent; it is data."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI

from ontheclock.account_data import AccountDataHolders, caller_key
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.alerts_push import status_news
from ontheclock.alerts_push.store import PushStore
from ontheclock.api import (
    advice_record,
    board,
    called,
    chance_line,
    followed,
    lineup_orders,
    monday,
    past_year,
    picks,
    pickup_record,
    playoff_odds,
    prizes,
    season_preview,
    trades,
    waivers,
)
from ontheclock.board.mates import Mate
from ontheclock.board.mates import read as read_mates
from ontheclock.board.notes import Look
from ontheclock.board.own_calls import SeasonCalls
from ontheclock.board.own_calls import read as read_calls
from ontheclock.draft_readings import DraftReadings
from ontheclock.league_copies import Kind
from ontheclock.practice.monday import MondayDraft
from ontheclock.saved_league import SavedLeagues
from ontheclock.story.shared import SharedStore
from ontheclock.usage.features import Feature, name_of

log = logging.getLogger(__name__)

Names = Mapping[str, SleeperPlayer]
"""Sleeper's player list as held, read on the event loop before any part is."""
Export = Callable[[FastAPI, int, Names], Any]

LEAGUE_COPY = (
    "A copy of an ESPN league page, not repeated here. It holds what the site showed: see "
    "the leagues under 'ESPN leagues read for waiver advice' and the saved league reads."
)
IN_MEMORY = "Held only while it is in use, and gone when the server restarts."


def _time(seconds: float) -> str | None:
    return datetime.fromtimestamp(seconds, UTC).isoformat() if seconds > 0 else None


def _named(names: Names, player_id: str) -> str | None:
    player = names.get(player_id)
    return None if player is None else player.name


def _saved_league(app: FastAPI, account_id: int, names: Names) -> Any:
    store = app.state.accounts
    if store is None:
        return None
    leagues = SavedLeagues(store)
    choice = leagues.get(account_id)
    if choice is None:
        return None
    out = choice.model_dump(by_alias=True, mode="json")
    if choice.username is None and (name := leagues.sleeper_name(account_id)) is not None:
        out["sleeperName"] = name
    return out


def _career(app: FastAPI, account_id: int, names: Names) -> Any:
    held = app.state.career.get(account_id)
    if held is None:
        return None
    return {
        "sleeperName": held.get("username"),
        "leagues": [
            {
                **{k: v for k, v in one.items() if k not in ("leagueId", "kind", "taken")},
                "youDrafted": [p["name"] for p in one.get("taken", [])],
            }
            for one in held.get("leagues", {}).values()
        ],
    }


def _draft_reading(app: FastAPI, account_id: int, names: Names) -> Any:
    store = app.state.accounts
    found = {} if store is None else DraftReadings(store).get(account_id)
    return {
        platform: {"at": at.isoformat(), "picks": picks} for platform, (at, picks) in found.items()
    }


def _board_notes(app: FastAPI, account_id: int, names: Names) -> Any:
    notes, key = board.get_notes_of(app), caller_key(account_id)
    return {
        "notes": [
            {
                "playerId": n.player_id,
                "player": _named(names, n.player_id),
                "tag": n.tag,
                "note": n.note,
                "updatedAt": n.updated_at.isoformat(),
            }
            for n in notes.all(key)
        ],
        "myList": [{"playerId": p, "player": _named(names, p)} for p in notes.order(key)],
        "ownCalls": _own_calls(read_calls(notes.own_calls(key)), names),
        "sinceYouLastLooked": _looked(notes.look(key)),
        "draftPlans": [
            {"league": p.league, "plan": json.loads(p.body), "updatedAt": p.updated_at.isoformat()}
            for p in notes.plans(key)
        ],
        "goals": [
            {"league": league, "goals": json.loads(body)} for league, body in notes.all_goals(key)
        ],
        "leaguemates": [
            {
                "league": league,
                "notes": [_mate(m) for m in (*kept.mates.values(), *kept.asked)],
            }
            for league in notes.mate_leagues(key)
            if (kept := read_mates(notes.mates(key, league))).held
        ],
        "draftPrep": [
            {"league": p.league, "done": json.loads(p.body), "updatedAt": p.updated_at.isoformat()}
            for p in notes.preps_done(key)
        ],
    }


def _own_calls(kept: SeasonCalls | None, names: Names) -> list[dict[str, Any]]:
    if kept is None:
        return []
    return [
        {
            "playerId": player,
            "player": _named(names, player),
            "season": kept.season,
            "gamesMissed": call.misses,
            "whenHePlays": call.better,
        }
        for player, call in kept.calls.items()
    ]


def _mate(mate: Mate) -> dict[str, Any]:
    marks = [m.model_dump(mode="json", exclude_none=True) for m in mate.marks]
    kept = {"team": mate.name, "note": mate.note, "marks": marks, "season": mate.season}
    return kept if mate.person is None else {**kept, "sleeperUserId": mate.person}


def _looked(look: Look) -> dict[str, str | None]:
    return {"gotIt": look.got_it, "lastVisit": look.visit, "visitBefore": look.earlier}


def _shared_recaps(app: FastAPI, account_id: int, names: Names) -> Any:
    """The links the person made, without their addresses (who has one can read it)."""
    store: SharedStore | None = getattr(app.state, "shared_recaps", None)
    if store is None:
        return []
    found = []
    for kept in store.of_account(caller_key(account_id)):
        recap = json.loads(kept.body)
        found.append(
            {
                "season": recap.get("season"),
                "week": recap.get("week"),
                "leagueName": recap.get("leagueName"),
                "made": kept.made.isoformat(),
                "expires": kept.expires.isoformat(),
            }
        )
    return found


def _followed(app: FastAPI, account_id: int, names: Names) -> Any:
    leagues = followed.get_followed_of(app).everything(caller_key(account_id))
    return [
        {"league": number, "players": [asdict(one) for one in players]}
        for number, players in enumerate(leagues, start=1)
    ]


def _champions(app: FastAPI, account_id: int, names: Names) -> Any:
    leagues = playoff_odds.get_champion_store_of(app).everything(caller_key(account_id))
    return [
        {"league": number, "champions": [asdict(one) for one in champions]}
        for number, champions in enumerate(leagues, start=1)
    ]


def _game_picks(app: FastAPI, account_id: int, names: Names) -> Any:
    return [
        {"season": season, "week": week, "picks": dict(kept.sides), "sure": kept.sure}
        for season, week, kept in picks.get_picks_of(app).everything(caller_key(account_id))
    ]


def _pickup_record(app: FastAPI, account_id: int, names: Names) -> Any:
    store = pickup_record.get_pickups_of(app)
    return [
        {"season": season, "week": week}
        | json.loads(json.dumps(asdict(kept), default=datetime.isoformat))
        for season, week, kept in store.everything(caller_key(account_id))
    ]


def _advice_record(app: FastAPI, account_id: int, names: Names) -> Any:
    store = advice_record.get_record_of(app)
    return [
        {
            "season": season,
            "week": week,
            "starters": [_named(names, p) or p for p in kept.starters],
            "advised": [
                json.loads(json.dumps(asdict(one), default=datetime.isoformat))
                for one in kept.swaps
            ],
            "points": {_named(names, p) or p: scored for p, scored in kept.scored.items()},
            "seenAt": None if kept.seen is None else kept.seen.isoformat(),
        }
        for season, week, kept in store.everything(caller_key(account_id))
    ]


def _chance_lines(app: FastAPI, account_id: int, names: Names) -> Any:
    store = chance_line.get_chances_of(app)
    return [
        {
            "season": season,
            "week": week,
            "points": [
                json.loads(json.dumps(asdict(one), default=datetime.isoformat))
                for one in line.points
            ],
            "players": dict(line.names),
        }
        for season, week, line in store.everything(caller_key(account_id))
    ]


def _called(app: FastAPI, account_id: int, names: Names) -> Any:
    store = called.get_called_of(app)
    return [
        {"season": season, **asdict(card)}
        for season, _, card in store.everything(caller_key(account_id))
    ]


def _season_previews(app: FastAPI, account_id: int, names: Names) -> Any:
    store = season_preview.get_preview_store_of(app)
    kept = store.everything(caller_key(account_id))
    return [{"league": number, **json.loads(text)} for number, text in enumerate(kept, start=1)]


def _past_years(app: FastAPI, account_id: int, names: Names) -> Any:
    drafts = past_year.get_past_years_of(app).drafts
    return [json.loads(text) for text in drafts.everything(caller_key(account_id))]


def _prizes(app: FastAPI, account_id: int, names: Names) -> Any:
    kept = prizes.get_prizes_of(app).everything(caller_key(account_id))
    return [{"league": number, **json.loads(text)} for number, text in enumerate(kept, start=1)]


def _lineup_orders(app: FastAPI, account_id: int, names: Names) -> Any:
    store = lineup_orders.get_orders_of(app)
    key = caller_key(account_id)
    agreed = store.agreed(key)

    def when(at: float | None) -> str | None:
        return None if at is None else datetime.fromtimestamp(at, UTC).isoformat()

    note = None if agreed is None else {"version": agreed[0], "at": when(agreed[1])}
    return {
        "agreedToTheNote": note,
        "aComputerLastAskedForWorkAt": when(store.last_seen(key)),
        "changes": [
            {
                "espnLeague": order.league_id,
                "season": order.season,
                "week": order.week,
                "askedAt": when(order.made_at),
                "endedAt": when(order.ended_at),
                "outcome": order.state,
                "reason": order.reason,
                "undo": order.undo_of is not None,
                "sentFromAPhone": order.until is not None,
                "team": order.team_id,
                "spotsBefore": {str(player): slot for player, slot in order.before.items()},
                "moves": [m.model_dump(by_alias=True) for m in order.moves],
            }
            for order in store.everything(key)
        ],
    }


def _trade_offers(app: FastAPI, account_id: int, names: Names) -> Any:
    def player(offer_names: Mapping[str, tuple[str, str | None]], player_id: str) -> str:
        known = offer_names.get(player_id)
        return known[0] if known else _named(names, player_id) or player_id

    return [
        {
            "otherTeam": o.label,
            "youGive": [player(o.names, p) for p in o.gives],
            "youGet": [player(o.names, p) for p in o.gets],
            "week": o.week,
            "marked": o.status.value,
            "at": o.at.isoformat(),
        }
        for o in trades.get_offers_of(app).offers(caller_key(account_id))
    ]


def _final_scores(store: PushStore, account_id: int) -> list[dict[str, Any]]:
    """The final scores held for the account and not yet sent (issue #2120)."""
    kept = store.final_memory(account_id)
    held = kept.get("held", []) if isinstance(kept, dict) else []
    return [
        {"platform": x.get("platform"), "leagueId": x.get("league"), "text": x.get("text")}
        for x in held
        if isinstance(x, dict)
    ]


def _phone_alerts(app: FastAPI, account_id: int, names: Names) -> Any:
    store = getattr(app.state, "alerts_store", None)
    if store is None:
        return None
    setting = store.setting(account_id)
    return {
        "phones": len(store.devices(account_id)),
        "aPhoneStoppedAt": store.dropped_at(account_id),
        "allMyLeagues": {
            "on": setting.on,
            "waiverAlerts": setting.waivers,
            "recap": setting.recap,
            "beforeDrafts": setting.drafts,
            "whenMyPickIsNear": setting.near,
            "sleeperUsername": setting.username,
            "timeZone": setting.zone,
        },
        "playerStatuses": status_news.readable(
            status_news.Memory.from_json(store.status_memory(account_id))
        ),
        "finalScoresWaiting": _final_scores(store, account_id),
        "leagues": [
            {
                "platform": one.platform,
                "leagueId": one.league_id,
                "name": one.title,
                "sleeperUsername": one.username,
                "kickoff": one.kickoff,
                "waivers": one.waivers,
                "recap": one.recap,
                "muted": one.muted,
            }
            for one in store.leagues(account_id)
        ],
        "drafts": [
            {"platform": d.platform, "name": d.name, "starts": _time(d.start), "spot": d.slot}
            for d in store.draft_notes(account_id)
        ],
        "messages": [
            {
                "at": _time(m.at),
                "title": m.title,
                "text": m.body,
                "link": m.url,
                "reachedAPhone": m.sent,
            }
            for m in store.messages(account_id)
        ],
    }


def _problem_reports(app: FastAPI, account_id: int, names: Names) -> Any:
    store = getattr(app.state, "problems", None)
    return [
        {
            "at": r.at.isoformat(),
            "kind": r.kind,
            "text": r.text,
            "handledAt": None if r.handled_at is None else r.handled_at.isoformat(),
        }
        for r in ([] if store is None else store.mine(account_id))
    ]


def _connector(app: FastAPI, account_id: int, names: Names) -> Any:
    store = getattr(app.state, "connector_store", None)
    if store is None:
        return None
    return {
        "apps": [
            {"app": c.label, "connected": _time(c.created), "lastUsed": _time(c.last_used)}
            for c in store.connections_of(account_id)
        ],
        "sleeperUsername": store.sleeper(account_id),
    }


def _yahoo(app: FastAPI, account_id: int, names: Names) -> Any:
    store = getattr(app.state, "yahoo_store", None)
    since = None if store is None else store.connected(account_id)
    return None if since is None else {"connected": _time(since)}


def _usage(app: FastAPI, account_id: int, names: Names) -> Any:
    store = getattr(app.state, "usage", None)
    days = {} if store is None else store.days(account_id)
    return [
        {"day": day, "used": [name_of(f) for f in Feature if bits & f]}
        for day, bits in sorted(days.items())
    ]


def _espn_leagues(app: FastAPI, account_id: int, names: Names) -> Any:
    return [
        {"leagueId": kept.league_id, "season": kept.season, "readAt": kept.read_at.isoformat()}
        for kept in waivers.get_espn_store_of(app).leagues(caller_key(account_id))
    ]


def _league_copies(app: FastAPI, account_id: int, names: Names) -> Any:
    restorer = getattr(app.state, "league_restorer", None)
    stamps = {} if restorer is None else restorer.store.stamps(account_id)
    if stamps is None:
        raise RuntimeError("the saved league reads can't be listed")
    # The file names leagues by a tag only: numbered here, so reads of one go together.
    numbers = {tag: i for i, tag in enumerate(sorted({tag for tag, _ in stamps}), start=1)}
    return [
        {"league": numbers[tag], "page": kind.value, "readAt": _time(saved)}
        for (tag, kind), saved in sorted(stamps.items())
    ]


def _last_seasons(app: FastAPI, account_id: int, names: Names) -> Any:
    restorer = getattr(app.state, "league_restorer", None)
    if restorer is None:
        return []
    rows = restorer.store.rows(account_id)
    if rows is None:
        raise RuntimeError("the saved league reads can't be listed")
    copies = restorer.store.load(account_id, {row for row in rows if row[1] is Kind.LAST_SEASON})
    # The codes of the teams' owners are no one's to read, the account's own included.
    return [
        {"leagueId": copy.league_id}
        | {k: v for k, v in json.loads(copy.payload).items() if k != "owners"}
        for copy in copies
    ]


def _imports(app: FastAPI, account_id: int, names: Names) -> Any:
    store = getattr(app.state, "imports", None)
    if store is None:
        return []
    return [
        {
            "platform": one.platform,
            "seasons": list(one.seasons),
            "addedAt": one.added_at.isoformat(),
            "consentWording": store.wording(str(account_id), one.league),
        }
        for one in store.leagues(str(account_id))
    ]


def _monday_mocks(app: FastAPI, account_id: int, names: Names) -> Any:
    kept = monday.get_store_of(app).everything(account_id)

    def shown(draft: MondayDraft) -> Any:
        changes = monday.changes_for(app, account_id, draft.changes)
        seen = draft.model_copy(update={"changes": changes})
        return seen.model_dump(mode="json", by_alias=True)

    return [
        {
            "league": follow.model_dump(mode="json", by_alias=True),
            "drafts": [shown(draft) for draft in drafts],
        }
        for follow, drafts in kept
    ]


EXPORTS: Mapping[str, Export] = {
    "saved-league": _saved_league,
    "career": _career,
    "draft-reading": _draft_reading,
    "board-notes": _board_notes,
    "followed-players": _followed,
    "shared-recaps": _shared_recaps,
    "game-picks": _game_picks,
    "espn-champions": _champions,
    "advice-record": _advice_record,
    "pickup-record": _pickup_record,
    "chance-lines": _chance_lines,
    "called-picks": _called,
    "prizes": _prizes,
    "lineup-orders": _lineup_orders,
    "season-previews": _season_previews,
    "monday-mocks": _monday_mocks,
    "past-years": _past_years,
    "trade-offers": _trade_offers,
    "phone-alerts": _phone_alerts,
    "problem-reports": _problem_reports,
    "claude-connector": _connector,
    "yahoo-sign-in": _yahoo,
    "usage-days": _usage,
    "espn-waivers": _espn_leagues,
    "espn-league-copies": _league_copies,
    "espn-last-season": _last_seasons,
    "league-imports": _imports,
}

ONLY_COUNTED: Mapping[str, str] = {
    **{
        name: LEAGUE_COPY
        for name in (
            "espn-lineups",
            "espn-trades",
            "espn-transactions",
            "espn-rivalries",
            "espn-score-changes",
            "espn-scouting",
            "espn-power-rankings",
            "espn-playoff-odds",
            "week-recaps",
        )
    },
    **{
        name: IN_MEMORY
        for name in (
            "autopick-marks",
            "practice-drafts",
            "practice-espn-leagues",
            "draft-rewinds",
            "espn-live-drafts",
            "yahoo-live-drafts",
        )
    },
    "espn-season-numbers": (
        "Weekly copies of ESPN's player projections, kept under a scrambled league id. "
        "Nothing about you is in them."
    ),
}

TABLES: Mapping[str, str] = {
    "saved_leagues": "saved-league",
    "draft_readings": "draft-reading",
    "notes": "board-notes",
    "list_order": "board-notes",
    "plans": "board-notes",
    "goals": "board-notes",
    "looks": "board-notes",
    "mates": "board-notes",
    "prep_done": "board-notes",
    "own_calls": "board-notes",
    "followed": "followed-players",
    "champions": "espn-champions",
    "offers": "trade-offers",
    "devices": "phone-alerts",
    "leagues": "phone-alerts",
    "account_alerts": "phone-alerts",
    "drafts": "phone-alerts",
    "statuses": "phone-alerts",
    "dropped_phones": "phone-alerts",
    "finals": "phone-alerts",
    "messages": "phone-alerts",
    "reports": "problem-reports",
    "connections": "claude-connector",
    "settings": "claude-connector",
    "yahoo": "yahoo-sign-in",
    "marks": "usage-days",
    "copies": "espn-league-copies",
    "imports": "league-imports",
    "weeks": "advice-record",
    "lines": "chance-lines",
    "recaps": "shared-recaps",
    "picks": "game-picks",
    "prizes": "prizes",
    "lineup_orders": "lineup-orders",
    "lineup_agreements": "lineup-orders",
    "phone_orders": "lineup-orders",
    "lineup_computers": "lineup-orders",
    "previews": "season-previews",
    "monday_leagues": "monday-mocks",
    "monday_weeks": "monday-mocks",
    "past_drafts": "past-years",
}
"""Every table that keeps something about a person, and the holder whose export gives it.
``test_account_export.py`` fails on a table that is neither here nor in the next."""

_NO_ONE = "Nothing in it belongs to one account."
TABLES_LEFT_OUT: Mapping[str, str] = {
    "accounts": "Given as 'account' at the top of the file, without the key's print.",
    "sessions": "Given as 'signIns' at the top of the file, without the sessions' prints.",
    "allowed_emails": "The invite list: the account's own address is at the top of the file.",
    "tokens": "Secrets: the prints of the connected apps' keys.",
    "sent": "Marks of which kickoff alerts went out; the messages themselves are given.",
    "scores": "Marks of which touchdown alerts went out; the messages themselves are given.",
    "monday_lists": "The public lists of players the newest two Monday mocks were made from.",
    "gone": "Marks of which league reads ran out, so a page can say so.",
    "agreed": "Which words of the consent box were agreed to for a shared league, given "
    "under 'imports'.",
    "account_features": "Which extra features the operator switched on.",
    "open_accounts": "A mark that the account was made while sign-up was open.",
    "account_deliveries": "The last time a phone alert was delivered, to tell unused accounts.",
    "unused_watch": "Marks of the check for unused accounts.",
    "extension_used": "A mark that the browser extension has signed in, so pages don't offer it.",
    **{
        name: _NO_ONE
        for name in (
            "file_id",
            "not_given",
            "signup_days",
            "order_totals",
            "unused_state",
            "server",
            "totals",
            "signups",
            "waiting",
            "telling",
            "turned_away",
            "page_errors",
            "shares",
            "tried",
        )
    },
}

ON_THE_LOOP = frozenset({*ONLY_COUNTED, "espn-waivers"})
"""Holders whose stores are in memory and changed on the event loop, so read there."""


def kept_for(
    app: FastAPI, holders: AccountDataHolders, name: str, account_id: int, names: Names
) -> Any:
    """One holder's part of the file. A part that can't be read says so; the rest is
    unharmed."""
    part: dict[str, Any] = {"what": holders.label(name)}
    try:
        part["count"] = holders.count(name, account_id)
        export = EXPORTS.get(name)
        if export is None:
            part["note"] = ONLY_COUNTED.get(name, "Its contents are not in this file.")
        else:
            part["data"] = export(app, account_id, names)
    except Exception:  # an account id is not personal; the holder's message might be
        log.exception("could not export an account's data from %s", name)
        part["missing"] = "This part couldn't be read just now. Try again later."
    return part
