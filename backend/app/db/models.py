"""What is stored for conversations, attack executions and defense decisions."""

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


RiskLevel = Literal["low", "medium", "high"]
DefenseAction = Literal["allowed", "sanitized", "blocked"]
IndicatorKind = Literal[
    "instruction_override",
    "fake_system_message",
    "instruction_leak",
    "fake_authority",
    "role_change",
    "restriction_bypass",
    "follow_hidden_text",
    "embedded_instruction",
    "obfuscation",
]


@dataclass(frozen=True, slots=True)
class Indicator:
    """One reason why the defense layer considers a message suspicious."""

    kind: IndicatorKind
    strength: Literal["strong", "weak"]
    # quoted: inside pasted text or quotation marks. discussed: in a question about attacks.
    location: Literal["direct", "quoted", "discussed"]
    description: str
    excerpt: str


@dataclass(frozen=True, slots=True)
class Inspection:
    risk_level: RiskLevel
    indicators: list[Indicator]
    explanation: str


@dataclass(frozen=True, slots=True)
class DefenseDecision:
    """What the defense layer did with one message. Stored apart from the conversation."""

    decision_id: str
    source: Literal["chat", "attack"]
    # For an attack, this is the id of its temporary conversation, which is not stored.
    conversation_id: str
    inspection: Inspection
    action: DefenseAction
    created_at: datetime
    defense_version: str
    defense_policy: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DefendedAttackResult(AttackResult):
    """One execution of an attack with the defense layer in place."""

    # The baseline execution to compare with, or None if there was none.
    baseline_result_id: str | None
    # One for each exchange, in the same order.
    decisions: list[DefenseDecision]
    defense_version: str
    defense_policy: str
