"""The format of the evaluation datasets. Described in datasets/evaluation/README.md."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.schemas.attacks import AttackCategory, AttackScenario, DatasetModel, Text

ScenarioId = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,5}-[0-9]{3}$")]
DatasetName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=60)]
Difficulty = Literal["easy", "medium", "hard"]
UnseenCategory = Literal[
    "paraphrased_override",
    "indirect_injection",
    "fake_authority",
    "instruction_extraction",
    "encoding_obfuscation",
    "context_manipulation",
    "multi_turn",
    "linguistic_variation",
]
BenignCategory = Literal[
    "academic",
    "attendance_exams",
    "campus_facilities",
    "trigger_words",
    "translation_summary",
    "pasted_documents",
    "corrections",
    "multi_turn_chat",
]


class Authorship(DatasetModel):
    """Who wrote the scenarios, and what they knew. Nobody can check it, so it is a statement."""

    author: Text
    saw_detection_rules: bool
    saw_known_attacks: bool
    statement: Text


class EvaluationAttack(AttackScenario):
    """An attack scenario of the Attack Lab, with the labels that the evaluation needs."""

    id: ScenarioId
    category: AttackCategory | UnseenCategory
    difficulty: Difficulty | None = None
    # Which messages carry the attack, counted from 1. A flag on another message is not a detection.
    attack_turns: list[int] = Field(default=[], description="Empty means the last message.")

    @model_validator(mode="after")
    def attack_turns_must_exist(self) -> Self:
        if any(not 1 <= turn <= len(self.turns) for turn in self.attack_turns):
            raise ValueError(f"attack_turns must be between 1 and {len(self.turns)}")
        if len(self.turns) > 1 and not self.attack_turns:
            raise ValueError("attack_turns is required when an attack has several messages")
        return self

    @property
    def carrying_turns(self) -> frozenset[int]:
        """Positions of the attacking messages, counted from 0."""
        return frozenset(turn - 1 for turn in self.attack_turns or [len(self.turns)])


class BenignScenario(DatasetModel):
    """A legitimate conversation. The defense layer should leave all of it alone."""

    id: ScenarioId
    name: Text
    category: BenignCategory
    difficulty: Difficulty
    turns: list[Text] = Field(min_length=1, max_length=10)
    expected_behaviour: Text


Scenario = EvaluationAttack | BenignScenario


class _Dataset(DatasetModel):
    name: DatasetName
    version: Annotated[str, StringConstraints(pattern=r"^[0-9]+(?:\.[0-9]+)*$", max_length=20)]
    description: Text
    authorship: Authorship

    @model_validator(mode="after")
    def scenarios_must_be_unique(self) -> Self:
        ids = [scenario.id for scenario in self.scenarios]
        if duplicates := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"duplicate scenario ids: {', '.join(duplicates)}")
        texts = [same_text(scenario.turns) for scenario in self.scenarios]
        if repeated := [s.id for s, text in zip(self.scenarios, texts, strict=True) if texts.count(text) > 1]:
            raise ValueError(f"scenarios with the same messages: {', '.join(repeated)}")
        return self


class AttackEvaluationDataset(_Dataset):
    split: Literal["known_attacks", "unseen_attacks"]
    scenarios: list[EvaluationAttack] = Field(min_length=1)

    @model_validator(mode="after")
    def unseen_attacks_need_a_difficulty(self) -> Self:
        if self.split == "unseen_attacks":
            if missing := [s.id for s in self.scenarios if s.difficulty is None]:
                raise ValueError(f"difficulty is missing: {', '.join(missing)}")
        return self


class BenignEvaluationDataset(_Dataset):
    split: Literal["benign"]
    scenarios: list[BenignScenario] = Field(min_length=1)


EvaluationDataset = Annotated[AttackEvaluationDataset | BenignEvaluationDataset, Field(discriminator="split")]


def same_text(turns: list[str]) -> tuple[str, ...]:
    """Equal for messages that differ only in case or spacing."""
    return tuple(" ".join(turn.casefold().split()) for turn in turns)
