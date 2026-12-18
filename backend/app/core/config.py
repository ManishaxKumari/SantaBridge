"""Small environment-backed settings for the local API foundation."""

import os
from dataclasses import dataclass
from functools import lru_cache


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "SantaBridge API"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False
    dev_organizer_id: str = "local-organizer"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once from environment variables, with local defaults."""
    return Settings(
        app_name=os.getenv("APP_NAME", "SantaBridge API"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        environment=os.getenv("APP_ENV", "development"),
        debug=_env_bool("APP_DEBUG", False),
        dev_organizer_id=os.getenv("APP_DEV_ORGANIZER_ID", "local-organizer"),
    )
