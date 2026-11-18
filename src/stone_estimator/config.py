"""Application settings, loaded from environment variables and an optional .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from stone_estimator.sql_ident import require_ident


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
    # SQLite for local/dev. On Postgres this is the non-owner app role, never a superuser.
    database_url: str = "sqlite:///./stone_estimator.db"
    # Owner URL for Alembic when the app URL cannot create roles or policies. Empty uses
    # database_url (SQLite, and a Postgres superuser used only to migrate).
    migration_database_url: str | None = None
    # Login role the migration grants, and the only role the app may use on Postgres.
    app_db_role: str = "stone_estimator_app"
    # Optional bootstrap key. When set, a matching X-API-Key is accepted and only its
    # hash is stored. Empty disables it. Never commit a value.
    api_key: str | None = None
    # TODO: LLM provider settings and storage bucket once those layers exist.

    @field_validator("migration_database_url", "api_key", mode="before")
    @classmethod
    def _blank_optional(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value

    @field_validator("app_db_role", mode="before")
    @classmethod
    def _app_role(cls, value: object) -> str:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "stone_estimator_app"
        return require_ident(str(value))


@lru_cache
def get_settings() -> Settings:
    return Settings()
