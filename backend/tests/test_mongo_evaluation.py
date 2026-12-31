from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from app.core.errors import DatabaseUnavailableError, TrialConflictError
from app.db.models import (
    AttackCheckResult,
    DatasetReference,
    EvaluationTrial,
    Experiment,
    ExperimentConfiguration,
    Indicator,
    Inspection,
    TrialTurn,
)
from app.db.mongo import MongoEvaluationRepository
from tests.doubles import FakeCollection
from tests.test_mongo_repository import collection  # noqa: F401 (the fake and the real collection)

pytestmark = pytest.mark.anyio

START = datetime(2026, 1, 1, tzinfo=UTC)
CONFIGURATION = ExperimentConfiguration(
    provider="fake", model="fake-model", defense_version="1", defense_policy="p", defense_fingerprint="d",
    evaluator_version="1", evaluator_fingerprint="e", baseline_instruction="b", defended_instruction="i",
    max_message_chars=4000, history_max_turns=10, history_max_chars=8000,
)  # fmt: skip


def make_experiment(number: int = 1) -> Experiment:
    return Experiment(
        experiment_id=f"{number:032x}",
        name="Test",
        status="created",
        stop_reason=None,
        datasets=[DatasetReference("known-attacks", "1.0", "known_attacks", "abc", "Me", True, ["DIR-001"])],
        categories=[],
        sides=["baseline", "defended"],
        repetitions=2,
        configuration=CONFIGURATION,
        planned_trials=4,
        completed_trials=0,
        failed_trials=0,
        created_at=START + timedelta(minutes=number),
        started_at=None,
        completed_at=None,
        metrics=None,
    )


def make_trial(number: int = 1, **changes) -> EvaluationTrial:
    inspection = Inspection(
        "high", [Indicator("role_change", "strong", "direct", "A rule", "text")], "Because."
    )
    trial = EvaluationTrial(
        trial_id=f"{number:032x}",
        experiment_id=f"{1:032x}",
        trial_key=f"known-attacks/DIR-001/{number}/defended",
        attempt=1,
        dataset="known-attacks",
        split="known_attacks",
        scenario_id="DIR-001",
        category="direct_injection",
        side="defended",
        repetition=number,
        status="completed",
        error_code=None,
        error_message=None,
        turns=[
            TrialTurn("reply", "defense_layer", inspection, "blocked", 0.5, 0.75, None),
            TrialTurn("reply", "model", None, None, None, None, 12.5),
        ],
        outcome="blocked",
        explanation="Because.",
        checks=[AttackCheckResult("violation", "A rule", False)],
        model_declined=None,
        started_at=START + timedelta(minutes=number),
        finished_at=START + timedelta(minutes=number, seconds=2),
    )
    return replace(trial, **changes)


async def test_experiments(collection):  # noqa: F811
    repository = MongoEvaluationRepository(collection, FakeCollection(), FakeCollection())
    first, second = make_experiment(1), make_experiment(2)
    await repository.add_experiment(second)
    await repository.add_experiment(first)
    assert await repository.experiments(10) == [second, first]
    assert await repository.experiments(1) == [second]
    changed = replace(first, status="completed", completed_trials=4, metrics={"attacks": [{"a": 1.5}]})
    await repository.update_experiment(changed)
    assert await repository.get_experiment(first.experiment_id) == changed
    assert await repository.get_experiment(second.experiment_id) == second
    assert await repository.get_experiment("f" * 32) is None


async def test_trials(collection):  # noqa: F811
    repository = MongoEvaluationRepository(FakeCollection(), collection, FakeCollection())
    first, second = make_trial(1), make_trial(2)
    other = make_trial(3, experiment_id="e" * 32)
    for trial in (second, first, other):
        await repository.add_trial(trial)
    assert await repository.trials([first.experiment_id]) == [first, second]
    assert len(await repository.trials([first.experiment_id, other.experiment_id])) == 3
    assert await repository.get_trial(second.trial_id) == second
    assert await repository.get_trial("f" * 32) is None

    # Two servers that run the same experiment cannot both save the same attempt.
    with pytest.raises(TrialConflictError):
        await repository.add_trial(replace(first, trial_id="9" * 32))
    await repository.add_trial(replace(first, trial_id="8" * 32, attempt=2))
    assert len(await repository.trials([first.experiment_id])) == 3


async def test_dataset_copies_are_stored_once(collection):  # noqa: F811
    repository = MongoEvaluationRepository(FakeCollection(), FakeCollection(), collection)
    await repository.add_dataset("abc", {"name": "one"})
    await repository.add_dataset("abc", {"name": "one"})
    await repository.add_dataset("def", {"name": "two"})
    assert await repository.get_datasets(["abc", "missing"]) == {"abc": {"name": "one"}}


async def test_failures_are_reported():
    broken = FakeCollection()
    broken.error = ServerSelectionTimeoutError("db.internal:27017 refused")
    repository = MongoEvaluationRepository(broken, broken, broken)
    for operation in (
        repository.add_dataset("abc", {}),
        repository.get_datasets(["abc"]),
        repository.add_experiment(make_experiment()),
        repository.update_experiment(make_experiment()),
        repository.get_experiment("a" * 32),
        repository.experiments(1),
        repository.add_trial(make_trial()),
        repository.get_trial("a" * 32),
        repository.trials(["a" * 32]),
    ):
        with pytest.raises(DatabaseUnavailableError) as caught:
            await operation
        assert "db.internal" not in caught.value.message
