from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str


class LLMStatus(BaseModel):
    provider: str
    model: str | None
    state: Literal["ready", "not_configured", "unavailable"]
    detail: str | None


class StatusResponse(BaseModel):
    """What the frontend needs to know about the server. Contains no secrets."""

    llm: LLMStatus
    database: Literal["ready", "unavailable"]
    retrieval: Literal["disabled"]
    max_message_chars: int
