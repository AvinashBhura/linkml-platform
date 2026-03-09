"""Tests for the Governance service — state machine and workflow validation."""

from __future__ import annotations

import pytest

from app.models.schema import SchemaStatus
from app.schemas.governance import ApprovalPolicy


class TestStatusTransitions:
    """Tests for valid/invalid governance state transitions."""

    def test_valid_transitions_from_draft(self):
        from app.services.governance import _TRANSITIONS
        assert SchemaStatus.IN_REVIEW in _TRANSITIONS[SchemaStatus.DRAFT]

    def test_invalid_transition_from_draft_to_published(self):
        from app.services.governance import _TRANSITIONS
        assert SchemaStatus.PUBLISHED not in _TRANSITIONS[SchemaStatus.DRAFT]

    def test_valid_transitions_from_in_review(self):
        from app.services.governance import _TRANSITIONS
        valid = _TRANSITIONS[SchemaStatus.IN_REVIEW]
        assert SchemaStatus.APPROVED in valid
        assert SchemaStatus.DRAFT in valid  # can reject back to draft

    def test_approved_can_publish(self):
        from app.services.governance import _TRANSITIONS
        assert SchemaStatus.PUBLISHED in _TRANSITIONS[SchemaStatus.APPROVED]

    def test_deprecated_is_terminal(self):
        from app.services.governance import _TRANSITIONS
        assert len(_TRANSITIONS[SchemaStatus.DEPRECATED]) == 0

    def test_published_can_deprecate(self):
        from app.services.governance import _TRANSITIONS
        assert SchemaStatus.DEPRECATED in _TRANSITIONS[SchemaStatus.PUBLISHED]


class TestApprovalPolicy:
    """Tests for approval policy validation."""

    def test_default_policy(self):
        policy = ApprovalPolicy()
        assert policy.required_approvals == 1
        assert policy.require_no_changes_requested is True
        assert policy.auto_publish_on_approval is False

    def test_custom_policy(self):
        policy = ApprovalPolicy(
            required_approvals=3,
            require_no_changes_requested=False,
            auto_publish_on_approval=True,
            allowed_approver_roles=["senior_reviewer"],
        )
        assert policy.required_approvals == 3
        assert policy.allowed_approver_roles == ["senior_reviewer"]

    def test_policy_min_approvals(self):
        with pytest.raises(Exception):  # Pydantic validation
            ApprovalPolicy(required_approvals=0)


class TestSchemaStatusEnum:
    """Verify enum consistency."""

    def test_all_statuses_have_transitions(self):
        from app.services.governance import _TRANSITIONS
        for status in SchemaStatus:
            assert status in _TRANSITIONS

    def test_lifecycle_path_exists(self):
        """Verify the full happy-path lifecycle is reachable."""
        from app.services.governance import _TRANSITIONS
        current = SchemaStatus.DRAFT
        path = [current]
        target_path = [
            SchemaStatus.DRAFT,
            SchemaStatus.IN_REVIEW,
            SchemaStatus.APPROVED,
            SchemaStatus.PUBLISHED,
        ]
        for target in target_path[1:]:
            assert target in _TRANSITIONS[current], (
                f"Cannot transition from {current.value} to {target.value}"
            )
            current = target
            path.append(current)
        assert path == target_path
