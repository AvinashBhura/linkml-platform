"""Pydantic contracts for the enterprise schema registry & discovery."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Search / Discovery ───────────────────────────────────────────────────────


class RegistrySearchRequest(BaseModel):
    query: str = Field(default="", description="Free-text or semantic search query")
    domain: Optional[str] = Field(default=None, examples=["healthcare", "finance"])
    status: Optional[str] = Field(default=None, examples=["published", "approved"])
    owner_id: Optional[uuid.UUID] = None
    tags: list[str] = Field(default_factory=list)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    use_semantic_search: bool = Field(
        default=False,
        description="Use embedding-based similarity search instead of text match",
    )


class RegistrySearchHit(BaseModel):
    schema_id: uuid.UUID
    project_name: str
    version: str
    domain: str
    status: str
    description: str
    score: float = Field(default=0.0, description="Relevance score")
    matched_classes: list[str] = Field(default_factory=list)
    matched_slots: list[str] = Field(default_factory=list)


class RegistrySearchResponse(BaseModel):
    total: int
    page: int
    page_size: int
    hits: list[RegistrySearchHit] = Field(default_factory=list)


# ── Crosswalks / Mappings ────────────────────────────────────────────────────


class CrosswalkEntry(BaseModel):
    source_schema: str
    source_element: str
    target_schema: str
    target_element: str
    mapping_type: str = Field(
        ...,
        examples=["exact_match", "close_match", "broad_match", "narrow_match", "related_match"],
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class CrosswalkRequest(BaseModel):
    class_name: str = Field(..., examples=["Person"])
    schema_id: Optional[uuid.UUID] = None
    max_results: int = Field(default=50, ge=1, le=200)


class CrosswalkResponse(BaseModel):
    element: str
    crosswalks: list[CrosswalkEntry] = Field(default_factory=list)


# ── Schema Registration ─────────────────────────────────────────────────────


class RegisterSchemaRequest(BaseModel):
    version_id: uuid.UUID
    publish_to_graph: bool = Field(
        default=True,
        description="Push class/slot triples to the graph registry (Neptune/SPARQL)",
    )
    generate_embeddings: bool = Field(
        default=False,
        description="Generate embeddings for semantic search indexing",
    )
