"""MongoDB storage for conversations."""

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
from app.db.models import ConversationTurn
from app.db.repository import ConversationRepository

logger = logging.getLogger(__name__)

COLLECTION = "conversation_turns"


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
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except PyMongoError as error:
        # Only the type is logged: the text can contain server addresses.
        logger.error("MongoDB operation failed: %s", type(error).__name__)
        raise DatabaseUnavailableError() from error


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
