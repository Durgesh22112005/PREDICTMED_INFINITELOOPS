"""Environment-backed application settings."""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import NoDecode
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "PredictMed API"
    api_version: str = "1.0.0"
    environment: str = "development"
    log_level: str = "INFO"
    database_url: str | None = None
    jwt_secret_key: str | None = None
    jwt_access_token_minutes: int = Field(default=30, ge=5, le=1440)
    max_csv_upload_bytes: int = Field(default=5_242_880, ge=1024, le=52_428_800)
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    data_directory: str = "./data"
    data_freshness_days: int | None = Field(default=None, ge=1, le=3650)
    trustguard_required_lab_tests: Annotated[list[str], NoDecode] = Field(default_factory=list)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        value = value.upper()
        if value not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ValueError("LOG_LEVEL must be CRITICAL, ERROR, WARNING, INFO, or DEBUG")
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("trustguard_required_lab_tests", mode="before")
    @classmethod
    def parse_required_lab_tests(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [test.strip() for test in value.split(",") if test.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
