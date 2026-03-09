"""Governance endpoints — approval workflows, reviews, and status transitions."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_current_user_id, get_db
from ..models.governance import ReviewDecision
from ..models.schema import SchemaStatus
from ..schemas.governance import (
    ReviewCreate,
    ReviewResponse,
    StatusTransitionRequest,
    StatusTransitionResponse,
)
from ..services.governance import GovernanceService

router = APIRouter(prefix="/governance", tags=["Governance"])

_gov = GovernanceService()


@router.post("/transition", response_model=StatusTransitionResponse)
async def transition_status(
    body: StatusTransitionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Transition a schema version through the governance lifecycle.

    Valid transitions: DRAFT → IN_REVIEW → APPROVED → PUBLISHED → DEPRECATED
    """
    tenant_id: uuid.UUID = getattr(request.state, "tenant_id", uuid.uuid4())
    try:
        target = SchemaStatus(body.target_status)
        result = await _gov.transition_status(
            db, body.version_id, target, user_id, tenant_id, body.comment
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/reviews/{pr_id}", response_model=ReviewResponse, status_code=201)
async def add_review(
    pr_id: uuid.UUID,
    body: ReviewCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Add a review to a pull request."""
    tenant_id: uuid.UUID = getattr(request.state, "tenant_id", uuid.uuid4())
    try:
        review = await _gov.add_review(
            db, pr_id, user_id,
            ReviewDecision(body.decision),
            body.comment, tenant_id,
        )
        return review
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
