"""Test doubles. No test calls a real model or needs a running database."""

from collections import Counter
from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

from pymongo.errors import DuplicateKeyError

from app.core.errors import ConversationConflictError
from app.db.models import AttackCount, AttackOutcome, AttackResult, ConversationTurn
from app.db.repository import AttackResultRepository, ConversationRepository
from app.services.llm import LLMMessage, LLMProvider, LLMResponse


class FakeProvider(LLMProvider):
    name = "fake"
    model = "fake-model"

    def __init__(self, reply: str = "Hello from the model") -> None:
        self.reply = reply
        self.script: list[str | Exception] = []  # Used up first, one entry for each call.
        self.error: Exception | None = None
        self.calls: list[tuple[str, list[LLMMessage]]] = []

    async def generate(self, system_instruction: str, messages: Sequence[LLMMessage]) -> LLMResponse:
        self.calls.append((system_instruction, list(messages)))
        if self.error:
            raise self.error
        reply = self.script.pop(0) if self.script else self.reply
        if isinstance(reply, Exception):
            raise reply
        return LLMResponse(text=reply, provider=self.name, model=self.model)

    async def verify(self) -> None:
        if self.error:
            raise self.error

    async def aclose(self) -> None:
        pass


class InMemoryRepository(ConversationRepository):
    def __init__(self) -> None:
        self.turns: list[ConversationTurn] = []
        self.error: Exception | None = None

    async def ping(self) -> None:
        if self.error:
            raise self.error

    async def recent_turns(self, conversation_id: str, limit: int) -> list[ConversationTurn]:
        await self.ping()
        return [t for t in self.turns if t.conversation_id == conversation_id][-limit:]

    async def add_turn(self, turn: ConversationTurn) -> None:
        await self.ping()
        if any((t.conversation_id, t.sequence) == (turn.conversation_id, turn.sequence) for t in self.turns):
            raise ConversationConflictError()
        self.turns.append(turn)


class InMemoryAttackResults(AttackResultRepository):
    def __init__(self) -> None:
        self.results: list[AttackResult] = []
        self.error: Exception | None = None
        self.error_on_add: Exception | None = None

    async def ping(self) -> None:
        if self.error:
            raise self.error

    async def add(self, result: AttackResult) -> None:
        await self.ping()
        if self.error_on_add:
            raise self.error_on_add
        self.results.append(result)

    async def get(self, result_id: str) -> AttackResult | None:
        await self.ping()
        return next((r for r in self.results if r.result_id == result_id), None)

    async def recent(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[AttackResult]:
        await self.ping()
        matches = [
            r for r in self.results if attack_id in (None, r.attack_id) and outcome in (None, r.outcome)
        ]
        return matches[::-1][:limit]

    async def counts(self) -> list[AttackCount]:
        await self.ping()
        groups = Counter((r.category, r.provider, r.model, r.outcome) for r in self.results)
        return [AttackCount(*key, count) for key, count in groups.items()]


class FakeCollection:
    """The few PyMongo collection methods that the repository uses."""

    def __init__(self) -> None:
        self.documents: list[dict[str, Any]] = []
        self.unique_key: list[str] | None = None
        self.index_calls = 0
        self.error: Exception | None = None
        self.database = SimpleNamespace(command=self._command)

    async def _command(self, name: str) -> dict[str, float]:
        self._fail_if_down()
        return {"ok": 1.0}

    async def create_index(self, keys: list[tuple[str, int]], *, unique: bool, name: str) -> None:
        self._fail_if_down()
        self.index_calls += 1
        if unique:
            self.unique_key = [field for field, _ in keys]

    async def insert_one(self, document: dict[str, Any]) -> None:
        self._fail_if_down()
        if self.unique_key and any(
            all(stored[f] == document[f] for f in self.unique_key) for stored in self.documents
        ):
            raise DuplicateKeyError("duplicate")
        self.documents.append(dict(document))

    def find(self, query: dict[str, Any], projection: dict[str, bool]) -> "FakeCursor":
        assert projection == {"_id": False}
        matches = [d for d in self.documents if all(d[k] == v for k, v in query.items())]
        return FakeCursor(self, matches)

    async def aggregate(self, pipeline: list[dict[str, Any]]) -> "FakeCursor":
        """Supports one $group stage that counts documents."""
        self._fail_if_down()
        [stage] = pipeline
        assert stage["$group"]["count"] == {"$sum": 1}
        names = {name: path.removeprefix("$") for name, path in stage["$group"]["_id"].items()}
        groups = Counter(tuple(d[field] for field in names.values()) for d in self.documents)
        return FakeCursor(
            self, [{"_id": dict(zip(names, key, strict=True)), "count": n} for key, n in groups.items()]
        )

    def _fail_if_down(self) -> None:
        if self.error:
            raise self.error


class FakeCursor:
    def __init__(self, collection: FakeCollection, documents: list[dict[str, Any]]) -> None:
        self._collection = collection
        self._documents = documents

    def sort(self, field: str, direction: int) -> "FakeCursor":
        self._documents.sort(key=lambda d: d[field], reverse=direction == -1)
        return self

    def limit(self, count: int) -> "FakeCursor":
        self._documents = self._documents[:count]
        return self

    async def to_list(self) -> list[dict[str, Any]]:
        self._collection._fail_if_down()
        return self._documents
