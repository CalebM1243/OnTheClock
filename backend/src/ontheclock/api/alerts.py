"""Turning phone alerts on and off (docs/ALERTS.md). For signed-in accounts only.

* ``GET /api/v1/alerts``: whether alerts can be had here, and the key to subscribe with.
* ``POST /api/v1/alerts/devices``: keep this phone's push subscription.
* ``POST /api/v1/alerts/devices/check``: whether this phone is kept. The pages ask this when
  they open; only a tap keeps a phone, so "off on all phones" holds.
* ``POST /api/v1/alerts/devices/remove``: forget it.
* ``POST /api/v1/alerts/test``: send this phone a test notification.
* ``POST /api/v1/alerts/leagues``: alerts before kickoff for one league, on or off,
  and with them the Sunday waiver alert.
* ``POST /api/v1/alerts/leagues/leave``: leave a kept league out, or put it back.
* ``POST /api/v1/alerts/kinds``: one kind of alert (before kickoff, waivers, week recap,
  a change of a player's status),
  on or off for every league.
* ``POST /api/v1/alerts/off``: every alert off, by forgetting all the account's phones.
* ``POST /api/v1/alerts/drafts``: "Remind me before my drafts", on or off
  (:mod:`ontheclock.alerts_push.draft_day`).
* ``POST /api/v1/alerts/near``: "When my pick is near", on or off
  (:mod:`ontheclock.alerts_push.pick_near`).
* ``GET /api/v1/alerts/messages``: the messages of the last two weeks, newest first;
  ``DELETE`` empties the list.
* ``POST /api/v1/alerts/all``: "Alert me for all my leagues", on or off, with the waiver
  alerts for all of them (:mod:`ontheclock.alerts_push.all_leagues`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, replace
from functools import partial
from typing import Annotated, Literal, cast, get_args

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from pydantic.config import JsonDict

from ontheclock.account_data import caller_key, forget_if_deleted
from ontheclock.accounts import Account
from ontheclock.alerts_push.all_leagues import CARD_FRESH_SECONDS, Finder, look_failed, refresh
from ontheclock.alerts_push.draft_day import DraftReminders
from ontheclock.alerts_push.store import MAX_LEAGUES, League, Message, PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery, PushError, Sender, Subscription
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.api.turns import places_of
from ontheclock.api.yahoo_season import CONNECT_YAHOO, NOT_CONNECTED, accounts_of
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import ACCOUNT, not_counted

log = logging.getLogger(__name__)
LOOK_BUDGET = 12.0
"""Looking an account's leagues up for a request is given this long (the page waits 30 s),
then the answer goes with what was found before and the look counts as failed."""
MAX_EXCLUDED = 200
"""Leagues an account can leave out of "all my leagues"; past it, no more are noted."""

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["alerts"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

SIGN_IN = "Phone alerts need your own account: sign in, or use your own access key."
OFF = "Phone alerts are not set up on this server."
TEST_TTL = 300


_OMITTED: JsonDict = {"x-omitted": True}


def _off(value: bool) -> bool:
    return not value


@dataclass(frozen=True)
class Alerts:
    """What the server needs for phone alerts, once it has started."""

    store: PushStore
    sender: Sender
    finder: Finder | None = None
    """Finds an account's leagues for "Alert me for all my leagues" (``None``: off)."""
    drafts: DraftReminders | None = None
    """The reminders before a draft (``None``: off)."""


class WatchedOut(DomainModel):
    platform: Literal["sleeper", "espn", "yahoo"]
    league_id: str
    waivers: bool
    """Also alerted on Sunday about waiver moves."""
    found: bool = False
    """Found by "Alert me for all my leagues" rather than ticked by hand."""
    recap: bool = False
    """Also alerted on Tuesday when the week's recap is ready."""
    status: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    """Also alerted when a player on the team is ruled out or back (left out when not)."""
    scores: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    """Also alerted when a starter scores a touchdown (left out when not)."""
    kickoff: bool = True
    """Alerted before kickoff."""
    muted: bool = False
    """Left out on the alerts settings."""
    name: str = ""
    """Other people's text, already cleaned; empty until the league has been read."""


class LeftOutOut(DomainModel):
    platform: Literal["sleeper", "espn", "yahoo"]
    league_id: str
    name: str
    """Other people's text, already cleaned."""


class AlertsOut(DomainModel):
    available: bool
    reason: str | None
    """Why not, in words for the person."""
    public_key: str | None
    """What the browser subscribes with."""
    devices: int
    leagues: list[WatchedOut]
    """The leagues with alerts before kickoff."""
    all_leagues: bool | None = None
    """"Alert me for all my leagues": ``None`` when never chosen."""
    all_waivers: bool = False
    """With it, also the waiver alerts for all of them."""
    left_out: list[LeftOutOut] = Field(default_factory=list)
    """Leagues found but not watched, because :data:`MAX_LEAGUES` are."""
    draft_reminders: bool = False
    """"Remind me before my drafts"."""
    near_pick: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    """"When my pick is near"."""
    league_news: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    """The weekly off-season message about the leagues."""
    all_kickoff: bool = True
    """With :attr:`all_waivers` and :attr:`all_recap`: what a league added later starts
    with."""
    all_recap: bool = False
    all_status: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    all_scores: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    score_theirs: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    """The touchdown alerts also say the opponent's."""
    score_tens: bool = Field(default=False, exclude_if=_off, json_schema_extra=_OMITTED)
    """And each ten points a starter of mine passes."""
    dropped_at: int | None = Field(
        default=None, exclude_if=lambda at: at is None, json_schema_extra=_OMITTED
    )
    """When a push service dropped one of the phones (epoch seconds), until one is added
    again."""


class KindIn(DomainModel):
    kind: Literal["kickoff", "waivers", "recap", "status", "scores"]
    on: bool


class ScoresIn(DomainModel):
    theirs: bool
    tens: bool


class ScoresOut(DomainModel):
    score_theirs: bool
    score_tens: bool


class LeaveIn(DomainModel):
    platform: Literal["sleeper", "espn", "yahoo"]
    league_id: Annotated[str, Field(pattern=r"^\d{1,25}$")]
    out: bool


class DraftsIn(DomainModel):
    on: bool
    username: Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{0,40}$")] = ""
    time_zone: Annotated[str, Field(pattern=r"^[A-Za-z0-9_+/-]{0,64}$")] = ""


class DraftsOut(DomainModel):
    draft_reminders: bool


class NearIn(DomainModel):
    on: bool
    username: Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{0,40}$")] = ""
    time_zone: Annotated[str, Field(pattern=r"^[A-Za-z0-9_+/-]{0,64}$")] = ""


class LeagueNewsSwitch(DomainModel):
    league_news: bool


class NearOut(DomainModel):
    near_pick: bool


class AllIn(DomainModel):
    on: bool
    waivers: bool = False
    username: Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{0,40}$")] = ""
    """The Sleeper username whose leagues are looked up."""
    time_zone: Annotated[str, Field(pattern=r"^[A-Za-z0-9_+/-]{0,64}$")] = ""


class AllOut(DomainModel):
    all_leagues: bool
    all_waivers: bool
    leagues: list[WatchedOut]
    left_out: list[LeftOutOut]
    draft_reminders: bool = False
    """Turning all leagues on turns the draft reminders on too."""


class LeagueIn(DomainModel):
    platform: Literal["sleeper", "espn", "yahoo"]
    league_id: Annotated[str, Field(pattern=r"^\d{1,25}$")]
    username: Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{0,40}$")] = ""
    time_zone: Annotated[str, Field(pattern=r"^[A-Za-z0-9_+/-]{0,64}$")] = ""
    """The browser's, to say when an ESPN league was last read."""
    on: bool
    """Alerts for this league; off turns the waiver ones off too."""
    waivers: bool | None = None
    """Also alert on Sunday about waiver moves. Left out (with :attr:`recap` and
    :attr:`kickoff`): as the league has it, or as the account chose."""
    recap: bool | None = None
    """Also alert on Tuesday when the week's recap is ready."""
    kickoff: bool | None = None
    """Alert before kickoff."""

    @model_validator(mode="after")
    def _whose_team(self) -> LeagueIn:
        if self.on and self.platform == "sleeper" and not self.username:
            raise ValueError("a Sleeper league needs the username whose team it is")
        return self


class LeaguesOut(DomainModel):
    leagues: list[WatchedOut]


class DeviceKeys(DomainModel):
    p256dh: Annotated[str, Field(min_length=1, max_length=120)]
    auth: Annotated[str, Field(min_length=1, max_length=40)]


class DeviceIn(DomainModel):
    endpoint: Annotated[str, Field(min_length=1, max_length=1024)]
    keys: DeviceKeys


class DeviceName(DomainModel):
    endpoint: Annotated[str, Field(min_length=1, max_length=1024)]


class DevicesOut(DomainModel):
    devices: int


class KeptPhoneOut(DomainModel):
    kept: bool


class SentOut(DomainModel):
    sent: bool


MessageKind = Literal[
    "kickoff",
    "saturday",
    "waivers",
    "evening",
    "midweek",
    "draft",
    "deadline",
    "recap",
    "status",
    "final",
    "touchdown",
    "news",
]


class MessageOut(DomainModel):
    at: int
    """When it was sent (epoch seconds)."""
    kind: MessageKind
    title: str
    """Holds other people's text (league and team names), already cleaned."""
    body: str
    url: str
    """Where its tap leads: a path of this site."""
    until: int | None
    """When it stops mattering (epoch seconds)."""
    sent: bool
    """Whether at least one phone's push service took it."""


class MessagesOut(DomainModel):
    messages: list[MessageOut]


def _message(kept: Message) -> MessageOut:
    start = kept.tag.split("-", 1)[0]
    return MessageOut(
        at=int(kept.at),
        kind=cast(MessageKind, start if start in get_args(MessageKind) else "kickoff"),
        title=kept.title,
        body=kept.body,
        url=kept.url,
        until=kept.until or None,
        sent=kept.sent,
    )


def _account(request: Request) -> Account | None:
    caller = getattr(request.state, "caller", None)
    return caller.account if isinstance(caller, Caller) else None


def _other(platform: str) -> Literal["sleeper", "yahoo"]:
    return "yahoo" if platform == "yahoo" else "sleeper"


def _watched(alerts: Alerts, account: int) -> list[WatchedOut]:
    return [
        WatchedOut(
            platform="espn" if x.platform == "espn" else _other(x.platform),
            league_id=x.league_id,
            waivers=x.waivers,
            found=x.auto,
            recap=x.recap,
            status=x.status and x.platform != "yahoo",  # none for Yahoo's leagues
            scores=x.scores and x.platform != "yahoo",
            kickoff=x.kickoff,
            muted=x.muted,
            name=x.title,
        )
        for x in alerts.store.leagues(account)
    ]


def _left_out(setting: Setting) -> list[LeftOutOut]:
    return [
        LeftOutOut(platform="espn" if p == "espn" else "sleeper", league_id=i, name=n)
        for p, i, n in setting.left_out
    ]


def _ready(request: Request) -> tuple[Alerts, Account]:
    account = _account(request)
    if account is None:
        raise HTTPException(status_code=403, detail=SIGN_IN)
    alerts: Alerts | None = getattr(request.app.state, "alerts", None)
    if alerts is None:
        raise HTTPException(status_code=503, detail=OFF)
    return alerts, account


def _include(alerts: Alerts, account: int, league: LeagueIn, wanted: bool) -> None:
    """With "all my leagues" chosen, a league turned off by hand stays out, and one turned
    on again goes back. The Sleeper username given with a league is kept for the account."""
    tag = alerts.store.tag_of(league.platform, league.league_id)

    def change(now: Setting) -> Setting:
        left = now.excluded - {tag}
        if not wanted and len(left) < MAX_EXCLUDED:
            left |= {tag}
        name = now.username or (league.username if league.platform == "sleeper" else "")
        return replace(now, excluded=left, username=name)

    if alerts.store.setting(account).chosen:
        alerts.store.update_setting(account, change)


async def _look(request: Request, alerts: Alerts, finder: Finder, account: int) -> None:
    """Look the account's leagues up now. It takes a place like the League pages (three
    calls to Sleeper), waiting included in :data:`LOOK_BUDGET`. Never raises."""
    try:
        async with (
            asyncio.timeout(LOOK_BUDGET),
            places_of(request.app).place(caller_key(account)),
        ):
            await refresh(alerts.store, finder, account)
    except Exception:  # what was found before stays; the daily look tries again in an hour
        log.warning("phone alerts: the leagues weren't looked up for a request")
        await look_failed(alerts.store, account)


@router.get("", response_model=AlertsOut)
@not_counted(ACCOUNT)
async def alerts_status(request: Request) -> AlertsOut:
    account = _account(request)
    alerts: Alerts | None = getattr(request.app.state, "alerts", None)
    if account is None or alerts is None:
        reason = SIGN_IN if account is None else OFF
        return AlertsOut(available=False, reason=reason, public_key=None, devices=0, leagues=[])
    count = await asyncio.to_thread(alerts.store.count, account.id)
    setting = await asyncio.to_thread(alerts.store.setting, account.id)
    if (
        setting.on
        and alerts.finder is not None
        and time.time() - max(setting.looked, setting.tried) > CARD_FRESH_SECONDS
    ):
        # Opening the card looks again, so a league added today shows at once.
        await _look(request, alerts, alerts.finder, account.id)
        setting = await asyncio.to_thread(alerts.store.setting, account.id)
    dropped = await asyncio.to_thread(alerts.store.dropped_at, account.id)
    return AlertsOut(
        available=True,
        reason=None,
        public_key=alerts.sender.key.public,
        devices=count,
        leagues=await asyncio.to_thread(_watched, alerts, account.id),
        all_leagues=setting.on if setting.chosen else None,
        all_waivers=setting.waivers,
        left_out=_left_out(setting),
        draft_reminders=setting.drafts,
        near_pick=setting.near,
        league_news=setting.news,
        all_kickoff=setting.kickoff,
        all_recap=setting.recap,
        all_status=setting.status,
        all_scores=setting.scores,
        score_theirs=setting.score_theirs,
        score_tens=setting.score_tens,
        dropped_at=None if dropped is None else int(dropped),
    )


async def _look_drafts(alerts: Alerts, account: int) -> None:
    """Keep the drafts' dates now, so one that is close still gets its reminder."""
    if alerts.drafts is None:
        return
    try:
        async with asyncio.timeout(LOOK_BUDGET):
            await alerts.drafts.look(account, time.time())
    except Exception:  # the next check looks again
        log.warning("phone alerts: the drafts weren't looked up for a request")


@router.post("/drafts", response_model=DraftsOut)
@not_counted(ACCOUNT)
async def remind_drafts(request: Request, body: DraftsIn) -> DraftsOut:
    alerts, account = _ready(request)

    def change(now: Setting) -> Setting:
        return replace(
            now,
            drafts=body.on,
            username=body.username or now.username,
            zone=body.time_zone or now.zone,
            drafts_looked=0.0,
        )

    setting = await asyncio.to_thread(
        partial(alerts.store.update_setting, account.id, change, create=True)
    )
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    if setting.drafts:
        await _look_drafts(alerts, account.id)
    else:
        await asyncio.to_thread(alerts.store.drop_drafts, account.id)
    return DraftsOut(draft_reminders=setting.drafts)


@router.post("/near", response_model=NearOut)
@not_counted(ACCOUNT)
async def alert_near_pick(request: Request, body: NearIn) -> NearOut:
    alerts, account = _ready(request)

    def change(now: Setting) -> Setting:
        return replace(
            now,
            near=body.on,
            username=body.username or now.username,
            zone=body.time_zone or now.zone,
        )

    setting = await asyncio.to_thread(
        partial(alerts.store.update_setting, account.id, change, create=True)
    )
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    return NearOut(near_pick=setting.near)


@router.post("/league-news", response_model=LeagueNewsSwitch)
@not_counted(ACCOUNT)
async def alert_league_news(request: Request, body: NearIn) -> LeagueNewsSwitch:
    alerts, account = _ready(request)

    def change(now: Setting) -> Setting:
        return replace(
            now,
            news=body.on,
            username=body.username or now.username,
            zone=body.time_zone or now.zone,
        )

    setting = await asyncio.to_thread(
        partial(alerts.store.update_setting, account.id, change, create=True)
    )
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    return LeagueNewsSwitch(league_news=setting.news)


@router.post("/all", response_model=AllOut)
@not_counted(ACCOUNT)
async def watch_all(request: Request, body: AllIn) -> AllOut:
    alerts, account = _ready(request)

    look_drafts = False
    new = await asyncio.to_thread(_new_to_alerts, alerts, account.id)

    def change(now: Setting) -> Setting:
        nonlocal look_drafts
        # The waivers box saves this switch too: draft reminders follow the switch only
        # when the switch itself changes, so turned off by hand they stay off.
        switched = body.on != now.on or not now.chosen
        drafts = body.on if switched else now.drafts
        look_drafts = drafts and (switched or bool(body.username and body.username != now.username))
        return replace(
            now,
            chosen=True,
            on=body.on,
            drafts=drafts,
            drafts_looked=0.0 if look_drafts else now.drafts_looked,
            waivers=body.waivers if body.on else now.waivers,
            status=now.status or (new and body.on),
            username=body.username or now.username,
            zone=body.time_zone or now.zone,
            looked=0.0,
            tried=0.0,
        )

    setting = await asyncio.to_thread(
        partial(alerts.store.update_setting, account.id, change, create=True)
    )
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    if not setting.on:
        await asyncio.to_thread(alerts.store.drop_found, account.id)
        await asyncio.to_thread(alerts.store.drop_drafts, account.id)
    else:
        if alerts.finder is not None:
            await _look(request, alerts, alerts.finder, account.id)
        if look_drafts:
            await _look_drafts(alerts, account.id)
    setting = await asyncio.to_thread(alerts.store.setting, account.id)
    return AllOut(
        all_leagues=setting.on,
        all_waivers=setting.waivers,
        leagues=await asyncio.to_thread(_watched, alerts, account.id),
        left_out=_left_out(setting),
        draft_reminders=setting.drafts,
    )


def _new_to_alerts(alerts: Alerts, account: int) -> bool:
    """Nothing chosen, and no league kept without "status changes": it is then part of
    turning alerts on. Someone who had alerts before it was there switches it on
    themselves."""
    if alerts.store.setting(account).chosen:
        return False
    return all(league.status for league in alerts.store.leagues(account))


def _asked(alerts: Alerts, account: int, league: LeagueIn) -> League:
    """The league to keep: what the request names, else as it is kept, else as the account
    chose."""
    named = (league.platform, league.league_id)
    kept = next(
        (x for x in alerts.store.leagues(account) if (x.platform, x.league_id) == named), None
    )
    was = kept or alerts.store.setting(account)
    return League(
        league.platform,
        league.league_id,
        league.username,
        zone=league.time_zone,
        waivers=was.waivers if league.waivers is None else league.waivers,
        recap=was.recap if league.recap is None else league.recap,
        status=was.status if kept else _new_to_alerts(alerts, account),
        kickoff=was.kickoff if league.kickoff is None else league.kickoff,
        scores=was.scores,
    )


@router.post("/kinds", response_model=LeaguesOut)
@not_counted(ACCOUNT)
async def switch_kind(request: Request, body: KindIn) -> LeaguesOut:
    alerts, account = _ready(request)
    await asyncio.to_thread(alerts.store.set_kind, account.id, body.kind, body.on)
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    return LeaguesOut(leagues=await asyncio.to_thread(_watched, alerts, account.id))


@router.post("/scores", response_model=ScoresOut)
@not_counted(ACCOUNT)
async def score_choices(request: Request, body: ScoresIn) -> ScoresOut:
    alerts, account = _ready(request)

    def change(now: Setting) -> Setting:
        return replace(now, score_theirs=body.theirs, score_tens=body.tens)

    setting = await asyncio.to_thread(
        partial(alerts.store.update_setting, account.id, change, create=True)
    )
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    return ScoresOut(score_theirs=setting.score_theirs, score_tens=setting.score_tens)


@router.post("/leagues/leave", response_model=LeaguesOut)
@not_counted(ACCOUNT)
async def leave_league(request: Request, body: LeaveIn) -> LeaguesOut:
    alerts, account = _ready(request)
    await asyncio.to_thread(alerts.store.mute, account.id, body.platform, body.league_id, body.out)
    return LeaguesOut(leagues=await asyncio.to_thread(_watched, alerts, account.id))


@router.post("/off", response_model=DevicesOut)
@not_counted(ACCOUNT)
async def all_off(request: Request) -> DevicesOut:
    alerts, account = _ready(request)
    await asyncio.to_thread(alerts.store.remove_all, account.id)
    return DevicesOut(devices=await asyncio.to_thread(alerts.store.count, account.id))


@router.post("/leagues", response_model=LeaguesOut)
@not_counted(ACCOUNT)
async def watch_league(request: Request, league: LeagueIn) -> LeaguesOut:
    alerts, account = _ready(request)
    if league.on and league.platform == "yahoo":
        await _connected_yahoo(request, account.id)
        league = league.model_copy(update={"username": ""})
    if league.on:
        kept = await asyncio.to_thread(_asked, alerts, account.id, league)
        if not await asyncio.to_thread(alerts.store.watch, account.id, kept):
            raise HTTPException(
                status_code=409, detail=f"Alerts are on for {MAX_LEAGUES} leagues already."
            )
        if await forget_if_deleted(request.app, account):
            raise HTTPException(status_code=401, detail="That account was deleted.")
        if league.platform == "yahoo":
            await _still_yahoo(request, alerts, account.id)
        await asyncio.to_thread(_include, alerts, account.id, league, True)
    else:
        await asyncio.to_thread(alerts.store.unwatch, account.id, league.platform, league.league_id)
        await asyncio.to_thread(_include, alerts, account.id, league, False)
    return LeaguesOut(leagues=await asyncio.to_thread(_watched, alerts, account.id))


async def _connected_yahoo(request: Request, account: int) -> None:
    """Alerts for a Yahoo league need the Yahoo switch on and Yahoo connected."""
    yahoo = accounts_of(request)  # 404 while the switch is off for this caller
    if await asyncio.to_thread(yahoo.connected_at, account) is None:
        raise HTTPException(status_code=CONNECT_YAHOO, detail=NOT_CONNECTED)


async def _still_yahoo(request: Request, alerts: Alerts, account: int) -> None:
    """Disconnected while the league was being saved: it goes with the connection."""
    try:
        await _connected_yahoo(request, account)
    except HTTPException:
        await asyncio.to_thread(alerts.store.unwatch_platform, account, "yahoo")
        raise


@router.post("/devices", response_model=DevicesOut)
@not_counted(ACCOUNT)
async def add_device(request: Request, device: DeviceIn) -> DevicesOut:
    alerts, account = _ready(request)
    try:
        subscription = Subscription.checked(device.endpoint, device.keys.p256dh, device.keys.auth)
    except PushError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await asyncio.to_thread(alerts.store.add, account.id, subscription)
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    if not request.app.state.gate.still_valid(request.state.caller):
        # Signed out while this was on its way.
        await asyncio.to_thread(alerts.store.remove, account.id, subscription.endpoint)
        raise HTTPException(status_code=401, detail="Sign in again.")
    return DevicesOut(devices=await asyncio.to_thread(alerts.store.count, account.id))


@router.post("/devices/check", response_model=KeptPhoneOut)
@not_counted(ACCOUNT)
async def check_device(request: Request, device: DeviceName) -> KeptPhoneOut:
    """Whether this account keeps the phone. Changes nothing."""
    alerts, account = _ready(request)
    held = await asyncio.to_thread(alerts.store.devices, account.id)
    return KeptPhoneOut(kept=any(s.endpoint == device.endpoint for s in held))


@router.post("/devices/remove", response_model=DevicesOut)
@not_counted(ACCOUNT)
async def remove_device(request: Request, device: DeviceName) -> DevicesOut:
    alerts, account = _ready(request)
    await asyncio.to_thread(alerts.store.remove, account.id, device.endpoint)
    return DevicesOut(devices=await asyncio.to_thread(alerts.store.count, account.id))


@router.post("/test", response_model=SentOut)
@not_counted(ACCOUNT)
async def send_test(request: Request, device: DeviceName) -> SentOut:
    alerts, account = _ready(request)
    held = await asyncio.to_thread(alerts.store.devices, account.id)
    subscription = next((s for s in held if s.endpoint == device.endpoint), None)
    if subscription is None:
        raise HTTPException(status_code=404, detail="This phone isn't turned on for alerts.")
    payload = json.dumps(
        {
            "title": "Handcuff test alert",
            "body": "Alerts reach this phone.",
            "url": "/app/league/#lineup",
            "tag": "test",
        }
    ).encode()
    outcome = await alerts.sender.send(subscription, payload, ttl=TEST_TTL)
    if outcome is Delivery.GONE:
        await asyncio.to_thread(alerts.store.drop_gone, account.id, device.endpoint)
        raise HTTPException(
            status_code=404, detail="This phone stopped accepting alerts. Turn them on again."
        )
    if outcome is Delivery.FAILED:
        raise HTTPException(status_code=502, detail="The push service didn't take the alert.")
    return SentOut(sent=True)


@router.get("/messages", response_model=MessagesOut)
@not_counted(ACCOUNT)
async def read_messages(request: Request) -> MessagesOut:
    alerts, account = _ready(request)
    kept = await asyncio.to_thread(alerts.store.messages, account.id)
    return MessagesOut(messages=[_message(x) for x in kept])


@router.delete("/messages", response_model=MessagesOut)
@not_counted(ACCOUNT)
async def clear_messages(request: Request) -> MessagesOut:
    alerts, account = _ready(request)
    await asyncio.to_thread(alerts.store.clear_messages, account.id)
    return MessagesOut(messages=[])
