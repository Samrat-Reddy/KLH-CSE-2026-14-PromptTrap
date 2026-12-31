"""Creates the FastAPI application and connects its parts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.error_handlers import register_error_handlers
from app.api.middleware import RequestSizeLimitMiddleware, UnexpectedErrorMiddleware
from app.api.routes import attacks, chat, comparison, defense, evaluation, health
from app.core.config import Settings, get_settings
from app.db.mongo import (
    ATTACK_COLLECTION,
    COLLECTION,
    DATASET_COLLECTION,
    DECISION_COLLECTION,
    DEFENDED_COLLECTION,
    EXPERIMENT_COLLECTION,
    TRIAL_COLLECTION,
    MongoAttackResultRepository,
    MongoConversationRepository,
    MongoDefenseRepository,
    MongoEvaluationRepository,
    create_client,
)
from app.db.repository import (
    AttackResultRepository,
    ConversationRepository,
    DefenseRepository,
    EvaluationRepository,
)
from app.services.chatbot import ChatbotService, DefendedChatbotService
from app.services.defense import DefenseEngine, DefensePolicy
from app.services.evaluation import EvaluationService, load_datasets
from app.services.llm import LLMProvider, create_provider
from app.services.redteam import ComparisonService, RedTeamService, load_dataset
from app.services.redteam.comparison import Record
from app.services.retrieval import DisabledRetrievalService


def create_app(
    settings: Settings | None = None,
    provider: LLMProvider | None = None,
    repository: ConversationRepository | None = None,
    attack_results: AttackResultRepository | None = None,
    defense_records: DefenseRepository | None = None,
    evaluation_records: EvaluationRepository | None = None,
) -> FastAPI:
    """Build the application. Tests pass their own provider and repositories."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # A broken dataset stops the server here, with a message that names the problem.
        dataset = load_dataset(settings.attack_dataset_path)
        evaluation_datasets = load_datasets(settings.evaluation_dataset_dir, dataset)
        stores = (repository, attack_results, defense_records, evaluation_records)
        client = None if all(stores) else create_client(settings)
        llm = provider or create_provider(settings)
        conversations = repository or MongoConversationRepository(
            client[settings.mongodb_database][COLLECTION]
        )
        results = attack_results or MongoAttackResultRepository(
            client[settings.mongodb_database][ATTACK_COLLECTION]
        )

        defense_store = defense_records or MongoDefenseRepository(
            client[settings.mongodb_database][DECISION_COLLECTION],
            client[settings.mongodb_database][DEFENDED_COLLECTION],
        )
        evaluation_store = evaluation_records or MongoEvaluationRepository(
            client[settings.mongodb_database][EXPERIMENT_COLLECTION],
            client[settings.mongodb_database][TRIAL_COLLECTION],
            client[settings.mongodb_database][DATASET_COLLECTION],
        )
        engine = DefenseEngine(DefensePolicy(settings.defense_medium_action, settings.defense_high_action))
        limits = {
            "max_message_chars": settings.max_message_chars,
            "history_max_turns": settings.history_max_turns,
            "history_max_chars": settings.history_max_chars,
        }

        def create_chatbot(store: ConversationRepository) -> ChatbotService:
            return ChatbotService(llm, store, **limits)

        def create_attacked_chatbot(store: ConversationRepository, record: Record) -> ChatbotService:
            return DefendedChatbotService(llm, store, engine=engine, source="attack", record=record, **limits)

        chatbot = create_chatbot(conversations)
        if settings.defense_chat_enabled:
            chatbot = DefendedChatbotService(
                llm,
                conversations,
                engine=engine,
                source="chat",
                record=defense_store.add_decision,
                **limits,
            )

        app.state.settings = settings
        app.state.provider = llm
        app.state.repository = conversations
        app.state.retrieval = DisabledRetrievalService()
        app.state.chatbot = chatbot
        app.state.red_team = RedTeamService(dataset, llm, create_chatbot, results)
        app.state.defense = engine
        app.state.comparison = ComparisonService(
            app.state.red_team, llm, create_attacked_chatbot, engine.policy, results, defense_store
        )
        app.state.evaluation = EvaluationService(
            evaluation_datasets, llm, engine.policy, limits, evaluation_store
        )
        try:
            yield
        finally:
            await app.state.evaluation.aclose()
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
    app.include_router(comparison.router)
    app.include_router(defense.router)
    app.include_router(evaluation.router)
    return app


app = create_app()
