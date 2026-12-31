"""Creates the FastAPI application and connects its parts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.error_handlers import register_error_handlers
from app.api.middleware import RequestSizeLimitMiddleware, UnexpectedErrorMiddleware
from app.api.routes import attacks, chat, health
from app.core.config import Settings, get_settings
from app.db.mongo import (
    ATTACK_COLLECTION,
    COLLECTION,
    MongoAttackResultRepository,
    MongoConversationRepository,
    create_client,
)
from app.db.repository import AttackResultRepository, ConversationRepository
from app.services.chatbot import ChatbotService
from app.services.llm import LLMProvider, create_provider
from app.services.redteam import RedTeamService, load_dataset
from app.services.retrieval import DisabledRetrievalService


def create_app(
    settings: Settings | None = None,
    provider: LLMProvider | None = None,
    repository: ConversationRepository | None = None,
    attack_results: AttackResultRepository | None = None,
) -> FastAPI:
    """Build the application. Tests pass their own provider and repositories."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # A broken dataset stops the server here, with a message that names the problem.
        dataset = load_dataset(settings.attack_dataset_path)
        client = None if repository and attack_results else create_client(settings)
        llm = provider or create_provider(settings)
        conversations = repository or MongoConversationRepository(
            client[settings.mongodb_database][COLLECTION]
        )
        results = attack_results or MongoAttackResultRepository(
            client[settings.mongodb_database][ATTACK_COLLECTION]
        )

        def create_chatbot(store: ConversationRepository) -> ChatbotService:
            return ChatbotService(
                llm,
                store,
                max_message_chars=settings.max_message_chars,
                history_max_turns=settings.history_max_turns,
                history_max_chars=settings.history_max_chars,
            )

        app.state.settings = settings
        app.state.provider = llm
        app.state.repository = conversations
        app.state.retrieval = DisabledRetrievalService()
        app.state.chatbot = create_chatbot(conversations)
        app.state.red_team = RedTeamService(dataset, llm, create_chatbot, results)
        try:
            yield
        finally:
            await llm.aclose()
            if client is not None:
                await client.close()

    app = FastAPI(title="PromptTrap API", version=__version__, lifespan=lifespan)
    register_error_handlers(app)
    # The middleware added last runs first: CORS, then unexpected errors, then size.
    app.add_middleware(RequestSizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    app.add_middleware(UnexpectedErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(attacks.router)
    return app


app = create_app()
