from typing import Literal

from pydantic import BaseModel

SearchMode = Literal["lexical", "hybrid"]
MatchSource = Literal["lexical", "semantic", "hybrid"]


class SearchSnippetPart(BaseModel):
    text: str
    matched: bool


class ProjectSearchHit(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    original_filename: str
    authors: list[str]
    publication_year: int | None
    page_id: str
    page_index: int
    page_number: int
    snippet: str
    snippet_parts: list[SearchSnippetPart]
    score: float
    match_type: MatchSource = "lexical"


class ProjectSearchResponse(BaseModel):
    project_id: str
    query: str
    mode: SearchMode = "lexical"
    total: int
    limit: int
    offset: int
    items: list[ProjectSearchHit]


class RebuildIndexResponse(BaseModel):
    project_id: str
    indexed_chunks: int
