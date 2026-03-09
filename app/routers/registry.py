"""Registry endpoints — schema discovery, search, crosswalks."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_db
from ..schemas.registry import (
    CrosswalkRequest,
    CrosswalkResponse,
    RegisterSchemaRequest,
    RegistrySearchRequest,
    RegistrySearchResponse,
)
from ..services.registry import RegistryService

router = APIRouter(prefix="/registry", tags=["Schema Registry"])

_registry = RegistryService()


@router.post("/search", response_model=RegistrySearchResponse)
async def search_schemas(
    body: RegistrySearchRequest,
    db: AsyncSession = Depends(get_db),
):
    """Search across registered schemas with faceted filtering.

    Supports text-based and optional embedding-based semantic search.
    """
    return await _registry.search_schemas(
        db,
        query=body.query,
        domain=body.domain,
        status=body.status,
        page=body.page,
        page_size=body.page_size,
    )


@router.post("/register")
async def register_schema(
    body: RegisterSchemaRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a schema version in the discovery index.

    Optionally publishes triples to the graph registry and generates
    embeddings for semantic search.
    """
    return await _registry.register_schema(
        db,
        version_id=body.version_id,
        publish_to_graph=body.publish_to_graph,
        generate_embeddings=body.generate_embeddings,
    )


@router.post("/crosswalks", response_model=CrosswalkResponse)
async def get_crosswalks(body: CrosswalkRequest):
    """Find semantically related classes across registered schemas."""
    return await _registry.get_crosswalks(
        class_name=body.class_name,
        schema_id=body.schema_id,
    )
