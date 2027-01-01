"""What every phone message must be once it leaves (issue #1924), for the stand-in senders."""

from __future__ import annotations

import json

from ontheclock.alerts_push.webpush import MAX_PAYLOAD, declared

ORIGIN = "https://handcuff.test"
ROOM = 500
"""More than the standard form adds beside the text it says again."""


def both_forms(payload: bytes) -> None:
    """The message carries its own fields and the standard form, within the size limit."""
    sent = declared(payload, ORIGIN)
    assert len(sent) <= MAX_PAYLOAD
    message = json.loads(sent)
    if "web_push" not in message:
        # Only a message too long to say twice goes without it, and it goes whole.
        assert sent == payload
        assert 2 * len(payload) > MAX_PAYLOAD - ROOM
        return
    told = message["notification"]
    assert (told["title"], told["body"], told["tag"]) == (
        message["title"],
        message["body"],
        message["tag"],
    )
    assert told["navigate"] == ORIGIN + message["url"]
