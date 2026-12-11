"""Settings loaded from environment variables / the project's .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    pghost: str = "localhost"
    pgport: int = 5432
    pguser: str = "postgres"
    pgpassword: SecretStr = SecretStr("")
    pgdatabase: str = "delhi_aqi"

    firms_map_key: SecretStr = SecretStr("")
    openaq_api_key: SecretStr = SecretStr("")

    def database_url(self, database: str | None = None) -> str:
        """SQLAlchemy URL (psycopg3 driver). Never log the return value."""
        from sqlalchemy import URL

        return URL.create(
            "postgresql+psycopg",
            username=self.pguser,
            password=self.pgpassword.get_secret_value() or None,
            host=self.pghost,
            port=self.pgport,
            database=database or self.pgdatabase,
        ).render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
