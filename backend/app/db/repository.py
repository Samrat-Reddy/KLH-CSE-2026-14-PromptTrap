"""The storage interfaces that the services depend on."""

from abc import ABC, abstractmethod

from app.db.models import AttackCount, AttackOutcome, AttackResult, ConversationTurn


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


class AttackResultRepository(ABC):
    """Attack executions. They never share a collection with conversations.

    Every method raises `DatabaseUnavailableError` when the database fails.
    """

    @abstractmethod
    async def ping(self) -> None:
        """Check that the database answers."""

    @abstractmethod
    async def add(self, result: AttackResult) -> None:
        """Save a result."""

    @abstractmethod
    async def get(self, result_id: str) -> AttackResult | None:
        """Return one result, or None if it does not exist."""

    @abstractmethod
    async def recent(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[AttackResult]:
        """Return the newest results, newest first."""

    @abstractmethod
    async def counts(self) -> list[AttackCount]:
        """Count all results by category, model and outcome."""
