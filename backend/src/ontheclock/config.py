"""Runtime settings, read from environment variables prefixed ``ONTHECLOCK_``.

Railway (and Docker) inject configuration as environment variables, so this is the one
place the app reads them. Example: ``ONTHECLOCK_LOG_LEVEL=DEBUG``.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONTHECLOCK_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    sleeper_base_url: str = "https://api.sleeper.app/v1"
    sleeper_timeout_seconds: float = 10.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
