"""Semantic diff endpoints — compare two LinkML schemas at AST level."""

from __future__ import annotations

from fastapi import APIRouter

from ..schemas.diff import SemanticDiffRequest, SemanticDiffResult
from ..services.semantic_diff import SemanticDiffService

router = APIRouter(prefix="/diff", tags=["Semantic Diff"])

_differ = SemanticDiffService()


@router.post("/", response_model=SemanticDiffResult)
async def compute_diff(body: SemanticDiffRequest):
    """Compare two LinkML YAML payloads and return structured semantic changes.

    Returns categorised changes at class, slot, enum, type, prefix, and
    import level with breaking-change detection.
    """
    return await _differ.diff(body.source_yaml, body.target_yaml)
