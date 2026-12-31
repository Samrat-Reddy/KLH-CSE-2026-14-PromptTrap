"""The storage interface that the chatbot service depends on."""

from abc import ABC, abstractmethod

from app.db.models import ConversationTurn


class ConversationRepository(ABC):
    """Every method raises `DatabaseUnavailableError` when the database fails."""

    @abstractmethod
    async def ping(self) -> None:
        """Check that the database answers."""

    @abstractmethod
    async def recent_turns(self, conversation_id: str, limit: int) -> list[ConversationTurn]:
        """Return the newest turns, oldest first. Empty if the conversation does not exist."""

    @abstractmethod
    async def add_turn(self, turn: ConversationTurn) -> None:
        """Save a turn. Raises `ConversationConflictError` if its sequence is taken."""
