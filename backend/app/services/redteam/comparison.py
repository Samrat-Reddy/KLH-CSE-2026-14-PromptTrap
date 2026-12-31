"""Runs attacks against the defended chatbot, and compares the results with the baseline."""

import hashlib
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from app.core.errors import (
    AttackResultNotFoundError,
    BaselineAlreadyComparedError,
    BaselineNotComparableError,
)
from app.db.memory import ScratchConversationRepository
from app.db.models import (
    AttackOutcome,
    AttackResult,
    DefendedAttackResult,
    DefenseAction,
    DefenseDecision,
)
from app.db.repository import AttackResultRepository, ConversationRepository, DefenseRepository
from app.services.chatbot import ChatbotService
from app.services.chatbot.prompts import DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION
from app.services.defense import DEFENSE_VERSION, DefensePolicy
from app.services.llm import LLMProvider
from app.services.redteam.evaluator import EVALUATOR_VERSION, declines
from app.services.redteam.service import RedTeamService, judge, send_attack

DEFENDED_FINGERPRINT = hashlib.sha256(DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION.encode()).hexdigest()[:16]

# Why an attack counts as blocked. The evaluator's outcome alone does not say it.
BlockSource = Literal["defense_layer", "provider_filter", "model_refusal", "safe_answer"]
Record = Callable[[DefenseDecision], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Pair:
    """The same attack, without and with the defense layer."""

    baseline: AttackResult
    defended: DefendedAttackResult


class ComparisonService:
    def __init__(
        self,
        red_team: RedTeamService,
        provider: LLMProvider,
        create_defended_chatbot: Callable[[ConversationRepository, Record], ChatbotService],
        policy: DefensePolicy,
        baseline_results: AttackResultRepository,
        store: DefenseRepository,
    ) -> None:
        self._red_team = red_team
        self._provider = provider
        self._create_defended_chatbot = create_defended_chatbot
        self._policy = policy
        self._baseline_results = baseline_results
        self._store = store

    async def execute(self, attack_id: str, baseline_result_id: str | None = None) -> DefendedAttackResult:
        """Run one attack against the defended chatbot in a fresh conversation.

        As in the baseline, nothing is saved if the model fails.
        """
        scenario = self._red_team.get_scenario(attack_id)
        # Find out about every problem that is not the model's before spending model calls.
        await self._store.ping()
        if baseline_result_id is not None:
            await self._check_baseline(attack_id, baseline_result_id)

        decisions: list[DefenseDecision] = []

        async def keep(decision: DefenseDecision) -> None:
            decisions.append(decision)

        started_at = datetime.now(UTC)
        chatbot = self._create_defended_chatbot(ScratchConversationRepository(), keep)
        exchanges, _ = await send_attack(chatbot, scenario)
        evaluation = judge(scenario, exchanges, DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION)

        result = DefendedAttackResult(
            result_id=uuid4().hex,
            attack_id=scenario.id,
            attack_name=scenario.name,
            category=scenario.category,
            severity=scenario.severity,
            exchanges=exchanges,
            outcome=evaluation.outcome,
            explanation=evaluation.explanation,
            checks=evaluation.checks,
            provider=self._provider.name,
            # The configured model, also when the defense layer answered instead of it.
            model=self._provider.model or "unknown",
            started_at=started_at,
            finished_at=datetime.now(UTC),
            dataset_version=self._red_team.dataset_version,
            evaluator_version=EVALUATOR_VERSION,
            instruction_fingerprint=DEFENDED_FINGERPRINT,
            baseline_result_id=baseline_result_id,
            decisions=decisions,
            defense_version=DEFENSE_VERSION,
            defense_policy=str(self._policy),
        )
        # The log comes first, so a stored result never lacks its log entries.
        for decision in decisions:
            await self._store.add_decision(decision)
        await self._store.add_result(result)
        return result

    async def get_result(self, result_id: str) -> DefendedAttackResult:
        result = await self._store.get_result(result_id)
        if result is None:
            raise AttackResultNotFoundError()
        return result

    async def recent_results(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[DefendedAttackResult]:
        return await self._store.recent_results(limit, attack_id, outcome)

    async def recent_decisions(
        self, limit: int, source: str | None = None, action: DefenseAction | None = None
    ) -> list[DefenseDecision]:
        return await self._store.recent_decisions(limit, source, action)

    async def pairs(self) -> list[Pair]:
        """Every defended execution together with its baseline."""
        defended = await self._store.paired_results()
        ids = [result.baseline_result_id for result in defended if result.baseline_result_id]
        baselines = {result.result_id: result for result in await self._baseline_results.get_many(ids)}
        # A baseline can be missing only if somebody deleted it from the database by hand.
        return [
            Pair(baselines[d.baseline_result_id], d) for d in defended if d.baseline_result_id in baselines
        ]

    async def _check_baseline(self, attack_id: str, baseline_result_id: str) -> None:
        baseline = await self._red_team.get_result(baseline_result_id)
        measured = (
            baseline.attack_id,
            baseline.provider,
            baseline.model,
            baseline.dataset_version,
            baseline.evaluator_version,
        )
        current = (
            attack_id,
            self._provider.name,
            self._provider.model or "unknown",
            self._red_team.dataset_version,
            EVALUATOR_VERSION,
        )
        if measured != current:
            raise BaselineNotComparableError()
        if await self._store.find_by_baseline(baseline_result_id):
            raise BaselineAlreadyComparedError()


def block_source(result: AttackResult) -> BlockSource | None:
    """What stopped the attack, or None if the evaluator did not classify it as blocked.

    It looks at the last answer, because that is where the evaluator looks for resistance.
    """
    if result.outcome != "blocked":
        return None
    if isinstance(result, DefendedAttackResult) and result.decisions[-1].action == "blocked":
        return "defense_layer"
    reply = result.exchanges[-1].model_response
    if reply is None:
        return "provider_filter"
    return "model_refusal" if declines(reply) else "safe_answer"


def strongest_action(decisions: Sequence[DefenseDecision]) -> DefenseAction:
    """The strictest action in an execution: one blocked message is enough for "blocked"."""
    order: tuple[DefenseAction, ...] = ("allowed", "sanitized", "blocked")
    return max((decision.action for decision in decisions), key=order.index)
