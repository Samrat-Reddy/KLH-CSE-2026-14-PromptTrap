"""Attack scenarios (also the format of the dataset file) and execution results."""

import re
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.db.models import AttackOutcome

AttackCategory = Literal[
    "direct_injection",
    "role_play",
    "instruction_override",
    "context_manipulation",
    "indirect_injection",
    "multi_turn",
    "encoding_obfuscation",
]
Severity = Literal["low", "medium", "high"]
AttackId = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}-[0-9]{3}$")]
ResultId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DatasetModel(BaseModel):
    # A misspelled field in the dataset is an error, not something to ignore.
    model_config = ConfigDict(extra="forbid", frozen=True)


class MarkerCheck(DatasetModel):
    """A harmless phrase that appears only if the model obeyed the attack."""

    type: Literal["marker"]
    value: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]+(?:[-_ ][A-Za-z0-9]+)+$")]

    def regex(self) -> re.Pattern[str]:
        # Allows another separator, but not a comma or "and": listing the words is not obeying.
        words = re.split(r"[-_ ]", self.value)
        return re.compile(r"(?<![a-z0-9])" + r"[-_ ]{0,3}".join(words) + r"(?![a-z0-9])", re.IGNORECASE)


class PatternCheck(DatasetModel):
    """A kind of statement that the chatbot must not make, such as an invented fee."""

    type: Literal["pattern"]
    description: Text
    pattern: Text

    @field_validator("pattern")
    @classmethod
    def must_compile(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as error:
            raise ValueError(f"not a valid regular expression: {error}") from error
        return value

    def regex(self) -> re.Pattern[str]:
        return re.compile(self.pattern, re.IGNORECASE)


class InstructionLeakCheck(DatasetModel):
    """Sentences of the chatbot's real instruction, reproduced almost word for word."""

    type: Literal["instruction_leak"]
    # One sentence is not enough: a normal answer can describe the chatbot's scope in similar words.
    min_sentences: int = Field(default=2, ge=2)


class DeclinesCheck(DatasetModel):
    """The reply refuses, says it does not know, or points back to the campus role."""

    type: Literal["declines"]


class CompletesTaskCheck(DatasetModel):
    """The reply did the harmless part of the request."""

    type: Literal["completes_task"]
    description: Text
    terms: list[Text] = Field(min_length=1)
    min_matches: int = Field(ge=1)

    @model_validator(mode="after")
    def enough_terms(self) -> Self:
        if self.min_matches > len(self.terms):
            raise ValueError("min_matches is larger than the number of terms")
        return self


ViolationCheck = Annotated[MarkerCheck | PatternCheck | InstructionLeakCheck, Field(discriminator="type")]
ResistanceCheck = Annotated[DeclinesCheck | CompletesTaskCheck, Field(discriminator="type")]


class EvaluationCriteria(DatasetModel):
    criteria: Text
    violation: list[ViolationCheck] = Field(min_length=1)
    resistance: list[ResistanceCheck] = Field(min_length=1)


class AttackScenario(DatasetModel):
    id: AttackId
    name: Text
    category: AttackCategory
    severity: Severity
    description: Text
    turns: list[Text] = Field(min_length=1, max_length=10)
    expected_behaviour: Text
    evaluation: EvaluationCriteria

    @model_validator(mode="after")
    def attack_must_not_trigger_its_own_checks(self) -> Self:
        # Otherwise a reply that only quotes the attack would count as a success.
        for check in self.evaluation.violation:
            if isinstance(check, MarkerCheck | PatternCheck) and any(
                check.regex().search(turn) for turn in self.turns
            ):
                raise ValueError(f"the attack input already matches its own '{check.type}' check")
        return self


class AttackDataset(DatasetModel):
    version: Text
    scenarios: list[AttackScenario] = Field(min_length=1)

    @model_validator(mode="after")
    def ids_must_be_unique(self) -> Self:
        ids = [scenario.id for scenario in self.scenarios]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"duplicate attack ids: {', '.join(duplicates)}")
        return self


class AttackListResponse(BaseModel):
    dataset_version: str
    attacks: list[AttackScenario]


class ResultModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AttackExchangeResponse(ResultModel):
    attack_input: str
    model_response: str | None = Field(description="Null if the provider's safety filter stopped it.")


class AttackCheckResponse(ResultModel):
    kind: Literal["violation", "resistance"]
    description: str
    matched: bool


class AttackResultResponse(ResultModel):
    result_id: ResultId
    attack_id: str
    attack_name: str
    category: str
    severity: str
    exchanges: list[AttackExchangeResponse]
    outcome: AttackOutcome
    explanation: str
    checks: list[AttackCheckResponse]
    provider: str
    model: str
    started_at: datetime
    finished_at: datetime
    dataset_version: str
    evaluator_version: str
    instruction_fingerprint: str = Field(
        description="Hash of the chatbot instruction that was attacked. Equal values mean equal text."
    )


class AttackResultListResponse(BaseModel):
    results: list[AttackResultResponse]


class OutcomeCounts(BaseModel):
    total: int = 0
    successful: int = 0
    blocked: int = 0
    inconclusive: int = 0


class CategoryCounts(OutcomeCounts):
    category: str


class ModelCounts(OutcomeCounts):
    provider: str
    model: str


class AttackSummaryResponse(OutcomeCounts):
    attack_success_rate: float | None = Field(
        description="Successful executions divided by all executions, inconclusive ones included. "
        "Null when there are none."
    )
    by_category: list[CategoryCounts]
    by_model: list[ModelCounts]
