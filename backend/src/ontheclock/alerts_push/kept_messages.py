"""Keeping what was sent, so it can be read again in the app (docs/ALERTS.md, "Reading
them again"). Each of the senders calls :func:`keep` once per message, whether or not a
phone took it.

The words can hold a leaguemate's team name and the league's name: they are sealed with
the rest of the alerts file and are never logged. Nothing Yahoo said is written down
(docs/YAHOO_SEASON.md), so a message about a Yahoo league is kept without its words.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping

from ontheclock.alerts_push.store import Message, PushStore

log = logging.getLogger(__name__)

YAHOO_TITLE = "Yahoo league alert"
YAHOO_BODY = "Yahoo's words aren't kept here. Open your league to see where it stands."
MISSED_SECONDS = 36 * 3600.0
"""How far back a message no phone took is still reported; the page keeps today's."""


async def keep(
    store: PushStore,
    account: int,
    message: Mapping[str, object],
    *,
    sent: bool,
    about: Iterable[str],
    yahoo: bool,
) -> None:
    """``message``: as it was given to the push service. A failure is only logged: it
    never stops a message, or the marks saved for it."""
    try:
        until = message.get("until", 0)
        kept = Message(
            str(message["tag"]),
            YAHOO_TITLE if yahoo else str(message["title"]),
            YAHOO_BODY if yahoo else str(message["body"]),
            str(message.get("url", "")),
            until if isinstance(until, int) else 0,
            sent,
            frozenset(about),
        )
        await asyncio.to_thread(store.keep_message, account, kept)
    except Exception as exc:  # the text of the error could hold the words: only its type
        log.warning("phone alerts: a message wasn't kept (%s)", type(exc).__name__)


def missed_at(store: PushStore, account: int, now: float) -> int | None:
    """When the newest lately composed message that no phone took was composed, or
    ``None``. Never raises: the page it is on matters more."""
    try:
        for message in store.messages(account):
            if now - message.at > MISSED_SECONDS:
                return None
            if not message.sent:
                return int(message.at)
    except Exception as exc:
        log.warning("phone alerts: the messages weren't read (%s)", type(exc).__name__)
    return None
