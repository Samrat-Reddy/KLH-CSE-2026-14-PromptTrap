"""Provider-independent status check."""

from app.core.errors import LLMError, LLMNotConfiguredError
from app.services.llm.base import LLMProvider, ProviderState, ProviderStatus


async def check_provider(provider: LLMProvider) -> ProviderStatus:
    try:
        await provider.verify()
    except LLMNotConfiguredError as error:
        return ProviderStatus(ProviderState.NOT_CONFIGURED, error.message)
    except LLMError as error:
        return ProviderStatus(ProviderState.UNAVAILABLE, error.message)
    return ProviderStatus(ProviderState.READY)
