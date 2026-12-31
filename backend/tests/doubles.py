"""Test doubles. No test calls a real model or needs a running database."""

from collections import Counter
from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

from pymongo.errors import DuplicateKeyError

from app.core.errors import (
    BaselineAlreadyComparedError,
    ConversationConflictError,
    DatabaseUnavailableError,
    TrialConflictError,
)
from app.db.models import (
    AttackCount,
    AttackOutcome,
    AttackResult,
    ConversationTurn,
    DefendedAttackResult,
    DefenseAction,
    DefenseDecision,
    EvaluationTrial,
    Experiment,
)
from app.db.repository import (
    AttackResultRepository,
    ConversationRepository,
    DefenseRepository,
    EvaluationRepository,
)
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

    async def get_many(self, result_ids: list[str]) -> list[AttackResult]:
        await self.ping()
        return [r for r in self.results if r.result_id in result_ids]


class InMemoryDefenseRecords(DefenseRepository):
    def __init__(self) -> None:
        self.decisions: list[DefenseDecision] = []
        self.results: list[DefendedAttackResult] = []
        self.error: Exception | None = None
        self.error_on_add: Exception | None = None

    async def ping(self) -> None:
        if self.error:
            raise self.error

    async def add_decision(self, decision: DefenseDecision) -> None:
        await self.ping()
        if self.error_on_add:
            raise self.error_on_add
        self.decisions.append(decision)

    async def recent_decisions(
        self, limit: int, source: str | None = None, action: DefenseAction | None = None
    ) -> list[DefenseDecision]:
        await self.ping()
        matches = [d for d in self.decisions if source in (None, d.source) and action in (None, d.action)]
        return matches[::-1][:limit]

    async def add_result(self, result: DefendedAttackResult) -> None:
        await self.ping()
        if result.baseline_result_id and await self.find_by_baseline(result.baseline_result_id):
            raise BaselineAlreadyComparedError()
        self.results.append(result)

    async def get_result(self, result_id: str) -> DefendedAttackResult | None:
        await self.ping()
        return next((r for r in self.results if r.result_id == result_id), None)

    async def find_by_baseline(self, baseline_result_id: str) -> DefendedAttackResult | None:
        await self.ping()
        return next((r for r in self.results if r.baseline_result_id == baseline_result_id), None)

    async def recent_results(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[DefendedAttackResult]:
        await self.ping()
        matches = [
            r for r in self.results if attack_id in (None, r.attack_id) and outcome in (None, r.outcome)
        ]
        return matches[::-1][:limit]

    async def paired_results(self) -> list[DefendedAttackResult]:
        await self.ping()
        return [r for r in self.results if r.baseline_result_id]


class InMemoryEvaluationRecords(EvaluationRepository):
    def __init__(self) -> None:
        self.datasets: dict[str, dict[str, Any]] = {}
        self.saved: dict[str, Experiment] = {}
        self.stored_trials: list[EvaluationTrial] = []
        self.error: Exception | None = None
        self.error_on_trial: int | None = None  # The number of trials after which saving fails.

    def _check(self) -> None:
        if self.error:
            raise self.error

    async def add_dataset(self, fingerprint: str, content: dict[str, Any]) -> None:
        self._check()
        self.datasets.setdefault(fingerprint, content)

    async def get_datasets(self, fingerprints: list[str]) -> dict[str, dict[str, Any]]:
        self._check()
        return {f: self.datasets[f] for f in fingerprints if f in self.datasets}

    async def add_experiment(self, experiment: Experiment) -> None:
        self._check()
        self.saved[experiment.experiment_id] = experiment

    async def update_experiment(self, experiment: Experiment) -> None:
        self._check()
        self.saved[experiment.experiment_id] = experiment

    async def get_experiment(self, experiment_id: str) -> Experiment | None:
        self._check()
        return self.saved.get(experiment_id)

    async def experiments(self, limit: int) -> list[Experiment]:
        self._check()
        return list(self.saved.values())[::-1][:limit]

    async def add_trial(self, trial: EvaluationTrial) -> None:
        if self.error_on_trial is not None and len(self.stored_trials) >= self.error_on_trial:
            self.error = DatabaseUnavailableError()
        self._check()
        key = (trial.experiment_id, trial.trial_key, trial.attempt)
        if any((t.experiment_id, t.trial_key, t.attempt) == key for t in self.stored_trials):
            raise TrialConflictError()
        self.stored_trials.append(trial)

    async def get_trial(self, trial_id: str) -> EvaluationTrial | None:
        self._check()
        return next((t for t in self.stored_trials if t.trial_id == trial_id), None)

    async def trials(self, experiment_ids: list[str]) -> list[EvaluationTrial]:
        self._check()
        return [t for t in self.stored_trials if t.experiment_id in experiment_ids]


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

    async def create_index(
        self,
        keys: list[tuple[str, int]],
        *,
        name: str,
        unique: bool = False,
        partialFilterExpression: dict[str, Any] | None = None,
    ) -> None:
        self._fail_if_down()
        self.index_calls += 1
        if unique:
            self.unique_key = [field for field, _ in keys]

    async def insert_one(self, document: dict[str, Any]) -> None:
        self._fail_if_down()
        if self.unique_key and any(
            all(stored[f] == document[f] is not None for f in self.unique_key) for stored in self.documents
        ):
            raise DuplicateKeyError("duplicate")
        self.documents.append(dict(document))

    async def replace_one(self, query: dict[str, Any], document: dict[str, Any]) -> None:
        self._fail_if_down()
        for index, stored in enumerate(self.documents):
            if all(stored[k] == v for k, v in query.items()):
                self.documents[index] = dict(document)
                return

    def find(self, query: dict[str, Any], projection: dict[str, bool]) -> "FakeCursor":
        assert projection == {"_id": False}
        matches = [d for d in self.documents if all(_fits(d[k], v) for k, v in query.items())]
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


def _fits(value: Any, condition: Any) -> bool:
    match condition:
        case {"$in": options}:
            return value in options
        case {"$type": "string"}:
            return isinstance(value, str)
    return value == condition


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
