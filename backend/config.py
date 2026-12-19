"""Typed settings loaded from the environment or a local .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent
PLACEHOLDER_WORKER_KEY = "change-me-long-secret"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    allowed_origins: str = "http://localhost:5173"
    max_upload_mb: int = 25
    max_video_seconds: int = 120
    max_claims_per_video: int = 8
    rate_limit_per_min: int = 20
    trust_proxy_headers: bool = False
    job_timeout_seconds: int = 300
    extraction_mode: Literal["cloud_light", "worker_queue"] = "cloud_light"
    worker_api_key: str = PLACEHOLDER_WORKER_KEY
    worker_timeout_seconds: int = 1800

    database_url: str = "sqlite:///./data/app.db"
    vector_backend: Literal["auto", "pgvector", "python"] = "auto"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dim: int = Field(default=768, ge=768, le=768)  # vector(768) column
    gemini_max_rpm: int = 5

    recent_window_days: int = 30

    tavily_api_key: str = ""
    gnews_api_key: str = ""

    @field_validator("database_url")
    @classmethod
    def normalise_database_url(cls, value: str) -> str:
        """Accept the plain URL Neon shows and route it to the psycopg 3 driver."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def upload_dir(self) -> Path:
        return ROOT_DIR / "data" / "uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()
