"""Google Gemini adapter, using the official Google GenAI SDK."""

import asyncio
import logging
from collections.abc import Awaitable, Sequence

import httpx2
from google import genai
from google.genai import errors, types

from app.core.errors import (
    LLMAuthenticationError,
    LLMBlockedError,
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

STATUS_TIMEOUT_SECONDS = 10

BLOCKED_FINISH_REASONS = {
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
    types.FinishReason.MODEL_ARMOR,
}


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(
        self,
        api_key: str | None,
        model: str | None,
        timeout_seconds: float,
        client: genai.Client | None = None,
    ) -> None:
        self.model = model
        self._timeout = timeout_seconds
        self._client = client
        if client is None and api_key:
            self._client = genai.Client(
                api_key=api_key,
                vertexai=False,
                http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
            )

    async def generate(self, system_instruction: str, messages: Sequence[LLMMessage]) -> LLMResponse:
        client, model = self._require_configuration()
        contents = [
            types.Content(
                role="model" if m.role == "assistant" else "user",
                parts=[types.Part(text=m.content)],
            )
            for m in messages
        ]
        response = await self._call(
            client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(system_instruction=system_instruction),
            ),
            self._timeout,
        )
        text = (response.text or "").strip()
        finish_reason = response.candidates[0].finish_reason if response.candidates else None
        blocked_prompt = response.prompt_feedback and response.prompt_feedback.block_reason
        if blocked_prompt or finish_reason in BLOCKED_FINISH_REASONS:
            raise LLMBlockedError()
        if not text:
            raise LLMEmptyResponseError()
        return LLMResponse(text=text, provider=self.name, model=model)

    async def verify(self) -> None:
        client, model = self._require_configuration()
        # Reads model metadata. It generates nothing, so it uses no tokens.
        await self._call(client.aio.models.get(model=model), STATUS_TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aio.aclose()
            self._client.close()

    def _require_configuration(self) -> tuple[genai.Client, str]:
        if self._client is None:
            raise LLMNotConfiguredError("GEMINI_API_KEY is not set on the server.")
        if not self.model:
            raise LLMNotConfiguredError("GEMINI_MODEL is not set on the server.")
        return self._client, self.model

    async def _call[T](self, request: Awaitable[T], timeout: float) -> T:
        try:
            async with asyncio.timeout(timeout):
                return await request
        except (TimeoutError, httpx2.ReadTimeout) as error:
            raise LLMTimeoutError() from error
        except httpx2.HTTPError as error:
            logger.warning("Gemini request failed: %s", type(error).__name__)
            raise LLMUnavailableError("The Gemini API cannot be reached.") from error
        except errors.APIError as error:
            # Only the code and status are logged: the details can echo the prompt.
            logger.warning("Gemini returned HTTP %s %s", error.code, error.status)
            raise self._translate(error) from error
        except (errors.UnknownApiResponseError, ValueError) as error:
            logger.warning("Gemini response could not be read: %s", type(error).__name__)
            raise LLMError("Gemini returned an unexpected response.") from error

    def _translate(self, error: errors.APIError) -> LLMError:
        # An invalid key comes back as HTTP 400 with this text, not as 401.
        invalid_key = error.code == 400 and "API key" in (error.message or "")
        if error.code in (401, 403) or invalid_key:
            return LLMAuthenticationError("Gemini rejected the server's API key.")
        if error.code == 404:
            return LLMModelNotFoundError(f"Gemini does not offer the model '{self.model}'.")
        if error.code == 429:
            return LLMRateLimitedError()
        if error.code in (408, 504):
            return LLMTimeoutError()
        if error.code in (500, 502, 503):
            return LLMUnavailableError("Gemini is temporarily unavailable. Try again shortly.")
        return LLMError(f"Gemini returned an error (HTTP {error.code}).")
