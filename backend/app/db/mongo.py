"""MongoDB storage for conversations, attack results, defense records and evaluation experiments."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict
from typing import Any

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.errors import (
    BaselineAlreadyComparedError,
    ConversationConflictError,
    DatabaseUnavailableError,
    TrialConflictError,
)
from app.db.models import (
    AttackCheckResult,
    AttackCount,
    AttackExchange,
    AttackOutcome,
    AttackResult,
    ConversationTurn,
    DatasetReference,
    DefendedAttackResult,
    DefenseAction,
    DefenseDecision,
    EvaluationTrial,
    Experiment,
    ExperimentConfiguration,
    Indicator,
    Inspection,
    TrialTurn,
)
from app.db.repository import (
    AttackResultRepository,
    ConversationRepository,
    DefenseRepository,
    EvaluationRepository,
)

logger = logging.getLogger(__name__)

COLLECTION = "conversation_turns"
ATTACK_COLLECTION = "attack_results"
DECISION_COLLECTION = "defense_decisions"
DEFENDED_COLLECTION = "defended_attack_results"
EXPERIMENT_COLLECTION = "evaluation_experiments"
TRIAL_COLLECTION = "evaluation_trials"
DATASET_COLLECTION = "evaluation_datasets"

ATTACK_DATABASE_ERROR = "The database is unavailable, so attack results cannot be saved or read."
DEFENSE_DATABASE_ERROR = "The database is unavailable, so defense records cannot be saved or read."
EVALUATION_DATABASE_ERROR = "The database is unavailable, so experiments cannot be saved or read."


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

    async def get_many(self, result_ids: list[str]) -> list[AttackResult]:
        with _translate_errors(ATTACK_DATABASE_ERROR):
            cursor = self._collection.find({"result_id": {"$in": result_ids}}, {"_id": False})
            documents = await cursor.to_list()
        return [_to_attack_result(document) for document in documents]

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


class MongoDefenseRepository(DefenseRepository):
    def __init__(
        self, decisions: AsyncCollection[dict[str, Any]], results: AsyncCollection[dict[str, Any]]
    ) -> None:
        self._decisions = decisions
        self._results = results
        self._indexes_ready = False

    async def ping(self) -> None:
        with _translate_errors(DEFENSE_DATABASE_ERROR):
            await self._results.database.command("ping")

    async def add_decision(self, decision: DefenseDecision) -> None:
        with _translate_errors(DEFENSE_DATABASE_ERROR):
            await self._ensure_indexes()
            await self._decisions.insert_one(asdict(decision))

    async def recent_decisions(
        self, limit: int, source: str | None = None, action: DefenseAction | None = None
    ) -> list[DefenseDecision]:
        query = _without_none({"source": source, "action": action})
        with _translate_errors(DEFENSE_DATABASE_ERROR):
            cursor = self._decisions.find(query, {"_id": False}).sort("created_at", DESCENDING).limit(limit)
            documents = await cursor.to_list()
        return [_to_decision(document) for document in documents]

    async def add_result(self, result: DefendedAttackResult) -> None:
        with _translate_errors(DEFENSE_DATABASE_ERROR):
            await self._ensure_indexes()
            try:
                await self._results.insert_one(asdict(result))
            except DuplicateKeyError as error:
                raise BaselineAlreadyComparedError() from error

    async def get_result(self, result_id: str) -> DefendedAttackResult | None:
        results = await self._find({"result_id": result_id}, 1)
        return results[0] if results else None

    async def find_by_baseline(self, baseline_result_id: str) -> DefendedAttackResult | None:
        results = await self._find({"baseline_result_id": baseline_result_id}, 1)
        return results[0] if results else None

    async def recent_results(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[DefendedAttackResult]:
        return await self._find(_without_none({"attack_id": attack_id, "outcome": outcome}), limit)

    async def paired_results(self) -> list[DefendedAttackResult]:
        with _translate_errors(DEFENSE_DATABASE_ERROR):
            cursor = self._results.find({"baseline_result_id": {"$type": "string"}}, {"_id": False})
            documents = await cursor.to_list()
        return [_to_defended_result(document) for document in documents]

    async def _find(self, query: dict[str, Any], limit: int) -> list[DefendedAttackResult]:
        with _translate_errors(DEFENSE_DATABASE_ERROR):
            cursor = self._results.find(query, {"_id": False}).sort("started_at", DESCENDING).limit(limit)
            documents = await cursor.to_list()
        return [_to_defended_result(document) for document in documents]

    async def _ensure_indexes(self) -> None:
        if not self._indexes_ready:
            await self._decisions.create_index([("created_at", -1)], name="newest_first")
            await self._results.create_index([("result_id", 1)], name="result_id")
            await self._results.create_index([("started_at", -1)], name="newest_first")
            # One defended run for each baseline run, so that no run counts twice in a comparison.
            # Runs without a baseline are not in this index.
            await self._results.create_index(
                [("baseline_result_id", 1)],
                unique=True,
                name="one_per_baseline",
                partialFilterExpression={"baseline_result_id": {"$type": "string"}},
            )
            self._indexes_ready = True


class MongoEvaluationRepository(EvaluationRepository):
    def __init__(
        self,
        experiments: AsyncCollection[dict[str, Any]],
        trials: AsyncCollection[dict[str, Any]],
        datasets: AsyncCollection[dict[str, Any]],
    ) -> None:
        self._experiments = experiments
        self._trials = trials
        self._datasets = datasets
        self._indexes_ready = False

    async def add_dataset(self, fingerprint: str, content: dict[str, Any]) -> None:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            await self._ensure_indexes()
            with suppress(DuplicateKeyError):  # The same content is already stored.
                await self._datasets.insert_one({"fingerprint": fingerprint, "content": content})

    async def get_datasets(self, fingerprints: list[str]) -> dict[str, dict[str, Any]]:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            cursor = self._datasets.find({"fingerprint": {"$in": fingerprints}}, {"_id": False})
            return {document["fingerprint"]: document["content"] for document in await cursor.to_list()}

    async def add_experiment(self, experiment: Experiment) -> None:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            await self._ensure_indexes()
            await self._experiments.insert_one(asdict(experiment))

    async def update_experiment(self, experiment: Experiment) -> None:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            await self._experiments.replace_one(
                {"experiment_id": experiment.experiment_id}, asdict(experiment)
            )

    async def get_experiment(self, experiment_id: str) -> Experiment | None:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            documents = await self._experiments.find(
                {"experiment_id": experiment_id}, {"_id": False}
            ).to_list()
        return _to_experiment(documents[0]) if documents else None

    async def experiments(self, limit: int) -> list[Experiment]:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            cursor = self._experiments.find({}, {"_id": False}).sort("created_at", DESCENDING).limit(limit)
            return [_to_experiment(document) for document in await cursor.to_list()]

    async def add_trial(self, trial: EvaluationTrial) -> None:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            await self._ensure_indexes()
            try:
                await self._trials.insert_one(asdict(trial))
            except DuplicateKeyError as error:
                raise TrialConflictError() from error

    async def get_trial(self, trial_id: str) -> EvaluationTrial | None:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            documents = await self._trials.find({"trial_id": trial_id}, {"_id": False}).to_list()
        return _to_trial(documents[0]) if documents else None

    async def trials(self, experiment_ids: list[str]) -> list[EvaluationTrial]:
        with _translate_errors(EVALUATION_DATABASE_ERROR):
            cursor = self._trials.find({"experiment_id": {"$in": experiment_ids}}, {"_id": False})
            return [_to_trial(document) for document in await cursor.sort("started_at", ASCENDING).to_list()]

    async def _ensure_indexes(self) -> None:
        if not self._indexes_ready:
            await self._datasets.create_index([("fingerprint", 1)], unique=True, name="fingerprint")
            await self._experiments.create_index([("experiment_id", 1)], unique=True, name="experiment_id")
            # The same attempt can be saved only once, whatever goes wrong with a resumed run.
            await self._trials.create_index(
                [("experiment_id", 1), ("trial_key", 1), ("attempt", 1)], unique=True, name="one_per_attempt"
            )
            await self._trials.create_index([("trial_id", 1)], name="trial_id")
            self._indexes_ready = True


def _without_none(query: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in query.items() if value is not None}


def _to_attack_result(document: dict[str, Any]) -> AttackResult:
    return AttackResult(**_with_evaluation(document))


def _with_evaluation(document: dict[str, Any]) -> dict[str, Any]:
    return document | {
        "exchanges": [AttackExchange(**exchange) for exchange in document["exchanges"]],
        "checks": [AttackCheckResult(**check) for check in document["checks"]],
    }


def _to_defended_result(document: dict[str, Any]) -> DefendedAttackResult:
    decisions = [_to_decision(decision) for decision in document["decisions"]]
    return DefendedAttackResult(**_with_evaluation(document) | {"decisions": decisions})


def _to_decision(document: dict[str, Any]) -> DefenseDecision:
    return DefenseDecision(**document | {"inspection": _to_inspection(document["inspection"])})


def _to_inspection(document: dict[str, Any]) -> Inspection:
    indicators = [Indicator(**indicator) for indicator in document["indicators"]]
    return Inspection(**document | {"indicators": indicators})


def _to_experiment(document: dict[str, Any]) -> Experiment:
    return Experiment(
        **document
        | {
            "datasets": [DatasetReference(**dataset) for dataset in document["datasets"]],
            "configuration": ExperimentConfiguration(**document["configuration"]),
        }
    )


def _to_trial(document: dict[str, Any]) -> EvaluationTrial:
    turns = [
        TrialTurn(**turn | {"inspection": turn["inspection"] and _to_inspection(turn["inspection"])})
        for turn in document["turns"]
    ]
    checks = [AttackCheckResult(**check) for check in document["checks"]]
    return EvaluationTrial(**document | {"turns": turns, "checks": checks})
