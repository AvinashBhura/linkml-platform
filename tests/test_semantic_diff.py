"""Tests for the Semantic Diff Engine."""

from __future__ import annotations

import pytest

from app.schemas.diff import ChangeSeverity, ChangeType, ElementType
from app.services.semantic_diff import SemanticDiffService

from .conftest import MINIMAL_SCHEMA, SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2


@pytest.fixture
def differ():
    return SemanticDiffService()


class TestSemanticDiffBasic:
    """Basic diff scenarios."""

    @pytest.mark.asyncio
    async def test_identical_schemas_no_changes(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V1)
        assert result.total_changes == 0
        assert result.breaking_changes == 0
        assert result.summary == "No semantic changes detected."

    @pytest.mark.asyncio
    async def test_schema_names_captured(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        assert result.source_schema_name == "test_schema"
        assert result.target_schema_name == "test_schema"


class TestClassDiffing:
    """Tests for class-level change detection."""

    @pytest.mark.asyncio
    async def test_class_added(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        added_classes = [
            c for c in result.changes
            if c.element_type == ElementType.CLASS
            and c.change_type == ChangeType.ADDED
        ]
        names = {c.element_name for c in added_classes}
        assert "Organization" in names

    @pytest.mark.asyncio
    async def test_class_removed_is_breaking(self, differ):
        # V2 -> V1: Organization is "removed"
        result = await differ.diff(SAMPLE_SCHEMA_V2, SAMPLE_SCHEMA_V1)
        removed = [
            c for c in result.changes
            if c.element_type == ElementType.CLASS
            and c.change_type == ChangeType.REMOVED
        ]
        assert len(removed) > 0
        assert all(c.severity == ChangeSeverity.BREAKING for c in removed)

    @pytest.mark.asyncio
    async def test_class_description_modified(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        desc_changes = [
            c for c in result.changes
            if c.element_type == ElementType.CLASS
            and c.field_name == "description"
        ]
        assert len(desc_changes) > 0
        assert desc_changes[0].severity == ChangeSeverity.NON_BREAKING


class TestSlotDiffing:
    """Tests for slot-level change detection."""

    @pytest.mark.asyncio
    async def test_attribute_added(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        added_slots = [
            c for c in result.changes
            if c.element_type == ElementType.SLOT
            and c.change_type == ChangeType.ADDED
        ]
        names = {c.element_name for c in added_slots}
        assert "Person.phone" in names

    @pytest.mark.asyncio
    async def test_required_changed_is_breaking(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        required_changes = [
            c for c in result.changes
            if c.field_name == "required"
            and c.element_type == ElementType.SLOT
        ]
        # Age was made required in V2
        assert len(required_changes) > 0
        assert any(c.severity == ChangeSeverity.BREAKING for c in required_changes)


class TestEnumDiffing:
    """Tests for enum-level change detection."""

    @pytest.mark.asyncio
    async def test_enum_added(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        added_enums = [
            c for c in result.changes
            if c.element_type == ElementType.ENUM
            and c.change_type == ChangeType.ADDED
        ]
        names = {c.element_name for c in added_enums}
        assert "GenderEnum" in names


class TestPrefixDiffing:
    """Tests for prefix-level changes."""

    @pytest.mark.asyncio
    async def test_prefix_added(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        added_prefixes = [
            c for c in result.changes
            if c.element_type == ElementType.PREFIX
            and c.change_type == ChangeType.ADDED
        ]
        names = {c.element_name for c in added_prefixes}
        assert "schema" in names


class TestBreakingChangeDetection:
    """Tests for breaking vs non-breaking classification."""

    @pytest.mark.asyncio
    async def test_has_breaking_changes(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        # Making 'age' required is breaking
        assert result.breaking_changes > 0
        assert result.has_breaking_changes

    @pytest.mark.asyncio
    async def test_summary_mentions_breaking(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        assert "BREAKING" in result.summary

    @pytest.mark.asyncio
    async def test_total_changes_counted(self, differ):
        result = await differ.diff(SAMPLE_SCHEMA_V1, SAMPLE_SCHEMA_V2)
        assert result.total_changes == len(result.changes)
        assert result.total_changes > 0
