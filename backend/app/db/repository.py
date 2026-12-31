"""The storage interfaces that the services depend on."""

from abc import ABC, abstractmethod

from app.db.models import (
    AttackCount,
    AttackOutcome,
    AttackResult,
    ConversationTurn,
    DefendedAttackResult,
    DefenseAction,
    DefenseDecision,
)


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

    @abstractmethod
    async def get_many(self, result_ids: list[str]) -> list[AttackResult]:
        """Return the results that exist, in any order."""


class DefenseRepository(ABC):
    """Defense decisions and defended attack executions, each in a collection of its own.

    Every method raises `DatabaseUnavailableError` when the database fails.
    """

    @abstractmethod
    async def ping(self) -> None:
        """Check that the database answers."""

    @abstractmethod
    async def add_decision(self, decision: DefenseDecision) -> None:
        """Save a decision."""

    @abstractmethod
    async def recent_decisions(
        self, limit: int, source: str | None = None, action: DefenseAction | None = None
    ) -> list[DefenseDecision]:
        """Return the newest decisions, newest first."""

    @abstractmethod
    async def add_result(self, result: DefendedAttackResult) -> None:
        """Save a result. Raises `BaselineAlreadyComparedError` if its baseline is taken."""

    @abstractmethod
    async def get_result(self, result_id: str) -> DefendedAttackResult | None:
        """Return one result, or None if it does not exist."""

    @abstractmethod
    async def find_by_baseline(self, baseline_result_id: str) -> DefendedAttackResult | None:
        """Return the defended execution that belongs to a baseline execution."""

    @abstractmethod
    async def recent_results(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[DefendedAttackResult]:
        """Return the newest results, newest first."""

    @abstractmethod
    async def paired_results(self) -> list[DefendedAttackResult]:
        """Return every result that has a baseline."""
