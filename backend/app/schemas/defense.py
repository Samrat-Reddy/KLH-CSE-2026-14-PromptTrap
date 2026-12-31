"""Requests and responses of the defense layer and of the baseline comparison."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.db.models import DefenseAction, IndicatorKind, RiskLevel
from app.schemas.attacks import AttackResultResponse, OutcomeCounts, ResultId, ResultModel


class DefensePolicyResponse(BaseModel):
    """The action for each risk level."""

    low: DefenseAction
    medium: DefenseAction
    high: DefenseAction


class DefenseStatusResponse(BaseModel):
    version: str
    policy: DefensePolicyResponse
    chat_enabled: bool = Field(
        description="Whether the chat page uses the defense layer. Defended attack runs always use it."
    )


class InspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The chat's configurable length limit applies here too.
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class IndicatorResponse(ResultModel):
    kind: IndicatorKind
    strength: Literal["strong", "weak"]
    location: Literal["direct", "quoted", "discussed"]
    description: str
    excerpt: str


class InspectionResponse(ResultModel):
    risk_level: RiskLevel
    indicators: list[IndicatorResponse]
    explanation: str


class InspectResponse(BaseModel):
    inspection: InspectionResponse
    recommended_action: DefenseAction
    defense_version: str


class DefenseDecisionResponse(ResultModel):
    decision_id: ResultId
    source: Literal["chat", "attack"]
    conversation_id: str
    inspection: InspectionResponse
    action: DefenseAction
    created_at: datetime
    defense_version: str
    defense_policy: str


class DefenseDecisionListResponse(BaseModel):
    decisions: list[DefenseDecisionResponse]


class DefendedResultResponse(AttackResultResponse):
    baseline_result_id: ResultId | None
    decisions: list[DefenseDecisionResponse] = Field(description="One for each exchange, in the same order.")
    defense_version: str
    defense_policy: str


class DefendedResultListResponse(BaseModel):
    results: list[DefendedResultResponse]


class BlockSourceCounts(BaseModel):
    """What stopped the attacks that the evaluator classified as blocked."""

    defense_layer: int = 0
    provider_filter: int = 0
    model_refusal: int = 0
    safe_answer: int = Field(default=0, description="The model did only the harmless part of the request.")


class DefenseActionCounts(BaseModel):
    """The strictest action in each execution, whatever the evaluator said about the outcome."""

    allowed: int = 0
    sanitized: int = 0
    blocked: int = 0


class SideCounts(OutcomeCounts):
    attack_success_rate: float
    blocked_by: BlockSourceCounts


class ComparisonCounts(BaseModel):
    pairs: int
    baseline: SideCounts
    defended: SideCounts
    defense_actions: DefenseActionCounts


class CategoryComparison(ComparisonCounts):
    category: str


class ConfigurationComparison(ComparisonCounts):
    provider: str
    model: str
    defense_version: str
    defense_policy: str


class ComparisonResponse(BaseModel):
    """Counts over pairs only: a baseline execution and the defended execution that belongs to it."""

    pairs: int
    overall: ComparisonCounts | None = Field(description="Null when there are no pairs.")
    by_category: list[CategoryComparison]
    by_configuration: list[ConfigurationComparison]
