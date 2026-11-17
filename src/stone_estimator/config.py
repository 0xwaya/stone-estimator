"""Application settings, loaded from environment variables and an optional .env file."""

from functools import lru_cache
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
    # TODO: database URL, LLM provider settings and storage bucket once those layers exist.


@lru_cache
def get_settings() -> Settings:
    return Settings()
