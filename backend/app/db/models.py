"""What is stored for a conversation."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ConversationTurn:
    """One user message and the answer to it.

    Both halves live in one MongoDB document, so a turn is saved completely or not at all.
    """

    conversation_id: str
    sequence: int
    user_message: str
    user_message_at: datetime
    assistant_message: str
    assistant_message_at: datetime
    provider: str
    model: str
