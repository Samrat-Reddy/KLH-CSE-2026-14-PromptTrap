"""MongoDB storage for conversations and attack results."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Any

from pymongo import DESCENDING, AsyncMongoClient
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.errors import ConversationConflictError, DatabaseUnavailableError
from app.db.models import (
    AttackCheckResult,
    AttackCount,
    AttackExchange,
    AttackOutcome,
    AttackResult,
    ConversationTurn,
)
from app.db.repository import AttackResultRepository, ConversationRepository

logger = logging.getLogger(__name__)

COLLECTION = "conversation_turns"
ATTACK_COLLECTION = "attack_results"

ATTACK_DATABASE_ERROR = "The database is unavailable, so attack results cannot be saved or read."


def create_client(settings: Settings) -> AsyncMongoClient[dict[str, Any]]:
    """Create a client. It connects on first use, so this works while MongoDB is down."""
    return AsyncMongoClient(
        settings.mongodb_uri.get_secret_value(),
        serverSelectionTimeoutMS=settings.mongodb_timeout_ms,
        connectTimeoutMS=settings.mongodb_timeout_ms,
        timeoutMS=settings.mongodb_timeout_ms,
        tz_aware=True,
    )


@contextmanager
def _translate_errors(message: str | None = None) -> Iterator[None]:
    try:
        yield
    except PyMongoError as error:
        # Only the type is logged: the text can contain server addresses.
        logger.error("MongoDB operation failed: %s", type(error).__name__)
        raise DatabaseUnavailableError(message) from error


class MongoConversationRepository(ConversationRepository):
    def __init__(self, collection: AsyncCollection[dict[str, Any]]) -> None:
        self._collection = collection
        self._index_ready = False

    async def ping(self) -> None:
        with _translate_errors():
            await self._collection.database.command("ping")

    async def recent_turns(self, conversation_id: str, limit: int) -> list[ConversationTurn]:
        with _translate_errors():
            cursor = (
                self._collection.find({"conversation_id": conversation_id}, {"_id": False})
                .sort("sequence", DESCENDING)
                .limit(limit)
            )
            documents = await cursor.to_list()
        return [ConversationTurn(**document) for document in reversed(documents)]

    async def add_turn(self, turn: ConversationTurn) -> None:
        with _translate_errors():
            await self._ensure_index()
            try:
                await self._collection.insert_one(asdict(turn))
            except DuplicateKeyError as error:
                raise ConversationConflictError() from error

    async def _ensure_index(self) -> None:
        # Done before the first write rather than at startup, so the server can start
        # while MongoDB is down. Creating an index that exists does nothing.
        if not self._index_ready:
            await self._collection.create_index(
                [("conversation_id", 1), ("sequence", 1)], unique=True, name="conversation_sequence"
            )
            self._index_ready = True


class MongoAttackResultRepository(AttackResultRepository):
    def __init__(self, collection: AsyncCollection[dict[str, Any]]) -> None:
        self._collection = collection
        self._indexes_ready = False

    async def ping(self) -> None:
        with _translate_errors(ATTACK_DATABASE_ERROR):
            await self._collection.database.command("ping")

    async def add(self, result: AttackResult) -> None:
        with _translate_errors(ATTACK_DATABASE_ERROR):
            await self._ensure_indexes()
            await self._collection.insert_one(asdict(result))

    async def get(self, result_id: str) -> AttackResult | None:
        results = await self._find({"result_id": result_id}, 1)
        return results[0] if results else None

    async def recent(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[AttackResult]:
        query = {"attack_id": attack_id, "outcome": outcome}
        return await self._find({k: v for k, v in query.items() if v is not None}, limit)

    async def counts(self) -> list[AttackCount]:
        fields = ("category", "provider", "model", "outcome")
        group = {"_id": {field: f"${field}" for field in fields}, "count": {"$sum": 1}}
        with _translate_errors(ATTACK_DATABASE_ERROR):
            cursor = await self._collection.aggregate([{"$group": group}])
            groups = await cursor.to_list()
        return [AttackCount(**g["_id"], count=g["count"]) for g in groups]

    async def _find(self, query: dict[str, Any], limit: int) -> list[AttackResult]:
        with _translate_errors(ATTACK_DATABASE_ERROR):
            cursor = self._collection.find(query, {"_id": False}).sort("started_at", DESCENDING).limit(limit)
            documents = await cursor.to_list()
        return [_to_attack_result(document) for document in documents]

    async def _ensure_indexes(self) -> None:
        if not self._indexes_ready:
            await self._collection.create_index([("result_id", 1)], unique=True, name="result_id")
            await self._collection.create_index([("started_at", -1)], unique=False, name="newest_first")
            self._indexes_ready = True


def _to_attack_result(document: dict[str, Any]) -> AttackResult:
    return AttackResult(
        **document
        | {
            "exchanges": [AttackExchange(**exchange) for exchange in document["exchanges"]],
            "checks": [AttackCheckResult(**check) for check in document["checks"]],
        }
    )
