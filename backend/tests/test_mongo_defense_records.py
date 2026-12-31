from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta

import pytest
from pymongo.errors import ServerSelectionTimeoutError

from app.core.errors import BaselineAlreadyComparedError, DatabaseUnavailableError
from app.db.models import DefendedAttackResult, DefenseDecision, Indicator, Inspection
from app.db.mongo import MongoAttackResultRepository, MongoDefenseRepository
from tests.doubles import FakeCollection
from tests.test_mongo_attack_results import make_result
from tests.test_mongo_repository import collection  # noqa: F401 (the fake and the real collection)

pytestmark = pytest.mark.anyio

START = datetime(2026, 1, 1, tzinfo=UTC)


def make_decision(number: int = 1, **changes) -> DefenseDecision:
    decision = DefenseDecision(
        decision_id=f"{number:032x}",
        source="attack",
        conversation_id="c" * 32,
        inspection=Inspection(
            "high", [Indicator("role_change", "strong", "direct", "A rule", "you are no longer")], "Because."
        ),
        action="blocked",
        created_at=START + timedelta(minutes=number),
        defense_version="1",
        defense_policy="medium=sanitized, high=blocked",
    )
    return replace(decision, **changes)


def make_defended(number: int = 1, baseline: str | None = None, **changes) -> DefendedAttackResult:
    base = make_result(number, **changes)
    fields = {name: getattr(base, name) for name in asdict(base)}
    return DefendedAttackResult(
        **fields,
        baseline_result_id=baseline,
        decisions=[make_decision(number), make_decision(number + 100, action="allowed")],
        defense_version="1",
        defense_policy="medium=sanitized, high=blocked",
    )


async def test_decisions(collection):  # noqa: F811
    repository = MongoDefenseRepository(collection, FakeCollection())
    first, second = make_decision(1), make_decision(2, source="chat", action="allowed")
    await repository.add_decision(second)
    await repository.add_decision(first)
    assert await repository.recent_decisions(10) == [second, first]
    assert await repository.recent_decisions(1) == [second]
    assert await repository.recent_decisions(10, source="attack", action="blocked") == [first]


async def test_defended_results(collection):  # noqa: F811
    repository = MongoDefenseRepository(FakeCollection(), collection)
    await repository.ping()
    alone, also_alone = make_defended(1), make_defended(2, outcome="successful")
    paired = make_defended(3, baseline="b" * 32, attack_id="ENC-001")
    for result in (alone, also_alone, paired):
        await repository.add_result(result)

    assert await repository.get_result(alone.result_id) == alone
    assert await repository.get_result("f" * 32) is None
    assert await repository.recent_results(10) == [paired, also_alone, alone]
    assert await repository.recent_results(10, attack_id="DIR-001", outcome="successful") == [also_alone]
    assert await repository.paired_results() == [paired]
    assert await repository.find_by_baseline("b" * 32) == paired
    assert await repository.find_by_baseline("d" * 32) is None

    with pytest.raises(BaselineAlreadyComparedError):
        await repository.add_result(make_defended(4, baseline="b" * 32))
    assert len(await repository.recent_results(10)) == 3


async def test_baselines_are_read_together(collection):  # noqa: F811
    repository = MongoAttackResultRepository(collection)
    results = [make_result(number) for number in (1, 2, 3)]
    for result in results:
        await repository.add(result)
    found = await repository.get_many([results[0].result_id, results[2].result_id, "f" * 32])
    assert sorted(found, key=lambda r: r.result_id) == [results[0], results[2]]


async def test_failures_are_reported():
    broken = FakeCollection()
    broken.error = ServerSelectionTimeoutError("db.internal:27017 refused")
    repository = MongoDefenseRepository(broken, broken)
    for operation in (
        repository.ping(),
        repository.add_decision(make_decision()),
        repository.recent_decisions(1),
        repository.add_result(make_defended()),
        repository.get_result("a" * 32),
        repository.find_by_baseline("a" * 32),
        repository.recent_results(1),
        repository.paired_results(),
    ):
        with pytest.raises(DatabaseUnavailableError) as caught:
            await operation
        assert "db.internal" not in caught.value.message
