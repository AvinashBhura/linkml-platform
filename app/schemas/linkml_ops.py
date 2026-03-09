"""Pydantic contracts for LinkML schema operations — validation, generation, LSP."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Schema CRUD ──────────────────────────────────────────────────────────────


class SchemaProjectCreate(BaseModel):
    name: str = Field(..., max_length=255, examples=["Patient Demographics"])
    description: str = Field(default="", examples=["HL7 FHIR patient demographic model"])
    domain: str = Field(default="", max_length=128, examples=["healthcare"])


class SchemaProjectResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    domain: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SchemaVersionCreate(BaseModel):
    yaml_content: str = Field(
        ...,
        description="Raw LinkML YAML content",
        examples=[
            "id: https://example.org/person\nname: person\nclasses:\n  Person:\n    attributes:\n      name:\n        range: string"
        ],
    )
    version: str = Field(default="0.1.0", pattern=r"^\d+\.\d+\.\d+.*$")
    commit_message: str = Field(default="", examples=["Add age slot to Person"])


class SchemaVersionResponse(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    version: str
    status: str
    ast_hash: str
    commit_message: str
    author_id: uuid.UUID
    created_at: datetime
    s3_artifact_prefix: str

    model_config = {"from_attributes": True}


class BranchCreate(BaseModel):
    name: str = Field(..., max_length=128, pattern=r"^[a-zA-Z0-9_\-/]+$", examples=["feature/add-address"])
    from_branch: str = Field(default="main", description="Branch to fork from")


class BranchResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    is_default: bool
    head_version_id: Optional[uuid.UUID]
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Validation ───────────────────────────────────────────────────────────────


class ValidationRequest(BaseModel):
    yaml_content: str = Field(..., description="LinkML YAML to validate")
    data_content: Optional[str] = Field(
        default=None,
        description="Optional data payload to validate against the schema",
    )
    data_format: Optional[str] = Field(
        default="json",
        description="Format of data_content (json, yaml, csv)",
    )


class ValidationIssue(BaseModel):
    severity: str = Field(..., examples=["ERROR", "WARNING", "INFO"])
    message: str
    source_path: Optional[str] = Field(default=None, description="Dot-path to offending element")
    line: Optional[int] = None
    column: Optional[int] = None


class ValidationReport(BaseModel):
    is_valid: bool
    issue_count: int
    issues: list[ValidationIssue] = Field(default_factory=list)
    schema_name: Optional[str] = None
    elapsed_ms: float = 0.0


# ── Generators ───────────────────────────────────────────────────────────────


class GeneratorTarget(str, Enum):
    OWL = "owl"
    JSON_LD_CONTEXT = "json_ld_context"
    JSON_SCHEMA = "json_schema"
    GRAPHQL = "graphql"
    SQL_DDL = "sql_ddl"
    PYTHON = "python"
    MARKDOWN = "markdown"
    SHACL = "shacl"


class GenerateRequest(BaseModel):
    yaml_content: str = Field(..., description="LinkML YAML source")
    targets: list[GeneratorTarget] = Field(
        ...,
        min_length=1,
        description="Generator targets to produce",
    )
    async_mode: bool = Field(
        default=True,
        description="If true, return job IDs for async polling; else block and return results",
    )


class GeneratedArtifact(BaseModel):
    target: GeneratorTarget
    content: str = Field(default="", description="Generated artifact content (if sync)")
    content_type: str = Field(default="text/plain")


class GenerateResponse(BaseModel):
    """Response for sync generation."""
    artifacts: list[GeneratedArtifact] = Field(default_factory=list)
    elapsed_ms: float = 0.0


class GeneratorJobStatus(BaseModel):
    job_id: uuid.UUID
    target: str
    status: str  # pending, running, completed, failed
    result_url: Optional[str] = None
    error_message: Optional[str] = None


class GenerateAsyncResponse(BaseModel):
    """Response for async generation — returns job IDs to poll."""
    jobs: list[GeneratorJobStatus] = Field(default_factory=list)


# ── LSP / Autocomplete ──────────────────────────────────────────────────────


class CompletionRequest(BaseModel):
    yaml_content: str
    cursor_line: int = Field(..., ge=0)
    cursor_column: int = Field(..., ge=0)


class CompletionItem(BaseModel):
    label: str
    kind: str = Field(default="property", examples=["class", "slot", "property", "keyword"])
    detail: Optional[str] = None
    documentation: Optional[str] = None
    insert_text: str = ""


class CompletionResponse(BaseModel):
    items: list[CompletionItem] = Field(default_factory=list)


# ── Lint ─────────────────────────────────────────────────────────────────────


class LintFinding(BaseModel):
    rule: str = Field(..., examples=["no-missing-range", "required-description"])
    severity: str = Field(..., examples=["error", "warning", "info"])
    message: str
    element: Optional[str] = None
    path: Optional[str] = None


class LintReport(BaseModel):
    finding_count: int = 0
    findings: list[LintFinding] = Field(default_factory=list)
    schema_name: Optional[str] = None
