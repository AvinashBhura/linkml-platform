"""Generator endpoints — compile LinkML into downstream artifacts."""

from __future__ import annotations

from fastapi import APIRouter

from ..schemas.linkml_ops import (
    CompletionRequest,
    CompletionResponse,
    GenerateRequest,
    GenerateResponse,
)
from ..services.linkml_engine import LinkMLEngineService

router = APIRouter(prefix="/generate", tags=["Generators"])

_engine = LinkMLEngineService()


@router.post("/", response_model=GenerateResponse)
async def generate_artifacts(body: GenerateRequest):
    """Generate downstream artifacts from a LinkML schema.

    Supports OWL, JSON-LD Context, JSON Schema, GraphQL, SQL DDL,
    Python, Markdown, and SHACL targets.
    """
    return await _engine.generate_multiple(body.yaml_content, body.targets)


@router.post("/completions", response_model=CompletionResponse)
async def get_completions(body: CompletionRequest):
    """Return LSP-style autocomplete suggestions for LinkML YAML editing."""
    return await _engine.get_completion_items(
        body.yaml_content, body.cursor_line, body.cursor_column
    )
