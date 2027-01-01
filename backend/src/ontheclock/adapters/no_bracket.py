"""A platform with no playoff bracket to give, said to the playoff odds."""

from __future__ import annotations

from ontheclock.adapters.errors import NotFoundError


class BracketNotSharedError(NotFoundError):
    """The platform sends no playoff bracket, nor enough to make one from: the odds use
    the seeds. The message is shown on the page."""
