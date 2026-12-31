"""The interface that every model provider implements."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


@dataclass(frozen=True, slots=True)
class LLMMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str
    provider: str
    model: str


class ProviderState(StrEnum):
    READY = "ready"
    NOT_CONFIGURED = "not_configured"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    state: ProviderState
    detail: str | None = None


class LLMProvider(ABC):
    """A chat model.

    Implementations translate their own failures into `app.core.errors.LLMError`
    subclasses. Callers never see provider-specific types or exceptions.
    """

    name: str
    model: str | None

    @abstractmethod
    async def generate(self, system_instruction: str, messages: Sequence[LLMMessage]) -> LLMResponse:
        """Answer the last message, given the earlier ones. Raises `LLMError`."""

    @abstractmethod
    async def verify(self) -> None:
        """Check that the model can be used, without generating text. Raises `LLMError`."""

    @abstractmethod
    async def aclose(self) -> None:
        """Release network resources."""
