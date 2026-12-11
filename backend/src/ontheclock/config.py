"""Runtime settings, read from environment variables prefixed ``ONTHECLOCK_``.

Railway (and Docker) inject configuration as environment variables, so this is the one
place the app reads them. Example: ``ONTHECLOCK_LOG_LEVEL=DEBUG``.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from ontheclock.adapters.ratelimit import MAX_ALLOWED_PER_MINUTE


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONTHECLOCK_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    sleeper_base_url: str = "https://api.sleeper.app/v1"
    sleeper_timeout_seconds: float = 10.0
    sleeper_calls_per_minute: float = Field(default=600, gt=0, le=MAX_ALLOWED_PER_MINUTE)
    """Budget for every Sleeper call this process makes, all users together. Sleeper
    blocks an IP above 1,000 a minute."""
    sleeper_max_wait_seconds: float = Field(default=5.0, ge=0)
    """A Sleeper call that would wait longer than this for its turn fails instead."""
    api_token: SecretStr | None = None
    """If set, every ``/api`` request must send ``Authorization: Bearer <token>``. In
    production the API answers 503 until a token is set: it is never open by default."""
    api_requests_per_minute: int = Field(default=60, ge=1)
    """Per client address, across the ``/api`` routes."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
