"""The boundary between the chatbot and the campus knowledge base."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Literal

from app.schemas.retrieval import CampusDocument, RetrievalQuery, RetrievedDocument


class RetrievalService(ABC):
    state: Literal["disabled"]

    @abstractmethod
    async def add_documents(self, documents: Sequence[CampusDocument]) -> None:
        """Index documents."""

    @abstractmethod
    async def search(self, query: RetrievalQuery) -> list[RetrievedDocument]:
        """Return the documents closest to the query, best first."""
