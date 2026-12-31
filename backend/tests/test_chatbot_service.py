import asyncio

import pytest

from app.core.errors import (
    ConversationConflictError,
    ConversationNotFoundError,
    LLMTimeoutError,
    MessageTooLongError,
)
from app.services.chatbot import ChatbotService
from app.services.chatbot.prompts import CAMPUS_ASSISTANT_INSTRUCTION
from app.services.llm import LLMMessage

pytestmark = pytest.mark.anyio


@pytest.fixture
def make_service(provider, repository):
    def make(**limits):
        defaults = {"max_message_chars": 100, "history_max_turns": 10, "history_max_chars": 1000}
        return ChatbotService(provider, repository, **(defaults | limits))

    return make


async def test_first_message(make_service, provider, repository):
    turn = await make_service().send_message("Hi")
    assert provider.calls == [(CAMPUS_ASSISTANT_INSTRUCTION, [LLMMessage("user", "Hi")])]
    assert repository.turns == [turn]
    assert turn.sequence == 1
    assert (turn.provider, turn.model) == ("fake", "fake-model")
    assert turn.user_message_at <= turn.assistant_message_at


async def test_history_is_sent_in_order(make_service, provider):
    service = make_service()
    provider.reply = "one"
    first = await service.send_message("1")
    provider.reply = "two"
    second = await service.send_message("2", first.conversation_id)
    await service.send_message("3", first.conversation_id)
    assert second.sequence == 2
    assert provider.calls[-1][1] == [
        LLMMessage("user", "1"),
        LLMMessage("assistant", "one"),
        LLMMessage("user", "2"),
        LLMMessage("assistant", "two"),
        LLMMessage("user", "3"),
    ]


async def test_conversations_do_not_mix(make_service, provider):
    service = make_service()
    first = await service.send_message("private to the first")
    second = await service.send_message("Hi")
    assert first.conversation_id != second.conversation_id
    assert provider.calls[-1][1] == [LLMMessage("user", "Hi")]


@pytest.mark.parametrize(
    ("limits", "expected"),
    [
        ({"history_max_turns": 1}, ["u3", "ok", "u4"]),
        ({"history_max_turns": 0}, ["u4"]),
        ({"history_max_chars": 8}, ["u2", "ok", "u3", "ok", "u4"]),
        ({"history_max_chars": 7}, ["u3", "ok", "u4"]),
        ({"history_max_chars": 0}, ["u4"]),
    ],
)
async def test_history_limits_drop_the_oldest_turns(make_service, provider, limits, expected):
    service = make_service(**limits)
    provider.reply = "ok"
    turn = await service.send_message("u1")
    for text in ("u2", "u3", "u4"):
        turn = await service.send_message(text, turn.conversation_id)
    assert turn.sequence == 4
    assert [m.content for m in provider.calls[-1][1]] == expected


async def test_message_too_long(make_service, provider):
    with pytest.raises(MessageTooLongError):
        await make_service(max_message_chars=3).send_message("four")
    assert provider.calls == []


async def test_unknown_conversation(make_service, provider):
    with pytest.raises(ConversationNotFoundError):
        await make_service().send_message("Hi", "0" * 32)
    assert provider.calls == []


async def test_failed_answer_saves_nothing(make_service, provider, repository):
    provider.error = LLMTimeoutError()
    with pytest.raises(LLMTimeoutError):
        await make_service().send_message("Hi")
    assert repository.turns == []


async def test_simultaneous_messages_cannot_overwrite_each_other(make_service, provider, repository):
    service = make_service()
    first = await service.send_message("1")
    generate = provider.generate

    async def slow_generate(*args):
        await asyncio.sleep(0.01)
        return await generate(*args)

    provider.generate = slow_generate
    results = await asyncio.gather(
        service.send_message("2a", first.conversation_id),
        service.send_message("2b", first.conversation_id),
        return_exceptions=True,
    )
    assert sum(isinstance(r, ConversationConflictError) for r in results) == 1
    assert [t.sequence for t in repository.turns] == [1, 2]
