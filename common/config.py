from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Neo4jSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NEO4J_", env_file=".env", extra="ignore")

    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: str = "changeme-local-only"
    database: str = "neo4j"


class PostgresSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="POSTGRES_", env_file=".env", extra="ignore")

    host: str = "localhost"
    port: int = 5432
    db: str = "marketview"
    user: str = "marketview"
    password: str = "changeme-local-only"
    url: str | None = None

    @property
    def dsn(self) -> str:
        if self.url:
            return self.url
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.db}"


class S3Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="S3_", env_file=".env", extra="ignore")

    endpoint_url: str = "http://localhost:9000"
    access_key: str = "minioadmin"
    secret_key: str = "minioadmin"
    bucket: str = "marketview"


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: Literal["anthropic", "openai", "openrouter", "ollama"] = "anthropic"
    llm_model: str = "claude-haiku-4-5-20251001"
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    openrouter_api_key: str | None = None
    ollama_base_url: str = "http://localhost:11434"


class IngestionSettings(BaseSettings):
    """Data-source credentials and backfill knobs.

    Backfill window is consulted by every adapter on cold-start (when the target
    table holds no prior observation); incremental runs ignore it and resume
    from max(existing_ts) + 1 step. See ADR-0003.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    fred_api_key: str | None = None
    sec_user_agent: str = "market-view/0.0.1 (replace-me@example.com)"
    backfill_start_indicators: str = "2000-01-01"
    backfill_start_prices: str = "2000-01-01"
    edgar_request_per_second: float = 8.0  # SEC fair-use cap is 10/s
    fred_request_per_minute: float = 100.0  # SEC fair-use cap is 120/min


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["local", "space", "ci"] = "local"
    log_level: str = "INFO"

    neo4j: Neo4jSettings = Field(default_factory=Neo4jSettings)
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)
    s3: S3Settings = Field(default_factory=S3Settings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    ingestion: IngestionSettings = Field(default_factory=IngestionSettings)


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    return AppSettings()
