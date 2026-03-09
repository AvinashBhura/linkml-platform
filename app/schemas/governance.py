"""Pydantic contracts for governance — pull requests, reviews, approvals."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class PullRequestCreate(BaseModel):
    title: str = Field(..., max_length=512, examples=["Add Address class to Patient model"])
    description: str = Field(default="")
    source_branch_id: uuid.UUID
    target_branch_id: uuid.UUID


class PullRequestResponse(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    source_branch_id: uuid.UUID
    target_branch_id: uuid.UUID
    source_version_id: uuid.UUID
    status: str
    semantic_diff: Optional[dict] = None
    author_id: uuid.UUID
    created_at: datetime
    reviews: list["ReviewResponse"] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class ReviewCreate(BaseModel):
    decision: str = Field(
        ...,
        pattern=r"^(approved|changes_requested|commented)$",
        examples=["approved"],
    )
    comment: str = Field(default="")


class ReviewResponse(BaseModel):
    id: uuid.UUID
    pull_request_id: uuid.UUID
    reviewer_id: uuid.UUID
    decision: str
    comment: str
    created_at: datetime

    model_config = {"from_attributes": True}


class StatusTransitionRequest(BaseModel):
    """Request to move a schema version through the governance lifecycle."""
    version_id: uuid.UUID
    target_status: str = Field(
        ...,
        pattern=r"^(in_review|approved|published|deprecated)$",
        examples=["in_review"],
    )
    comment: str = Field(default="")


class StatusTransitionResponse(BaseModel):
    version_id: uuid.UUID
    previous_status: str
    new_status: str
    transitioned_by: uuid.UUID
    timestamp: datetime


class ApprovalPolicy(BaseModel):
    """Configurable approval policy for a project."""
    required_approvals: int = Field(default=1, ge=1, le=10)
    require_no_changes_requested: bool = True
    auto_publish_on_approval: bool = False
    allowed_approver_roles: list[str] = Field(default_factory=lambda: ["reviewer", "admin"])
