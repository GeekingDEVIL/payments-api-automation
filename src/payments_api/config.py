from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Suite configuration. Environment variables win over .env; config/*.env files are used by compose."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    api_base_url: str = "http://localhost:8000"
    api_admin_key: str = "admin-dev-key-change-me"
    api_timeout_seconds: float = 10.0
    api_trust_env: bool = False  # ignore HTTP(S)_PROXY for a local sandbox

    webhook_public_host: str = "localhost"
    webhook_wait_seconds: float = 15.0

    slo_p95_ms: int = 500
    slo_samples: int = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()
