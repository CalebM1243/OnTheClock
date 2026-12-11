"""Errors raised by platform adapters."""

from __future__ import annotations


class AdapterError(Exception):
    """Base class for adapter failures."""


class NotFoundError(AdapterError):
    """The league or draft does not exist (or is not visible to us)."""


class PlatformUnavailableError(AdapterError):
    """The platform could not be reached or kept failing after retries."""


class RequestBudgetExceededError(PlatformUnavailableError):
    """Our own budget of requests to the platform is used up for the moment. Raised
    instead of queueing without limit, so a flood of work fails fast and the platform
    never sees more than it allows."""


class UnexpectedPayloadError(AdapterError):
    """The platform returned data we could not parse. Usually means its API changed."""


class WatchTimeoutError(AdapterError):
    """A live draft was watched for longer than the configured maximum without finishing."""
