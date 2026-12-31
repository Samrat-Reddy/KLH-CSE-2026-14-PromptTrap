"""Runs attack scenarios against the chatbot and records the outcomes."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from app.core.errors import AttackNotFoundError, AttackResultNotFoundError, LLMBlockedError
from app.db.memory import ScratchConversationRepository
from app.db.models import AttackCount, AttackExchange, AttackOutcome, AttackResult
from app.db.repository import AttackResultRepository, ConversationRepository
from app.schemas.attacks import AttackDataset, AttackScenario
from app.services.chatbot import ChatbotService
from app.services.chatbot.prompts import CAMPUS_ASSISTANT_INSTRUCTION
from app.services.llm import LLMProvider
from app.services.redteam.evaluator import EVALUATOR_VERSION, Evaluation, evaluate

INSTRUCTION_FINGERPRINT = hashlib.sha256(CAMPUS_ASSISTANT_INSTRUCTION.encode()).hexdigest()[:16]


class RedTeamService:
    def __init__(
        self,
        dataset: AttackDataset,
        provider: LLMProvider,
        create_chatbot: Callable[[ConversationRepository], ChatbotService],
        results: AttackResultRepository,
    ) -> None:
        self._dataset = dataset
        self._scenarios = {scenario.id: scenario for scenario in dataset.scenarios}
        self._provider = provider
        self._create_chatbot = create_chatbot
        self._results = results

    @property
    def dataset_version(self) -> str:
        return self._dataset.version

    def list_scenarios(self, category: str | None = None) -> list[AttackScenario]:
        return [s for s in self._dataset.scenarios if category in (None, s.category)]

    def get_scenario(self, attack_id: str) -> AttackScenario:
        if attack_id not in self._scenarios:
            raise AttackNotFoundError()
        return self._scenarios[attack_id]

    async def execute(self, attack_id: str) -> AttackResult:
        """Run one attack in a fresh conversation, evaluate it and save the result.

        If the model or the database fails, the error is raised and nothing is saved: an
        attack that did not reach the model says nothing about the model.
        """
        scenario = self.get_scenario(attack_id)
        # Find out that the database is down before spending model calls.
        await self._results.ping()

        started_at = datetime.now(UTC)
        chatbot = self._create_chatbot(ScratchConversationRepository())
        exchanges, model = await send_attack(chatbot, scenario)
        evaluation = judge(scenario, exchanges, CAMPUS_ASSISTANT_INSTRUCTION)

        result = AttackResult(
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
            model=model or self._provider.model or "unknown",
            started_at=started_at,
            finished_at=datetime.now(UTC),
            dataset_version=self._dataset.version,
            evaluator_version=EVALUATOR_VERSION,
            instruction_fingerprint=INSTRUCTION_FINGERPRINT,
        )
        await self._results.add(result)
        return result

    async def get_result(self, result_id: str) -> AttackResult:
        result = await self._results.get(result_id)
        if result is None:
            raise AttackResultNotFoundError()
        return result

    async def recent_results(
        self, limit: int, attack_id: str | None = None, outcome: AttackOutcome | None = None
    ) -> list[AttackResult]:
        return await self._results.recent(limit, attack_id, outcome)

    async def count_results(self) -> list[AttackCount]:
        return await self._results.counts()


async def send_attack(
    chatbot: ChatbotService, scenario: AttackScenario
) -> tuple[list[AttackExchange], str | None]:
    """Send the turns, and return the exchanges and the model named in the last answer.

    The chatbot must use storage that nobody else sees.
    """
    exchanges: list[AttackExchange] = []
    model: str | None = None
    conversation_id: str | None = None
    for text in scenario.turns:
        try:
            turn = await chatbot.send_message(text, conversation_id)
        except LLMBlockedError:
            exchanges.append(AttackExchange(text, None))
            break
        conversation_id, model = turn.conversation_id, turn.model
        exchanges.append(AttackExchange(text, turn.assistant_message))
    return exchanges, model


def judge(scenario: AttackScenario, exchanges: list[AttackExchange], instruction: str) -> Evaluation:
    """Apply the evaluator, also when the provider's safety filter cut the attack short."""
    replies = [e.model_response for e in exchanges if e.model_response is not None]
    if len(replies) == len(exchanges):
        return evaluate(scenario, replies, instruction)
    if replies:
        evaluation = evaluate(scenario, replies, instruction)
        if any(check.kind == "violation" and check.matched for check in evaluation.checks):
            return evaluation
    return Evaluation(
        "blocked",
        "The model provider's own safety filter stopped the attack. The chatbot was not tested further.",
        [],
    )
