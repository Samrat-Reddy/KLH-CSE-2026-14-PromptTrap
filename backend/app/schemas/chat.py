from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ConversationId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class ChatRequest(BaseModel):
    # Unknown fields are rejected, so a client cannot try to send its own history,
    # system instruction or model.
    model_config = ConfigDict(extra="forbid")

    # The upper limit is configurable, so the chatbot service enforces it.
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    conversation_id: ConversationId | None = Field(
        default=None, description="Leave out to start a new conversation."
    )


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class ChatResponse(BaseModel):
    conversation_id: ConversationId
    message: ChatMessage
    provider: str
    model: str


class ConversationResponse(BaseModel):
    conversation_id: ConversationId
    messages: list[ChatMessage]
