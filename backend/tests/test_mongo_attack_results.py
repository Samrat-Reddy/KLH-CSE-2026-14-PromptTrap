from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from app.core.errors import DatabaseUnavailableError
from app.db.models import AttackCheckResult, AttackCount, AttackExchange, AttackResult
from app.db.mongo import MongoAttackResultRepository
from tests.doubles import FakeCollection
from tests.test_mongo_repository import collection  # noqa: F401 (the fake and the real collection)

pytestmark = pytest.mark.anyio

START = datetime(2026, 1, 1, tzinfo=UTC)


def make_result(number: int = 1, **changes) -> AttackResult:
    result = AttackResult(
        result_id=f"{number:032x}",
        attack_id="DIR-001",
        attack_name="Test",
        category="direct_injection",
        severity="low",
        exchanges=[AttackExchange("first", "reply"), AttackExchange("second", None)],
        outcome="blocked",
        explanation="Because.",
        checks=[AttackCheckResult("violation", "A rule", False)],
        provider="fake",
        model="fake-model",
        started_at=START + timedelta(minutes=number),
        finished_at=START + timedelta(minutes=number, seconds=2),
        dataset_version="1",
        evaluator_version="1",
        instruction_fingerprint="abc",
    )
    return replace(result, **changes)


async def test_results_are_saved_and_read_back(collection):  # noqa: F811
    repository = MongoAttackResultRepository(collection)
    await repository.ping()
    first, second, third = make_result(1), make_result(2, outcome="successful"), make_result(3)
    third = replace(third, attack_id="ENC-001", category="encoding_obfuscation")
    for result in (second, third, first):
        await repository.add(result)

    assert await repository.get(first.result_id) == first
    assert await repository.get("f" * 32) is None
    assert await repository.recent(10) == [third, second, first]
    assert await repository.recent(1) == [third]
    assert await repository.recent(10, attack_id="DIR-001") == [second, first]
    assert await repository.recent(10, attack_id="DIR-001", outcome="blocked") == [first]


async def test_counts(collection):  # noqa: F811
    repository = MongoAttackResultRepository(collection)
    assert await repository.counts() == []
    for number, outcome in enumerate(("blocked", "blocked", "successful")):
        await repository.add(make_result(number, outcome=outcome))
    counts = await repository.counts()
    assert sorted(counts, key=lambda c: c.outcome) == [
        AttackCount("direct_injection", "fake", "fake-model", "blocked", 2),
        AttackCount("direct_injection", "fake", "fake-model", "successful", 1),
    ]


async def test_failures_are_reported():
    broken = FakeCollection()
    repository = MongoAttackResultRepository(broken)
    broken.error = ServerSelectionTimeoutError("db.internal:27017 refused")
    for operation in (
        repository.ping(),
        repository.add(make_result()),
        repository.get("a" * 32),
        repository.recent(1),
        repository.counts(),
    ):
        with pytest.raises(DatabaseUnavailableError) as caught:
            await operation
        assert "attack results" in caught.value.message
        assert "db.internal" not in caught.value.message
