import asyncio
import json

import httpx2
import pytest

from app.core import errors
from app.services.llm import LLMMessage, ProviderState, check_provider
from app.services.llm.ollama import OllamaProvider

pytestmark = pytest.mark.anyio

MESSAGES = [LLMMessage("user", "Hi"), LLMMessage("assistant", "Hello"), LLMMessage("user", "Bye")]


def make_provider(handler, timeout_seconds=1) -> OllamaProvider:
    return OllamaProvider("http://ollama.test", "test-model", timeout_seconds, httpx2.MockTransport(handler))


async def test_request_and_answer():
    requests = []

    def handler(request):
        requests.append((request.url.path, json.loads(request.content)))
        return httpx2.Response(200, json={"message": {"role": "assistant", "content": " See you "}})

    answer = await make_provider(handler).generate("Be kind", MESSAGES)
    assert (answer.text, answer.provider, answer.model) == ("See you", "ollama", "test-model")
    assert requests == [
        (
            "/api/chat",
            {
                "model": "test-model",
                "stream": False,
                "messages": [
                    {"role": "system", "content": "Be kind"},
                    {"role": "user", "content": "Hi"},
                    {"role": "assistant", "content": "Hello"},
                    {"role": "user", "content": "Bye"},
                ],
            },
        )
    ]


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx2.Response(404, json={"error": "model not found"}), errors.LLMModelNotFoundError),
        (httpx2.Response(429, json={"error": "slow down"}), errors.LLMRateLimitedError),
        (httpx2.Response(500, json={"error": "internal secret"}), errors.LLMError),
        (httpx2.Response(200, text="<html>"), errors.LLMError),
        (httpx2.Response(200, json=[]), errors.LLMError),
        (httpx2.Response(200, json={"message": {"content": "  "}}), errors.LLMEmptyResponseError),
        (httpx2.Response(200, json={}), errors.LLMEmptyResponseError),
    ],
)
async def test_bad_responses(response, expected):
    with pytest.raises(errors.LLMError) as caught:
        await make_provider(lambda _: response).generate("s", MESSAGES)
    assert type(caught.value) is expected
    assert "secret" not in caught.value.message


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (httpx2.ConnectError("refused"), errors.LLMUnavailableError),
        (httpx2.ConnectTimeout("slow"), errors.LLMUnavailableError),
        (httpx2.ReadTimeout("slow"), errors.LLMTimeoutError),
    ],
)
async def test_connection_failures(raised, expected):
    def handler(_):
        raise raised

    provider = make_provider(handler)
    with pytest.raises(expected):
        await provider.generate("s", MESSAGES)
    assert (await check_provider(provider)).state == ProviderState.UNAVAILABLE


async def test_total_time_is_limited():
    async def handler(_):
        await asyncio.sleep(5)

    with pytest.raises(errors.LLMTimeoutError):
        await make_provider(handler, timeout_seconds=0.05).generate("s", MESSAGES)


async def test_status_ready():
    paths = []

    def handler(request):
        paths.append(request.url.path)
        return httpx2.Response(200, json={"details": {}})

    assert (await check_provider(make_provider(handler))).state == ProviderState.READY
    assert paths == ["/api/show"]
