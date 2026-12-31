import os
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import ServerSelectionTimeoutError

from app.core.errors import ConversationConflictError, DatabaseUnavailableError
from app.db.models import ConversationTurn
from app.db.mongo import MongoConversationRepository
from tests.doubles import FakeCollection

pytestmark = pytest.mark.anyio

TEST_URI = os.environ.get("TEST_MONGODB_URI")


def make_turn(conversation_id="a" * 32, sequence=1) -> ConversationTurn:
    return ConversationTurn(
        conversation_id=conversation_id,
        sequence=sequence,
        user_message=f"question {sequence}",
        user_message_at=datetime(2026, 1, 1, tzinfo=UTC),
        assistant_message=f"answer {sequence}",
        assistant_message_at=datetime(2026, 1, 1, 0, 0, 2, tzinfo=UTC),
        provider="fake",
        model="fake-model",
    )


@pytest.fixture(
    params=[
        "fake",
        pytest.param("real", marks=pytest.mark.skipif(not TEST_URI, reason="TEST_MONGODB_URI is not set")),
    ]
)
async def collection(request):
    """A fake collection, and also a real one when TEST_MONGODB_URI is set."""
    if request.param == "fake":
        yield FakeCollection()
        return
    client = AsyncMongoClient(TEST_URI, tz_aware=True, serverSelectionTimeoutMS=3000)
    name = f"prompttrap_test_{uuid4().hex}"
    yield client[name]["conversation_turns"]
    await client.drop_database(name)
    await client.close()


async def test_turns_are_saved_and_read_back(collection):
    repository = MongoConversationRepository(collection)
    await repository.ping()
    for sequence in (1, 2, 3):
        await repository.add_turn(make_turn(sequence=sequence))
    await repository.add_turn(make_turn(conversation_id="b" * 32))

    assert await repository.recent_turns("a" * 32, 10) == [make_turn(sequence=n) for n in (1, 2, 3)]
    assert await repository.recent_turns("a" * 32, 2) == [make_turn(sequence=n) for n in (2, 3)]
    assert await repository.recent_turns("c" * 32, 10) == []


async def test_sequence_is_unique_within_a_conversation(collection):
    repository = MongoConversationRepository(collection)
    await repository.add_turn(make_turn())
    with pytest.raises(ConversationConflictError):
        await repository.add_turn(replace(make_turn(), user_message="other"))
    assert await repository.recent_turns("a" * 32, 10) == [make_turn()]


async def test_index_is_created_once():
    collection = FakeCollection()
    repository = MongoConversationRepository(collection)
    await repository.add_turn(make_turn(sequence=1))
    await repository.add_turn(make_turn(sequence=2))
    assert collection.index_calls == 1


async def test_failures_are_reported_and_recovery_works():
    collection = FakeCollection()
    repository = MongoConversationRepository(collection)
    collection.error = ServerSelectionTimeoutError("db.internal:27017 refused")
    for operation in (
        repository.ping(),
        repository.recent_turns("a" * 32, 1),
        repository.add_turn(make_turn()),
    ):
        with pytest.raises(DatabaseUnavailableError) as caught:
            await operation
        assert "db.internal" not in caught.value.message

    collection.error = None
    await repository.add_turn(make_turn())
    assert len(collection.documents) == 1
