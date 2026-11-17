"""Application settings, loaded from environment variables and an optional .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="STONE_ESTIMATOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Stone Estimator"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    # Directory holding tax rates and per-tenant data (tenants/<id>/pricebook.yaml, branding.yaml).
    # Real tenants' branding lives outside the repo; point this at that directory in production.
    data_dir: Path = Path("data")
    # SQLite for local/dev; a postgresql+psycopg:// URL in production.
    database_url: str = "sqlite:///./stone_estimator.db"
    # TODO: LLM provider settings and storage bucket once those layers exist.


@lru_cache
def get_settings() -> Settings:
    return Settings()
