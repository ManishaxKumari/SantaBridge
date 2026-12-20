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
    storage_backend: str = "memory"
    aws_region: str = "ap-south-1"
    dynamodb_endpoint_url: str | None = None
    dynamodb_table_name: str = "SantaBridgeCore"
    dynamodb_private_table_name: str = "SantaBridgePrivate"
    deadline_function_arn: str | None = None
    scheduler_target_role_arn: str | None = None
    cognito_user_pool_id: str | None = None
    cognito_app_client_id: str | None = None
    # Browser origins allowed to call the API (the Amplify site in production).
    cors_allowed_origins: tuple[str, ...] = ()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once from environment variables, with local defaults."""
    return Settings(
        app_name=os.getenv("APP_NAME", "SantaBridge API"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        environment=os.getenv("APP_ENV", "development"),
        debug=_env_bool("APP_DEBUG", False),
        dev_organizer_id=os.getenv("APP_DEV_ORGANIZER_ID", "local-organizer"),
        storage_backend=os.getenv("STORAGE_BACKEND", "memory").strip().lower(),
        aws_region=os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-south-1")),
        dynamodb_endpoint_url=os.getenv("DYNAMODB_ENDPOINT_URL") or None,
        dynamodb_table_name=os.getenv("DYNAMODB_TABLE_NAME", "SantaBridgeCore"),
        dynamodb_private_table_name=os.getenv("DYNAMODB_PRIVATE_TABLE_NAME", "SantaBridgePrivate"),
        deadline_function_arn=os.getenv("DEADLINE_FUNCTION_ARN") or None,
        scheduler_target_role_arn=os.getenv("SCHEDULER_TARGET_ROLE_ARN") or None,
        cognito_user_pool_id=os.getenv("COGNITO_USER_POOL_ID") or None,
        cognito_app_client_id=os.getenv("COGNITO_APP_CLIENT_ID") or None,
        cors_allowed_origins=tuple(
            origin.strip().rstrip("/")
            for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
            if origin.strip()
        ),
    )
