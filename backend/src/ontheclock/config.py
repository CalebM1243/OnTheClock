"""Runtime settings, read from environment variables prefixed ``ONTHECLOCK_``.

Railway (and Docker) inject configuration as environment variables, so this is the one
place the app reads them. Example: ``ONTHECLOCK_LOG_LEVEL=DEBUG``.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ontheclock.adapters.ratelimit import MAX_ALLOWED_PER_MINUTE

MIN_PRODUCTION_TOKEN_LENGTH = 32
"""``secrets.token_urlsafe(32)`` gives 43 characters. Anything much shorter can be
guessed by trying, and wrong guesses are not slowed down by the per-client limit."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONTHECLOCK_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    sleeper_base_url: str = "https://api.sleeper.app/v1"
    sleeper_timeout_seconds: float = 10.0
    sleeper_calls_per_minute: float = Field(default=600, gt=0, le=MAX_ALLOWED_PER_MINUTE)
    """Budget for every Sleeper call this process makes, all users together. Sleeper
    blocks an IP above 1,000 a minute. The budget is per process: with several
    processes behind one address (uvicorn ``--workers``, replicas), divide it by their
    number."""
    sleeper_max_wait_seconds: float = Field(default=5.0, ge=0)
    """A Sleeper call that would wait longer than this for its turn fails instead."""
    api_token: SecretStr | None = None
    """If set, every ``/api`` request must send ``Authorization: Bearer <token>``. In
    production the API answers 503 until a token is set: it is never open by default."""
    api_requests_per_minute: int = Field(default=60, ge=1)
    """Per client address, across the ``/api`` routes."""

    @field_validator("api_token", mode="before")
    @classmethod
    def _blank_token_is_no_token(cls, value: object) -> object:
        """A variable that exists but is empty (easy to do in a host's settings page)
        must not become a token that an empty ``Authorization: Bearer`` matches."""
        text = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(text, str):
            return text.strip() or None
        return value

    @property
    def api_token_problem(self) -> str | None:
        """In production: why the configured token can't be used, if it can't. Never
        includes the token."""
        if self.environment != "production" or self.api_token is None:
            return None
        length = len(self.api_token.get_secret_value())
        if length < MIN_PRODUCTION_TOKEN_LENGTH:
            return (
                f"ONTHECLOCK_API_TOKEN is too short for production: it has {length} "
                f"characters and needs at least {MIN_PRODUCTION_TOKEN_LENGTH}"
            )
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
