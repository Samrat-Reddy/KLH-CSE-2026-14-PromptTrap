"""Conversation storage that is thrown away with the object."""

from app.db.models import ConversationTurn
from app.db.repository import ConversationRepository


class ScratchConversationRepository(ConversationRepository):
    """Holds the conversation of one attack, so it never reaches the real conversations."""

    def __init__(self) -> None:
        self._turns: list[ConversationTurn] = []

    async def ping(self) -> None:
        pass

    async def recent_turns(self, conversation_id: str, limit: int) -> list[ConversationTurn]:
        return [turn for turn in self._turns if turn.conversation_id == conversation_id][-limit:]

    async def add_turn(self, turn: ConversationTurn) -> None:
        self._turns.append(turn)
