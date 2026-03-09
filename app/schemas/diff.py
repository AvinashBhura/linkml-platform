"""Pydantic contracts for the Semantic Diff Engine."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ChangeType(str, Enum):
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"


class ChangeSeverity(str, Enum):
    BREAKING = "breaking"
    NON_BREAKING = "non_breaking"
    INFO = "info"


class ElementType(str, Enum):
    CLASS = "class"
    SLOT = "slot"
    ENUM = "enum"
    TYPE = "type"
    PREFIX = "prefix"
    IMPORT = "import"
    SUBSET = "subset"
    MIXIN = "mixin"


class ChangeEntry(BaseModel):
    """A single semantic change between two schema versions."""

    element_type: ElementType
    element_name: str = Field(..., examples=["Person", "age", "GenderEnum"])
    change_type: ChangeType
    severity: ChangeSeverity
    field_name: Optional[str] = Field(
        default=None,
        description="The specific field that changed (for MODIFIED entries)",
        examples=["range", "required", "is_a"],
    )
    old_value: Optional[Any] = None
    new_value: Optional[Any] = None
    description: str = Field(default="", description="Human-readable change summary")


class SemanticDiffRequest(BaseModel):
    """Compare two LinkML YAML payloads."""
    source_yaml: str = Field(..., description="The 'before' schema YAML")
    target_yaml: str = Field(..., description="The 'after' schema YAML")


class SemanticDiffResult(BaseModel):
    """Structured result of comparing two LinkML schemas at AST level."""
    source_schema_name: Optional[str] = None
    target_schema_name: Optional[str] = None
    total_changes: int = 0
    breaking_changes: int = 0
    changes: list[ChangeEntry] = Field(default_factory=list)
    summary: str = Field(default="", description="Human-readable overall summary")

    @property
    def has_breaking_changes(self) -> bool:
        return self.breaking_changes > 0
