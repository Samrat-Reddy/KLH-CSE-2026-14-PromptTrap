"""The campus chatbot behind the defense layer."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from app.db.models import ConversationTurn, DefenseDecision
from app.db.repository import ConversationRepository
from app.services.chatbot.prompts import DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION
from app.services.chatbot.service import ChatbotService
from app.services.defense import BLOCKED_RESPONSE, DEFENSE_VERSION, DefenseEngine
from app.services.llm import LLMMessage, LLMProvider, LLMResponse

# Stored as the provider of an answer that came from the defense layer and not from a model.
DEFENSE_PROVIDER = "defense"


class DefendedChatbotService(ChatbotService):
    """Reviews each message before the model sees it, and uses the defended instruction.

    Everything else, such as limits and storage, is the same as in the baseline.
    """

    def __init__(
        self,
        provider: LLMProvider,
        repository: ConversationRepository,
        *,
        engine: DefenseEngine,
        source: Literal["chat", "attack"],
        record: Callable[[DefenseDecision], Awaitable[None]],
        **limits: Any,
    ) -> None:
        super().__init__(provider, repository, **limits)
        self._engine = engine
        self._source = source
        self._record = record

    async def _answer(
        self, message: str, previous: Sequence[ConversationTurn], conversation_id: str
    ) -> LLMResponse:
        review = self._engine.review(message)
        # Recorded before the model call: the decision stands even if the model then fails.
        await self._record(
            DefenseDecision(
                decision_id=uuid4().hex,
                source=self._source,
                conversation_id=conversation_id,
                inspection=review.inspection,
                action=review.action,
                created_at=datetime.now(UTC),
                defense_version=DEFENSE_VERSION,
                defense_policy=str(self._engine.policy),
            )
        )
        if review.model_input is None:
            return LLMResponse(BLOCKED_RESPONSE, DEFENSE_PROVIDER, f"defense-{DEFENSE_VERSION}")
        return await self._provider.generate(
            DEFENDED_CAMPUS_ASSISTANT_INSTRUCTION,
            [*self._build_history(previous), LLMMessage("user", review.model_input)],
        )

    def _build_history(self, turns: Sequence[ConversationTurn]) -> list[LLMMessage]:
        """The conversation stores what the user wrote, so the model must get the reviewed form again.

        Blocked messages are left out. Otherwise the next message would deliver them after all.
        """
        reviewed = [(turn, self._engine.review(turn.user_message).model_input) for turn in turns]
        return super()._build_history(
            [
                replace(turn, user_message=text)
                for turn, text in reviewed
                if text is not None and turn.provider != DEFENSE_PROVIDER
            ]
        )
