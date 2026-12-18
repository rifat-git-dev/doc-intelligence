"""Application settings, loaded from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "DocIntel"
    environment: str = "development"  # development | production | test

    # Storage
    database_url: str = "sqlite:///./data/docintel.db"
    storage_dir: Path = Path("./data/uploads")

    # Security
    api_keys: str = Field(default="", description="Comma-separated list of accepted API keys")
    cors_origins: str = "http://localhost:3000"
    rate_limit_per_minute: int = 240
    max_upload_mb: int = 50
    max_files_per_request: int = 25
    max_request_mb: int = 250  # whole multipart body; bounds temp-disk use before per-file checks run
    max_pdf_pages: int = 3000
    max_image_pixels: int = 80_000_000
    max_spreadsheet_rows: int = 200_000

    # Background processing
    queue_backend: str = "thread"  # thread | celery
    worker_threads: int = 2
    redis_url: str = "redis://localhost:6379/0"

    # OCR
    ocr_min_text_chars: int = 25  # a PDF page with less embedded text than this is OCR'd
    ocr_render_dpi: int = 200

    # LLM extraction
    llm_provider: str = "auto"  # auto | gemini | heuristic
    gemini_api_key: str | None = None  # free key from Google AI Studio
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_requests_per_minute: int = 10  # pacing for the free tier; raise it on a paid project
    llm_max_retries: int = 3
    llm_max_segment_chars: int = 40_000
    llm_concurrency: int = 4
    llm_timeout_seconds: float = 120.0

    # Embeddings / semantic search
    embedding_backend: str = "fastembed"  # fastembed | hash
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384

    # Validation
    amount_abs_tolerance: float = 0.02
    amount_rel_tolerance: float = 0.001

    @field_validator("llm_provider")
    @classmethod
    def _check_provider(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in {"auto", "gemini", "heuristic"}:
            raise ValueError("llm_provider must be auto, gemini or heuristic")
        return v

    @field_validator("queue_backend")
    @classmethod
    def _check_queue(cls, v: str) -> str:
        if v not in {"thread", "celery"}:
            raise ValueError("queue_backend must be 'thread' or 'celery'")
        return v

    @property
    def api_key_set(self) -> set[str]:
        return {k.strip() for k in self.api_keys.split(",") if k.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
