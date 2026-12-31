import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import LLMNotConfiguredError
from app.services.llm import LLMMessage, ProviderState, check_provider, create_provider
from app.services.llm.gemini import GeminiProvider
from app.services.llm.ollama import OllamaProvider


def make_settings(**values) -> Settings:
    return Settings(_env_file=None, **values)


def test_provider_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "some-model")
    provider = create_provider(make_settings())
    assert isinstance(provider, GeminiProvider)
    assert provider.model == "some-model"

    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "other-model")
    provider = create_provider(make_settings())
    assert isinstance(provider, OllamaProvider)
    assert provider.model == "other-model"


def test_unknown_provider_is_rejected():
    with pytest.raises(ValidationError):
        make_settings(llm_provider="something-else")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("values", "missing"),
    [
        ({"llm_provider": "ollama"}, "OLLAMA_MODEL"),
        ({"llm_provider": "gemini", "gemini_model": "m"}, "GEMINI_API_KEY"),
        ({"llm_provider": "gemini", "gemini_api_key": "k"}, "GEMINI_MODEL"),
    ],
)
async def test_missing_configuration_is_reported_not_guessed(values, missing):
    provider = create_provider(make_settings(**values))
    with pytest.raises(LLMNotConfiguredError, match=missing):
        await provider.generate("system", [LLMMessage("user", "Hi")])
    status = await check_provider(provider)
    assert status.state == ProviderState.NOT_CONFIGURED
    assert missing in status.detail
    await provider.aclose()


def test_secrets_are_hidden_when_settings_are_printed():
    settings = make_settings(gemini_api_key="key-123", mongodb_uri="mongodb://u:pass-123@host")
    assert "123" not in repr(settings)


def test_retrieval_cannot_be_enabled_yet():
    with pytest.raises(ValidationError, match="not implemented"):
        make_settings(retrieval_enabled=True)
