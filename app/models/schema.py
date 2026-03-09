"""Schema project, branch, and version models — the core data model for
versioned LinkML schema management.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TenantMixin, TimestampMixin


class SchemaStatus(str, PyEnum):
    """Lifecycle state of a schema version."""
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    PUBLISHED = "published"
    DEPRECATED = "deprecated"


class GeneratorType(str, PyEnum):
    """Supported LinkML generator targets."""
    OWL = "owl"
    JSON_LD_CONTEXT = "json_ld_context"
    JSON_SCHEMA = "json_schema"
    GRAPHQL = "graphql"
    SQL_DDL = "sql_ddl"
    PYTHON = "python"
    MARKDOWN = "markdown"
    SHACL = "shacl"


class SchemaProject(Base, TenantMixin, TimestampMixin):
    """Top-level container grouping branches of a LinkML schema."""

    __tablename__ = "schema_projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_project_tenant_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, default="")
    domain: Mapped[Optional[str]] = mapped_column(String(128), default="")

    # relationships
    branches: Mapped[list["SchemaBranch"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<SchemaProject {self.name}>"


class SchemaBranch(Base, TenantMixin, TimestampMixin):
    """A named branch within a schema project (like Git branches)."""

    __tablename__ = "schema_branches"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_branch_project_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="main")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    head_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id"), default=None
    )

    # relationships
    project: Mapped["SchemaProject"] = relationship(back_populates="branches")
    head_version: Mapped[Optional["SchemaVersion"]] = relationship(
        foreign_keys=[head_version_id], lazy="joined"
    )

    def __repr__(self) -> str:
        return f"<SchemaBranch {self.name}>"


class SchemaVersion(Base, TenantMixin, TimestampMixin):
    """Immutable snapshot of a LinkML schema at a point in time."""

    __tablename__ = "schema_versions"
    __table_args__ = (
        Index("ix_version_branch", "branch_id", "version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_branches.id", ondelete="CASCADE"), nullable=False
    )
    parent_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id"), default=None
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="0.1.0")
    yaml_content: Mapped[str] = mapped_column(Text, nullable=False)
    ast_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    commit_message: Mapped[Optional[str]] = mapped_column(Text, default="")
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    status: Mapped[SchemaStatus] = mapped_column(
        Enum(SchemaStatus), default=SchemaStatus.DRAFT, nullable=False
    )
    s3_artifact_prefix: Mapped[Optional[str]] = mapped_column(String(1024), default="")
    generator_outputs: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)

    def __repr__(self) -> str:
        return f"<SchemaVersion {self.version} [{self.status.value}]>"


class GeneratorJob(Base, TenantMixin, TimestampMixin):
    """Tracks async artifact generation jobs."""

    __tablename__ = "generator_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id", ondelete="CASCADE"), nullable=False
    )
    generator_type: Mapped[GeneratorType] = mapped_column(Enum(GeneratorType), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending, running, completed, failed
    result_url: Mapped[Optional[str]] = mapped_column(String(1024), default="")
    error_message: Mapped[Optional[str]] = mapped_column(Text, default="")

    def __repr__(self) -> str:
        return f"<GeneratorJob {self.generator_type.value} [{self.status}]>"
