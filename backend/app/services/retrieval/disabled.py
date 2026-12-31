"""Placeholder used until the ChromaDB implementation exists.

It fails loudly instead of returning an empty list: "nothing found" and "retrieval does
not exist yet" are different answers.
"""

from collections.abc import Sequence

from app.core.errors import RetrievalDisabledError
from app.schemas.retrieval import CampusDocument, RetrievalQuery, RetrievedDocument
from app.services.retrieval.base import RetrievalService


class DisabledRetrievalService(RetrievalService):
    state = "disabled"

    async def add_documents(self, documents: Sequence[CampusDocument]) -> None:
        raise RetrievalDisabledError()

    async def search(self, query: RetrievalQuery) -> list[RetrievedDocument]:
        raise RetrievalDisabledError()
