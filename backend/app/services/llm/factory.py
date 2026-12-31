"""Chooses the model provider from configuration.

This is the only place that knows which providers exist. To add one, implement
`LLMProvider` and add a branch here.
"""

from app.core.config import Settings
from app.services.llm.base import LLMProvider
from app.services.llm.gemini import GeminiProvider
from app.services.llm.ollama import OllamaProvider


def create_provider(settings: Settings) -> LLMProvider:
    """Build the configured provider.

    A missing model name or key does not raise here: the server still starts, and the
    provider reports the problem through its status and on the first chat request.
    """
    match settings.llm_provider:
        case "ollama":
            return OllamaProvider(
                base_url=settings.ollama_base_url,
                model=settings.ollama_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        case "gemini":
            key = settings.gemini_api_key
            return GeminiProvider(
                api_key=key.get_secret_value() if key else None,
                model=settings.gemini_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
