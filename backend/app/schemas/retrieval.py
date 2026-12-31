"""Documents for the campus knowledge base (used by a later phase)."""

from pydantic import BaseModel, Field


class CampusDocument(BaseModel):
    """A chunk of a real campus document, ready to be indexed."""

    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source: str = Field(min_length=1, description="Where the text comes from, such as a file name or URL.")
    title: str | None = None


class RetrievalQuery(BaseModel):
    text: str = Field(min_length=1)
    top_k: int = Field(default=4, ge=1, le=20)


class RetrievedDocument(BaseModel):
    document: CampusDocument
    distance: float = Field(description="Distance from the query. Lower is more similar.")
