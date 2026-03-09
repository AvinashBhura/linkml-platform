"""Validation endpoints — schema and data validation."""

from __future__ import annotations

from fastapi import APIRouter

from ..schemas.linkml_ops import LintReport, ValidationReport, ValidationRequest
from ..services.linkml_engine import LinkMLEngineService

router = APIRouter(prefix="/validate", tags=["Validation"])

_engine = LinkMLEngineService()


@router.post("/schema", response_model=ValidationReport)
async def validate_schema(body: ValidationRequest):
    """Validate a LinkML YAML schema and return a structured report.

    Performs both syntactic parsing and extended structural validation.
    """
    return await _engine.validate_schema(body.yaml_content)


@router.post("/lint", response_model=LintReport)
async def lint_schema(body: ValidationRequest):
    """Run linting rules on a LinkML schema."""
    return await _engine.lint_schema(body.yaml_content)
