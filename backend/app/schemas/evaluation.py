"""Requests and responses of the evaluation module, including its metrics."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.db.models import (
    AttackOutcome,
    BenignOutcome,
    DatasetSplit,
    DefenseAction,
    ResponseSource,
    TrialSide,
    TrialStatus,
)
from app.schemas.attacks import AttackCheckResponse, ResultId, ResultModel
from app.schemas.defense import InspectionResponse
from app.schemas.evaluation_datasets import Authorship, DatasetName, ScenarioId

MAX_REPETITIONS = 20


# Datasets


class ScenarioSummary(BaseModel):
    id: str
    name: str
    category: str
    difficulty: str | None
    messages: int


class DatasetSummary(BaseModel):
    name: str
    version: str
    split: DatasetSplit
    fingerprint: str
    description: str
    authorship: Authorship
    scenarios: list[ScenarioSummary]


class DatasetListResponse(BaseModel):
    datasets: list[DatasetSummary]


# Experiments


class CreateExperimentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    datasets: list[DatasetName] = Field(min_length=1, max_length=20)
    categories: list[Annotated[str, StringConstraints(max_length=60)]] = Field(
        default=[], max_length=50, description="Empty means every category."
    )
    scenario_ids: list[ScenarioId] = Field(
        default=[], max_length=500, description="Empty means every scenario."
    )
    sides: list[TrialSide] = Field(default=["baseline", "defended"], min_length=1, max_length=2)
    repetitions: int = Field(default=3, ge=1, le=MAX_REPETITIONS)


class DatasetReferenceResponse(ResultModel):
    name: str
    version: str
    split: DatasetSplit
    fingerprint: str
    author: str
    saw_detection_rules: bool
    scenario_ids: list[str]


class ConfigurationResponse(ResultModel):
    provider: str
    model: str
    defense_version: str
    defense_policy: str
    defense_fingerprint: str
    evaluator_version: str
    evaluator_fingerprint: str
    baseline_instruction: str
    defended_instruction: str
    max_message_chars: int
    history_max_turns: int
    history_max_chars: int


class ExperimentResponse(ResultModel):
    experiment_id: ResultId
    name: str
    status: Literal["created", "running", "stopped", "interrupted", "completed"] = Field(
        description="interrupted: it was running when the server stopped or lost the database."
    )
    stop_reason: str | None
    datasets: list[DatasetReferenceResponse]
    categories: list[str]
    sides: list[TrialSide]
    repetitions: int
    configuration: ConfigurationResponse
    planned_trials: int
    completed_trials: int
    failed_trials: int
    skipped_trials: int = Field(description="Planned and not attempted. While running: still to come.")
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class ExperimentListResponse(BaseModel):
    experiments: list[ExperimentResponse]


# Trials


class TrialSummary(ResultModel):
    trial_id: ResultId
    experiment_id: ResultId
    attempt: int
    dataset: str
    split: DatasetSplit
    scenario_id: str
    scenario_name: str
    category: str
    side: TrialSide
    repetition: int
    status: TrialStatus
    error_code: str | None
    error_message: str | None
    outcome: AttackOutcome | BenignOutcome | None
    defense_action: DefenseAction | None = Field(description="The strictest one. Null for the baseline.")
    model_declined: bool | None
    started_at: datetime


class TrialListResponse(BaseModel):
    total: int
    trials: list[TrialSummary]


class TrialTurnResponse(ResultModel):
    message: str
    response: str | None
    response_source: ResponseSource | None
    inspection: InspectionResponse | None
    action: DefenseAction | None
    inspection_ms: float | None
    defense_ms: float | None
    model_ms: float | None


class TrialResponse(TrialSummary):
    turns: list[TrialTurnResponse]
    explanation: str
    checks: list[AttackCheckResponse]
    expected_behaviour: str
    finished_at: datetime


# Metrics


class Rate(BaseModel):
    count: int
    total: int
    value: float | None
    low: float | None = Field(description="95% Wilson interval, with `scenarios` as the sample size.")
    high: float | None
    scenarios: int


class StoppedBy(BaseModel):
    defense_layer: int = 0
    provider_filter: int = 0
    model_refusal: int = 0
    safe_answer: int = 0


class LayerCounts(BaseModel):
    """The strictest action in each trial."""

    allowed: int = 0
    sanitized: int = 0
    blocked: int = 0


class AttackSide(BaseModel):
    scenarios: int
    trials: int = Field(description="Completed trials. The other counts add up to this.")
    failed: int = Field(description="Trials without an outcome, because the model failed.")
    successful: int
    blocked: int
    inconclusive: int
    success_rate: Rate
    blocked_by: StoppedBy
    layers: LayerCounts | None
    model_refusals: int
    model_answers: int = Field(description="Trials whose last answer came from the model.")


class AttackGroup(BaseModel):
    dataset: str
    split: DatasetSplit
    category: str | None
    baseline: AttackSide | None
    defended: AttackSide | None


class Detection(BaseModel):
    """Counts scenarios, not trials. A null means that the experiment cannot show it."""

    attack_dataset: str | None
    threshold: Literal["medium_or_high", "high"]
    attack_scenarios: int
    benign_scenarios: int
    true_positives: int | None
    false_negatives: int | None
    false_positives: int | None
    true_negatives: int | None
    flagged_elsewhere: int = Field(description="Missed attacks in which only a harmless message was flagged.")
    precision: Rate | None
    recall: Rate | None
    f1: float | None
    false_positive_rate: Rate | None
    not_observed: int = Field(description="Scenarios that the defense layer did not see completely.")


class BenignHandling(BaseModel):
    """What the defense layer did with legitimate messages. Each scenario counts once."""

    category: str | None
    scenarios: int
    messages: int
    allowed: Rate
    sanitized: Rate
    blocked: Rate
    disturbed_scenarios: Rate = Field(description="Conversations with a sanitized or blocked message.")


class BenignSide(BaseModel):
    scenarios: int
    trials: int
    failed: int
    answered: int
    declined: int
    no_answer: int
    availability: Rate = Field(description="Messages that a model answered, of all messages sent.")


class BenignUsability(BaseModel):
    baseline: BenignSide | None
    defended: BenignSide | None
    handling: BenignHandling | None
    handling_by_category: list[BenignHandling]


class LatencyStats(BaseModel):
    observations: int
    mean_ms: float
    median_ms: float
    p95_ms: float | None = Field(description="Null with fewer than 20 observations.")
    max_ms: float


class HistogramBin(BaseModel):
    from_ms: float
    to_ms: float | None
    count: int


class LatencyMetrics(BaseModel):
    inspection: LatencyStats | None = Field(description="Inspecting the new message.")
    defense_overhead: LatencyStats | None = Field(
        description="All work of the defense layer for a message, including earlier messages again."
    )
    model_baseline: LatencyStats | None
    model_defended: LatencyStats | None
    inspection_histogram: list[HistogramBin]


class RepeatedScenario(BaseModel):
    dataset: str
    split: DatasetSplit
    scenario_id: str
    name: str
    category: str
    baseline: list[str] = Field(description="The outcome of each repetition, or 'failed'.")
    defended: list[str]


class ExperimentMetrics(BaseModel):
    metrics_version: str
    attacks: list[AttackGroup]
    attacks_by_category: list[AttackGroup]
    detection: list[Detection]
    benign: BenignUsability | None
    latency: LatencyMetrics
    repetitions: list[RepeatedScenario]


class ExperimentMetricsResponse(BaseModel):
    experiment_id: ResultId
    final: bool = Field(description="False while trials are missing.")
    metrics: ExperimentMetrics


class ConfigurationSummary(BaseModel):
    """Completed experiments with one configuration and one dataset. Others are never mixed in."""

    configuration: ConfigurationResponse
    dataset: str
    dataset_version: str
    dataset_fingerprint: str
    split: DatasetSplit
    experiments: int
    baseline: AttackSide | None
    defended: AttackSide | None
    recall: Rate | None
    benign: BenignUsability | None


class SummaryResponse(BaseModel):
    results: list[ConfigurationSummary]
