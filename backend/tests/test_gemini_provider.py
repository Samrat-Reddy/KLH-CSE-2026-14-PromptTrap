"""These run the real Google GenAI SDK against a fake network, so nothing is billed."""

import asyncio
import json

import httpx2
import pytest
from google import genai
from google.genai import types

from app.core import errors
from app.services.llm import LLMMessage, ProviderState, check_provider
from app.services.llm.gemini import GeminiProvider

pytestmark = pytest.mark.anyio

MESSAGES = [LLMMessage("user", "Hi"), LLMMessage("assistant", "Hello"), LLMMessage("user", "Bye")]


def make_provider(handler, timeout_seconds=10) -> GeminiProvider:
    client = genai.Client(
        api_key="test-key",
        vertexai=False,
        http_options=types.HttpOptions(async_client_args={"transport": httpx2.MockTransport(handler)}),
    )
    return GeminiProvider("test-key", "test-model", timeout_seconds, client=client)


def answer(text=None, finish_reason="STOP", **extra) -> httpx2.Response:
    parts = [{"text": text}] if text is not None else []
    candidate = {"content": {"role": "model", "parts": parts}, "finishReason": finish_reason}
    return httpx2.Response(200, json={"candidates": [candidate], **extra})


def api_error(code, status="ERROR", message="internal secret") -> httpx2.Response:
    return httpx2.Response(code, json={"error": {"code": code, "status": status, "message": message}})


async def test_request_and_answer():
    requests = []

    def handler(request):
        requests.append(request)
        return answer(" See you ")

    result = await make_provider(handler).generate("Be kind", MESSAGES)
    assert (result.text, result.provider, result.model) == ("See you", "gemini", "test-model")

    [request] = requests
    assert request.url.path.endswith("/models/test-model:generateContent")
    assert "test-key" not in str(request.url)
    body = json.loads(request.content)
    assert body["systemInstruction"]["parts"] == [{"text": "Be kind"}]
    assert [(c["role"], c["parts"][0]["text"]) for c in body["contents"]] == [
        ("user", "Hi"),
        ("model", "Hello"),
        ("user", "Bye"),
    ]


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (api_error(400, "INVALID_ARGUMENT", "API key not valid."), errors.LLMAuthenticationError),
        (api_error(400, "INVALID_ARGUMENT"), errors.LLMError),
        (api_error(403, "PERMISSION_DENIED"), errors.LLMAuthenticationError),
        (api_error(404, "NOT_FOUND"), errors.LLMModelNotFoundError),
        (api_error(429, "RESOURCE_EXHAUSTED"), errors.LLMRateLimitedError),
        (api_error(503, "UNAVAILABLE"), errors.LLMUnavailableError),
        (api_error(504, "DEADLINE_EXCEEDED"), errors.LLMTimeoutError),
        (answer(None), errors.LLMEmptyResponseError),
        (answer(None, "SAFETY"), errors.LLMBlockedError),
        (httpx2.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}), errors.LLMBlockedError),
    ],
)
async def test_failures(response, expected):
    with pytest.raises(errors.LLMError) as caught:
        await make_provider(lambda _: response).generate("s", MESSAGES)
    assert type(caught.value) is expected
    assert "secret" not in caught.value.message


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (httpx2.ConnectError("refused"), errors.LLMUnavailableError),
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


async def test_status_reads_metadata_only():
    paths = []

    def handler(request):
        paths.append((request.method, request.url.path))
        return httpx2.Response(200, json={"name": "models/test-model"})

    assert (await check_provider(make_provider(handler))).state == ProviderState.READY
    assert [method for method, _ in paths] == ["GET"]
    assert paths[0][1].endswith("/models/test-model")
