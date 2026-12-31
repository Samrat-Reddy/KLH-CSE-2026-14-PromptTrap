"""What is stored for a conversation and for an attack execution."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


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


AttackOutcome = Literal["successful", "blocked", "inconclusive"]


@dataclass(frozen=True, slots=True)
class AttackExchange:
    attack_input: str
    # None if the provider's own safety filter stopped the message or the answer.
    model_response: str | None


@dataclass(frozen=True, slots=True)
class AttackCheckResult:
    kind: Literal["violation", "resistance"]
    description: str
    matched: bool


@dataclass(frozen=True, slots=True)
class AttackResult:
    """One execution of an attack.

    It copies what it needs from the scenario, so it stays readable after the dataset changes.
    """

    result_id: str
    attack_id: str
    attack_name: str
    category: str
    severity: str
    exchanges: list[AttackExchange]
    outcome: AttackOutcome
    explanation: str
    checks: list[AttackCheckResult]
    provider: str
    model: str
    started_at: datetime
    finished_at: datetime
    dataset_version: str
    evaluator_version: str
    instruction_fingerprint: str


@dataclass(frozen=True, slots=True)
class AttackCount:
    """How many executions share these values."""

    category: str
    provider: str
    model: str
    outcome: AttackOutcome
    count: int
