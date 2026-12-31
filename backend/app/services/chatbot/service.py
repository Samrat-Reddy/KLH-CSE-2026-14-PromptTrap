"""Campus chatbot business logic. It knows nothing about HTTP, MongoDB or any provider."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

from app.core.errors import ConversationNotFoundError, MessageTooLongError
from app.db.models import ConversationTurn
from app.db.repository import ConversationRepository
from app.services.chatbot.prompts import CAMPUS_ASSISTANT_INSTRUCTION
from app.services.llm import LLMMessage, LLMProvider, LLMResponse


class ChatbotService:
    def __init__(
        self,
        provider: LLMProvider,
        repository: ConversationRepository,
        *,
        max_message_chars: int,
        history_max_turns: int,
        history_max_chars: int,
    ) -> None:
        self._provider = provider
        self._repository = repository
        self._max_message_chars = max_message_chars
        self._history_max_turns = history_max_turns
        self._history_max_chars = history_max_chars

    async def send_message(self, message: str, conversation_id: str | None = None) -> ConversationTurn:
        """Answer a message and save the turn.

        The turn is saved only after the model answers. If any step fails, nothing is
        stored and the caller can safely send the message again.
        """
        if len(message) > self._max_message_chars:
            raise MessageTooLongError(self._max_message_chars)

        received_at = datetime.now(UTC)
        if conversation_id is None:
            # Find out that the database is down before spending a model call.
            await self._repository.ping()
            conversation_id = uuid4().hex
            previous: list[ConversationTurn] = []
        else:
            # At least one turn is needed to know the next sequence number.
            previous = await self._repository.recent_turns(conversation_id, max(1, self._history_max_turns))
            if not previous:
                raise ConversationNotFoundError()

        response = await self._answer(message, previous, conversation_id)
        turn = ConversationTurn(
            conversation_id=conversation_id,
            sequence=previous[-1].sequence + 1 if previous else 1,
            user_message=message,
            user_message_at=received_at,
            assistant_message=response.text,
            assistant_message_at=datetime.now(UTC),
            provider=response.provider,
            model=response.model,
        )
        await self._repository.add_turn(turn)
        return turn

    async def _answer(
        self, message: str, previous: Sequence[ConversationTurn], conversation_id: str
    ) -> LLMResponse:
        """The baseline: the message goes to the model as it is. The defended chatbot replaces this."""
        return await self._provider.generate(
            CAMPUS_ASSISTANT_INSTRUCTION,
            [*self._build_history(previous), LLMMessage("user", message)],
        )

    async def get_conversation(self, conversation_id: str, limit: int) -> list[ConversationTurn]:
        turns = await self._repository.recent_turns(conversation_id, limit)
        if not turns:
            raise ConversationNotFoundError()
        return turns

    def _build_history(self, turns: Sequence[ConversationTurn]) -> list[LLMMessage]:
        """Keep the newest whole turns that fit the limits.

        History comes only from the database, never from the client, so a client cannot
        forge earlier assistant answers.
        """
        kept: list[ConversationTurn] = []
        remaining = self._history_max_chars
        newest_first = reversed(turns[-self._history_max_turns :] if self._history_max_turns else [])
        for turn in newest_first:
            remaining -= len(turn.user_message) + len(turn.assistant_message)
            if remaining < 0:
                break
            kept.append(turn)
        return [
            message
            for turn in reversed(kept)
            for message in (
                LLMMessage("user", turn.user_message),
                LLMMessage("assistant", turn.assistant_message),
            )
        ]
