import asyncio

from fastapi import APIRouter

from app import __version__
from app.api.dependencies import ProviderDep, RepositoryDep, RetrievalDep, SettingsDep
from app.core.errors import DatabaseUnavailableError
from app.db.repository import ConversationRepository
from app.schemas.health import HealthResponse, LLMStatus, StatusResponse
from app.services.llm import check_provider

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> HealthResponse:
    """Whether the server itself runs. It does not check MongoDB or the model."""
    return HealthResponse(service="prompttrap-backend", version=__version__)


@router.get("/api/v1/status")
async def status(
    settings: SettingsDep, provider: ProviderDep, repository: RepositoryDep, retrieval: RetrievalDep
) -> StatusResponse:
    """Whether the services that the chatbot depends on are usable."""
    llm, database_ready = await asyncio.gather(check_provider(provider), _is_ready(repository))
    return StatusResponse(
        llm=LLMStatus(provider=provider.name, model=provider.model, state=llm.state.value, detail=llm.detail),
        database="ready" if database_ready else "unavailable",
        retrieval=retrieval.state,
        max_message_chars=settings.max_message_chars,
    )


async def _is_ready(repository: ConversationRepository) -> bool:
    try:
        await repository.ping()
    except DatabaseUnavailableError:
        return False
    return True
