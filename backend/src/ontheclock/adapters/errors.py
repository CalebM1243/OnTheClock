"""Errors raised by platform adapters."""

from __future__ import annotations


class AdapterError(Exception):
    """Base class for adapter failures."""


class NotFoundError(AdapterError):
    """The league or draft does not exist (or is not visible to us)."""


class PlatformUnavailableError(AdapterError):
    """The platform could not be reached or kept failing after retries."""


class UnexpectedPayloadError(AdapterError):
    """The platform returned data we could not parse. Usually means its API changed."""


class WatchTimeoutError(AdapterError):
    """A live draft was watched for longer than the configured maximum without finishing."""
