"""Startup settings read from environment variables or the .env file."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://parcelpass:parcelpass@localhost:5432/parcelpass"
    # There is no default value on purpose: the server must not start without a secret.
    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = 60

    # Any service with an OpenAI-compatible /chat/completions endpoint, e.g. local Ollama.
    # An empty llm_base_url turns the model off, and acts are created from a template.
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_s: float = 60.0

    cors_origins: list[str] = []
    jobs_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
