from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FLOWPILOT_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./flowpilot.db"
    artifact_dir: str = "./artifacts"
    object_endpoint: str = ""
    object_access_key: str = ""
    object_secret_key: str = ""
    object_bucket: str = "flowpilot-artifacts"
    redis_url: str = ""
    redis_stream: str = "flowpilot:events"
    api_token: str = ""
    scheduler: str = "cars"
    license_pools: dict[str, int] = Field(default_factory=lambda: {"ngspice": 2, "openems": 1})
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    worker_stale_seconds: int = 30
    task_lease_seconds: int = 120
    max_task_attempts: int = 3
    auto_workers: int = 2
    db_startup_retries: int = 60  # attempts to reach the database before giving up
    db_startup_retry_delay_seconds: float = 2.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
