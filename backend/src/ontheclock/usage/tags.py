"""The tag of a link like ``/app/?from=reddit`` (issue #1160): where a new account says
it came from. Only its count is kept, never with the account."""

from __future__ import annotations

import re
from collections.abc import Sequence

OWN_WORDS = frozenset({"direct", "extension", "other"})
"""Sources the server writes itself; a link can't claim them."""
_TAG = re.compile(r"[A-Za-z0-9-]{1,24}")


def link_tag(values: Sequence[str]) -> str | None:
    """The tag in an address's ``from`` values, lower case; ``None`` for none, several,
    or anything that is not a tag."""
    if len(values) != 1 or not _TAG.fullmatch(values[0]):
        return None
    tag = values[0].lower()
    return None if tag in OWN_WORDS else tag
