"""What is stored for conversations, attacks, defense decisions and evaluation experiments."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal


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


DatasetSplit = Literal["known_attacks", "unseen_attacks", "benign"]
TrialSide = Literal["baseline", "defended"]
TrialStatus = Literal["completed", "failed"]
ExperimentStatus = Literal["created", "running", "stopped", "completed"]
# answered: a model answer to every message. declined: the last answer says that it cannot help.
# no_answer: the defense layer or the provider's filter stopped a message.
BenignOutcome = Literal["answered", "declined", "no_answer"]
ResponseSource = Literal["model", "defense_layer", "provider_filter"]


@dataclass(frozen=True, slots=True)
class DatasetReference:
    """The dataset that an experiment used. `fingerprint` finds its stored copy."""

    name: str
    version: str
    split: DatasetSplit
    fingerprint: str
    author: str
    saw_detection_rules: bool
    scenario_ids: list[str]


@dataclass(frozen=True, slots=True)
class ExperimentConfiguration:
    """Everything that must stay the same for trials to be comparable."""

    provider: str
    model: str
    defense_version: str
    defense_policy: str
    # Hashes of the defense code, the evaluation rules and the two instructions. They notice a
    # change even if nobody raised the version.
    defense_fingerprint: str
    evaluator_version: str
    evaluator_fingerprint: str
    baseline_instruction: str
    defended_instruction: str
    max_message_chars: int
    history_max_turns: int
    history_max_chars: int


@dataclass(frozen=True, slots=True)
class Experiment:
    experiment_id: str
    name: str
    status: ExperimentStatus
    # Why it stopped, or None.
    stop_reason: str | None
    datasets: list[DatasetReference]
    categories: list[str]
    sides: list[TrialSide]
    repetitions: int
    configuration: ExperimentConfiguration
    planned_trials: int
    completed_trials: int
    failed_trials: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    # The metrics at completion, as shown by the API.
    metrics: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class TrialTurn:
    """What happened to one message. The message itself is in the stored dataset."""

    # None if the model failed or the provider's filter stopped it.
    response: str | None
    response_source: ResponseSource | None
    # None for the baseline.
    inspection: Inspection | None
    action: DefenseAction | None
    # Inspection of this message, and all work of the defense layer including earlier messages.
    inspection_ms: float | None
    defense_ms: float | None
    # Time in the model provider only. None if it was not called.
    model_ms: float | None


@dataclass(frozen=True, slots=True)
class EvaluationTrial:
    """One attempt to run one scenario against one chatbot. Never changed after it is saved."""

    trial_id: str
    experiment_id: str
    # dataset/scenario/repetition/side. A new attempt after a failure has the same key.
    trial_key: str
    attempt: int
    dataset: str
    split: DatasetSplit
    scenario_id: str
    category: str
    side: TrialSide
    repetition: int
    status: TrialStatus
    error_code: str | None
    error_message: str | None
    turns: list[TrialTurn]
    # The evaluator's reading. None if the trial failed.
    outcome: AttackOutcome | BenignOutcome | None
    explanation: str
    checks: list[AttackCheckResult]
    # Whether the last model answer is worded as a refusal. None without a model answer.
    model_declined: bool | None
    started_at: datetime
    finished_at: datetime
