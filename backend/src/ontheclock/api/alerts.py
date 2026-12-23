"""Turning phone alerts on and off (docs/ALERTS.md). For signed-in accounts only.

* ``GET /api/v1/alerts``: whether alerts can be had here, and the key to subscribe with.
* ``POST /api/v1/alerts/devices``: keep this phone's push subscription.
* ``POST /api/v1/alerts/devices/remove``: forget it.
* ``POST /api/v1/alerts/test``: send this phone a test notification.
* ``POST /api/v1/alerts/leagues``: alerts before kickoff for one league, on or off,
  and with them the Sunday waiver alert.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator

from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import Account
from ontheclock.alerts_push.store import MAX_LEAGUES, League, PushStore
from ontheclock.alerts_push.webpush import Delivery, PushError, Sender, Subscription
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.domain.models import DomainModel

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["alerts"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

SIGN_IN = "Phone alerts need your own account: sign in, or use your own access key."
OFF = "Phone alerts are not set up on this server."
TEST_TTL = 300


@dataclass(frozen=True)
class Alerts:
    """What the server needs for phone alerts, once it has started."""

    store: PushStore
    sender: Sender


class WatchedOut(DomainModel):
    platform: Literal["sleeper", "espn"]
    league_id: str
    waivers: bool
    """Also alerted on Sunday about waiver moves."""


class AlertsOut(DomainModel):
    available: bool
    reason: str | None
    """Why not, in words for the person."""
    public_key: str | None
    """What the browser subscribes with."""
    devices: int
    leagues: list[WatchedOut]
    """The leagues with alerts before kickoff."""


class LeagueIn(DomainModel):
    platform: Literal["sleeper", "espn"]
    league_id: Annotated[str, Field(pattern=r"^\d{1,25}$")]
    username: Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{0,40}$")] = ""
    time_zone: Annotated[str, Field(pattern=r"^[A-Za-z0-9_+/-]{0,64}$")] = ""
    """The browser's, to say when an ESPN league was last read."""
    on: bool
    """Alerts for this league; off turns the waiver ones off too."""
    waivers: bool = False
    """Also alert on Sunday about waiver moves."""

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


class SentOut(DomainModel):
    sent: bool


def _account(request: Request) -> Account | None:
    caller = getattr(request.state, "caller", None)
    return caller.account if isinstance(caller, Caller) else None


def _watched(alerts: Alerts, account: int) -> list[WatchedOut]:
    return [
        WatchedOut(
            platform="espn" if x.platform == "espn" else "sleeper",
            league_id=x.league_id,
            waivers=x.waivers,
        )
        for x in alerts.store.leagues(account)
    ]


def _ready(request: Request) -> tuple[Alerts, Account]:
    account = _account(request)
    if account is None:
        raise HTTPException(status_code=403, detail=SIGN_IN)
    alerts: Alerts | None = getattr(request.app.state, "alerts", None)
    if alerts is None:
        raise HTTPException(status_code=503, detail=OFF)
    return alerts, account


@router.get("", response_model=AlertsOut)
async def alerts_status(request: Request) -> AlertsOut:
    account = _account(request)
    alerts: Alerts | None = getattr(request.app.state, "alerts", None)
    if account is None or alerts is None:
        reason = SIGN_IN if account is None else OFF
        return AlertsOut(available=False, reason=reason, public_key=None, devices=0, leagues=[])
    count = await asyncio.to_thread(alerts.store.count, account.id)
    return AlertsOut(
        available=True,
        reason=None,
        public_key=alerts.sender.key.public,
        devices=count,
        leagues=await asyncio.to_thread(_watched, alerts, account.id),
    )


@router.post("/leagues", response_model=LeaguesOut)
async def watch_league(request: Request, league: LeagueIn) -> LeaguesOut:
    alerts, account = _ready(request)
    if league.on:
        kept = League(
            league.platform,
            league.league_id,
            league.username,
            zone=league.time_zone,
            waivers=league.waivers,
        )
        if not await asyncio.to_thread(alerts.store.watch, account.id, kept):
            raise HTTPException(
                status_code=409, detail=f"Alerts are on for {MAX_LEAGUES} leagues already."
            )
        if await forget_if_deleted(request.app, account):
            raise HTTPException(status_code=401, detail="That account was deleted.")
    else:
        await asyncio.to_thread(alerts.store.unwatch, account.id, league.platform, league.league_id)
    return LeaguesOut(leagues=await asyncio.to_thread(_watched, alerts, account.id))


@router.post("/devices", response_model=DevicesOut)
async def add_device(request: Request, device: DeviceIn) -> DevicesOut:
    alerts, account = _ready(request)
    try:
        subscription = Subscription.checked(device.endpoint, device.keys.p256dh, device.keys.auth)
    except PushError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await asyncio.to_thread(alerts.store.add, account.id, subscription)
    if await forget_if_deleted(request.app, account):
        raise HTTPException(status_code=401, detail="That account was deleted.")
    return DevicesOut(devices=await asyncio.to_thread(alerts.store.count, account.id))


@router.post("/devices/remove", response_model=DevicesOut)
async def remove_device(request: Request, device: DeviceName) -> DevicesOut:
    alerts, account = _ready(request)
    await asyncio.to_thread(alerts.store.remove, account.id, device.endpoint)
    return DevicesOut(devices=await asyncio.to_thread(alerts.store.count, account.id))


@router.post("/test", response_model=SentOut)
async def send_test(request: Request, device: DeviceName) -> SentOut:
    alerts, account = _ready(request)
    held = await asyncio.to_thread(alerts.store.devices, account.id)
    subscription = next((s for s in held if s.endpoint == device.endpoint), None)
    if subscription is None:
        raise HTTPException(status_code=404, detail="This phone isn't turned on for alerts.")
    payload = json.dumps(
        {
            "title": "OnTheClock test alert",
            "body": "Alerts reach this phone.",
            "url": "/app/league/#lineup",
            "tag": "test",
        }
    ).encode()
    outcome = await alerts.sender.send(subscription, payload, ttl=TEST_TTL)
    if outcome is Delivery.GONE:
        await asyncio.to_thread(alerts.store.remove, account.id, device.endpoint)
        raise HTTPException(
            status_code=404, detail="This phone stopped accepting alerts. Turn them on again."
        )
    if outcome is Delivery.FAILED:
        raise HTTPException(status_code=502, detail="The push service didn't take the alert.")
    return SentOut(sent=True)
