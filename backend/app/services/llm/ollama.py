"""Ollama adapter, using Ollama's local REST API."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Any

import httpx2

from app.core.errors import (
    LLMEmptyResponseError,
    LLMError,
    LLMModelNotFoundError,
    LLMNotConfiguredError,
    LLMRateLimitedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.services.llm.base import LLMMessage, LLMProvider, LLMResponse

logger = logging.getLogger(__name__)

STATUS_TIMEOUT_SECONDS = 5


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str | None,
        timeout_seconds: float,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self._timeout = timeout_seconds
        # trust_env=False: a system-wide HTTP proxy must not receive local traffic.
        self._client = httpx2.AsyncClient(
            base_url=base_url,
            timeout=httpx2.Timeout(timeout_seconds, connect=min(5, timeout_seconds)),
            transport=transport,
            trust_env=False,
        )

    async def generate(self, system_instruction: str, messages: Sequence[LLMMessage]) -> LLMResponse:
        model = self._require_model()
        payload = {
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_instruction},
                *({"role": m.role, "content": m.content} for m in messages),
            ],
        }
        data = await self._post("/api/chat", payload, self._timeout)
        message = data.get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise LLMEmptyResponseError()
        return LLMResponse(text=text.strip(), provider=self.name, model=model)

    async def verify(self) -> None:
        await self._post("/api/show", {"model": self._require_model()}, STATUS_TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._client.aclose()

    def _require_model(self) -> str:
        if not self.model:
            raise LLMNotConfiguredError("OLLAMA_MODEL is not set on the server.")
        return self.model

    async def _post(self, path: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
        try:
            # The HTTP client's timeouts apply to each read; this limits the whole call.
            async with asyncio.timeout(timeout):
                response = await self._client.post(path, json=payload)
        except (TimeoutError, httpx2.ReadTimeout) as error:
            raise LLMTimeoutError() from error
        except (httpx2.HTTPError, httpx2.InvalidURL) as error:
            logger.warning("Ollama request failed: %s", type(error).__name__)
            raise LLMUnavailableError("Ollama cannot be reached. Check that it is running.") from error

        if response.status_code == 404:
            raise LLMModelNotFoundError(
                f"Ollama does not have the model '{self.model}'. Pull it with: ollama pull {self.model}"
            )
        if response.status_code == 429:
            raise LLMRateLimitedError()
        if not response.is_success:
            logger.warning("Ollama returned HTTP %s", response.status_code)
            raise LLMError(f"Ollama returned an error (HTTP {response.status_code}).")
        try:
            data = response.json()
        except ValueError as error:
            raise LLMError("Ollama returned a response that is not valid JSON.") from error
        if not isinstance(data, dict):
            raise LLMError("Ollama returned an unexpected response.")
        return data
