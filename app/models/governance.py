"""Governance models — approval workflows, reviews, and audit logging."""

from __future__ import annotations

import uuid
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TenantMixin, TimestampMixin


class ReviewDecision(str, PyEnum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    COMMENTED = "commented"


class PullRequest(Base, TenantMixin, TimestampMixin):
    """A request to merge one branch into another, with semantic diff and reviews."""

    __tablename__ = "pull_requests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, default="")
    source_branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_branches.id"), nullable=False
    )
    target_branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_branches.id"), nullable=False
    )
    source_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="open")  # open, merged, closed
    semantic_diff: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )

    # relationships
    reviews: Mapped[list["Review"]] = relationship(back_populates="pull_request", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<PullRequest {self.title[:40]} [{self.status}]>"


class Review(Base, TenantMixin, TimestampMixin):
    """Individual review on a pull request."""

    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pull_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pull_requests.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    decision: Mapped[ReviewDecision] = mapped_column(Enum(ReviewDecision), nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text, default="")

    # relationships
    pull_request: Mapped["PullRequest"] = relationship(back_populates="reviews")

    def __repr__(self) -> str:
        return f"<Review {self.decision.value}>"


class AuditLog(Base, TimestampMixin):
    """Immutable audit trail for every write operation."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), default=None)
    action: Mapped[str] = mapped_column(String(128), nullable=False)  # e.g. schema.create, pr.merge
    resource_type: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(256), default="")
    details: Mapped[Optional[dict]] = mapped_column(JSON, default=dict)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), default="")

    def __repr__(self) -> str:
        return f"<AuditLog {self.action} on {self.resource_type}>"
