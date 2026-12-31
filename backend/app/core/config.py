"""Application settings, read from environment variables and `backend/.env`."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.db.models import DefenseAction

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # HTTP
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # LLM. Model names have no default on purpose: they must be configured.
    llm_provider: Literal["ollama", "gemini"] = "ollama"
    # Gemini rejects request deadlines below 10 seconds.
    llm_timeout_seconds: float = Field(default=60, ge=10, le=600)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None

    # Chat limits
    max_message_chars: int = Field(default=4000, ge=1, le=100_000)
    history_max_turns: int = Field(default=10, ge=0, le=100)
    history_max_chars: int = Field(default=8000, ge=0, le=1_000_000)

    # MongoDB. The URI can contain a password, so it is never logged.
    mongodb_uri: SecretStr = SecretStr("mongodb://127.0.0.1:27017")
    mongodb_database: str = "prompttrap"
    mongodb_timeout_ms: int = Field(default=3000, ge=100, le=60_000)

    # Attack scenarios for the red-team module
    attack_dataset_path: Path = BACKEND_DIR.parent / "datasets" / "attacks" / "scenarios.json"

    # Benign and unseen scenarios for the evaluation module
    evaluation_dataset_dir: Path = BACKEND_DIR.parent / "datasets" / "evaluation"

    # Defense layer. The chat page stays on the undefended baseline unless this is turned on.
    defense_chat_enabled: bool = False
    defense_medium_action: DefenseAction = "sanitized"
    defense_high_action: DefenseAction = "blocked"

    # ChromaDB. Used by a later phase; see app/services/retrieval.
    retrieval_enabled: bool = False
    chroma_host: str = "127.0.0.1"
    chroma_port: int = Field(default=8001, ge=1, le=65535)
    chroma_collection: str = "campus_knowledge"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("retrieval_enabled")
    @classmethod
    def retrieval_not_available_yet(cls, value: bool) -> bool:
        if value:
            raise ValueError("document retrieval is not implemented yet; set RETRIEVAL_ENABLED=false")
        return value

    @property
    def max_request_bytes(self) -> int:
        """Largest accepted request body.

        One character takes at most 12 bytes in JSON (an escaped surrogate pair),
        so every message within `max_message_chars` fits.
        """
        return self.max_message_chars * 12 + 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
