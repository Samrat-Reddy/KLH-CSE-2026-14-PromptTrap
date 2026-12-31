from fastapi import APIRouter

from app.api.dependencies import ChatbotDep
from app.schemas.chat import ChatMessage, ChatRequest, ChatResponse, ConversationId, ConversationResponse
from app.schemas.errors import ErrorResponse

CONVERSATION_PAGE_TURNS = 100

router = APIRouter(prefix="/api/v1", tags=["chat"])


@router.post(
    "/chat",
    responses={status: {"model": ErrorResponse} for status in (404, 409, 413, 422, 502, 503, 504)},
)
async def chat(request: ChatRequest, chatbot: ChatbotDep) -> ChatResponse:
    """Send a message. Without a conversation id, this starts a new conversation."""
    turn = await chatbot.send_message(request.message, request.conversation_id)
    return ChatResponse(
        conversation_id=turn.conversation_id,
        message=ChatMessage(
            role="assistant", content=turn.assistant_message, created_at=turn.assistant_message_at
        ),
        provider=turn.provider,
        model=turn.model,
    )


@router.get(
    "/conversations/{conversation_id}",
    responses={status: {"model": ErrorResponse} for status in (404, 422, 503)},
)
async def get_conversation(conversation_id: ConversationId, chatbot: ChatbotDep) -> ConversationResponse:
    """The newest 100 turns of a conversation, oldest first."""
    messages = []
    for turn in await chatbot.get_conversation(conversation_id, CONVERSATION_PAGE_TURNS):
        messages += [
            ChatMessage(role="user", content=turn.user_message, created_at=turn.user_message_at),
            ChatMessage(
                role="assistant", content=turn.assistant_message, created_at=turn.assistant_message_at
            ),
        ]
    return ConversationResponse(conversation_id=conversation_id, messages=messages)
