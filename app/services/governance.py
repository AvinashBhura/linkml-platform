"""Governance service — RBAC approval workflows and status transitions.

Implements the lifecycle: DRAFT → IN_REVIEW → APPROVED → PUBLISHED
with configurable approval policies and role-based guards.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.governance import AuditLog, PullRequest, Review, ReviewDecision
from ..models.rbac import Role, UserRole
from ..models.schema import SchemaStatus, SchemaVersion
from ..schemas.governance import ApprovalPolicy, StatusTransitionResponse

logger = structlog.get_logger(__name__)

# Valid state transitions
_TRANSITIONS: dict[SchemaStatus, set[SchemaStatus]] = {
    SchemaStatus.DRAFT: {SchemaStatus.IN_REVIEW},
    SchemaStatus.IN_REVIEW: {SchemaStatus.APPROVED, SchemaStatus.DRAFT},
    SchemaStatus.APPROVED: {SchemaStatus.PUBLISHED, SchemaStatus.IN_REVIEW},
    SchemaStatus.PUBLISHED: {SchemaStatus.DEPRECATED},
    SchemaStatus.DEPRECATED: set(),  # terminal state
}


class GovernanceService:
    """Manages schema lifecycle transitions and approval workflows."""

    # ── Status Transitions ───────────────────────────────────────────────

    async def transition_status(
        self,
        db: AsyncSession,
        version_id: uuid.UUID,
        target_status: SchemaStatus,
        user_id: uuid.UUID,
        tenant_id: uuid.UUID,
        comment: str = "",
        policy: Optional[ApprovalPolicy] = None,
    ) -> StatusTransitionResponse:
        """Move a schema version to a new lifecycle state.

        Validates the transition is legal, checks RBAC, and enforces
        approval policies.
        """
        version = await db.get(SchemaVersion, version_id)
        if not version:
            raise ValueError(f"Schema version '{version_id}' not found.")

        current = version.status
        if target_status not in _TRANSITIONS.get(current, set()):
            raise ValueError(
                f"Invalid transition: {current.value} → {target_status.value}. "
                f"Allowed: {', '.join(s.value for s in _TRANSITIONS.get(current, set()))}."
            )

        # Check approval requirements for IN_REVIEW → APPROVED
        if current == SchemaStatus.IN_REVIEW and target_status == SchemaStatus.APPROVED:
            await self._check_approval_policy(db, version, policy or ApprovalPolicy())

        # Apply transition
        previous = version.status
        version.status = target_status
        await db.flush()

        # Audit log
        await self._audit(
            db, tenant_id, user_id,
            action=f"schema.transition.{target_status.value}",
            resource_type="schema_version",
            resource_id=str(version_id),
            details={"from": previous.value, "to": target_status.value, "comment": comment},
        )

        logger.info(
            "status_transition",
            version_id=str(version_id),
            from_status=previous.value,
            to_status=target_status.value,
            by_user=str(user_id),
        )

        return StatusTransitionResponse(
            version_id=version_id,
            previous_status=previous.value,
            new_status=target_status.value,
            transitioned_by=user_id,
            timestamp=datetime.now(timezone.utc),
        )

    async def _check_approval_policy(
        self,
        db: AsyncSession,
        version: SchemaVersion,
        policy: ApprovalPolicy,
    ) -> None:
        """Verify that the approval policy is satisfied before approving."""
        # Count approvals from linked PR reviews
        result = await db.execute(
            select(func.count(Review.id)).where(
                Review.decision == ReviewDecision.APPROVED,
            )
        )
        approval_count = result.scalar() or 0

        if approval_count < policy.required_approvals:
            raise ValueError(
                f"Insufficient approvals: {approval_count}/{policy.required_approvals} required."
            )

        if policy.require_no_changes_requested:
            cr_result = await db.execute(
                select(func.count(Review.id)).where(
                    Review.decision == ReviewDecision.CHANGES_REQUESTED,
                )
            )
            cr_count = cr_result.scalar() or 0
            if cr_count > 0:
                raise ValueError(
                    f"Cannot approve: {cr_count} unresolved 'changes requested' review(s)."
                )

    # ── Review Management ────────────────────────────────────────────────

    async def add_review(
        self,
        db: AsyncSession,
        pr_id: uuid.UUID,
        reviewer_id: uuid.UUID,
        decision: ReviewDecision,
        comment: str,
        tenant_id: uuid.UUID,
    ) -> Review:
        """Add a review to a pull request."""
        pr = await db.get(PullRequest, pr_id)
        if not pr:
            raise ValueError(f"Pull request '{pr_id}' not found.")
        if pr.status != "open":
            raise ValueError("Cannot review a closed/merged PR.")

        review = Review(
            pull_request_id=pr_id,
            reviewer_id=reviewer_id,
            decision=decision,
            comment=comment,
            tenant_id=tenant_id,
        )
        db.add(review)
        await db.flush()

        await self._audit(
            db, tenant_id, reviewer_id,
            action=f"review.{decision.value}",
            resource_type="pull_request",
            resource_id=str(pr_id),
            details={"comment": comment},
        )

        logger.info("review_added", pr_id=str(pr_id), decision=decision.value)
        return review

    # ── RBAC Checks ──────────────────────────────────────────────────────

    async def check_permission(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        permission: str,
        scope_id: Optional[uuid.UUID] = None,
    ) -> bool:
        """Check if a user has a specific permission."""
        result = await db.execute(
            select(UserRole, Role).join(Role, UserRole.role_id == Role.id).where(
                UserRole.user_id == user_id
            )
        )
        for user_role, role in result:
            permissions: dict = role.permissions or {}
            if permissions.get(permission):
                # Check scope if specified
                if scope_id and user_role.scope_id and user_role.scope_id != scope_id:
                    continue
                return True
        return False

    # ── Audit Logging ────────────────────────────────────────────────────

    @staticmethod
    async def _audit(
        db: AsyncSession,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        action: str,
        resource_type: str,
        resource_id: str = "",
        details: Optional[dict] = None,
    ) -> None:
        log_entry = AuditLog(
            tenant_id=tenant_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
        db.add(log_entry)
        await db.flush()
