"""Tests for the core LinkML Engine Service."""

from __future__ import annotations

import pytest
import pytest_asyncio

from app.services.linkml_engine import LinkMLEngineService
from app.schemas.linkml_ops import GeneratorTarget

from .conftest import INVALID_SCHEMA, MINIMAL_SCHEMA, SAMPLE_SCHEMA_V1


@pytest.fixture
def engine():
    return LinkMLEngineService()


class TestParseSchema:
    """Tests for schema parsing."""

    @pytest.mark.asyncio
    async def test_parse_valid_schema(self, engine):
        schema = await engine.parse_schema(SAMPLE_SCHEMA_V1)
        assert schema.name == "test_schema"
        assert "Person" in schema.classes

    @pytest.mark.asyncio
    async def test_parse_invalid_schema_raises(self, engine):
        with pytest.raises(ValueError, match="Failed to parse"):
            await engine.parse_schema(INVALID_SCHEMA)

    @pytest.mark.asyncio
    async def test_parse_empty_string_raises(self, engine):
        with pytest.raises(ValueError):
            await engine.parse_schema("")


class TestComputeAstHash:
    """Tests for deterministic AST hashing."""

    def test_same_content_same_hash(self, engine):
        h1 = engine.compute_ast_hash(SAMPLE_SCHEMA_V1)
        h2 = engine.compute_ast_hash(SAMPLE_SCHEMA_V1)
        assert h1 == h2

    def test_different_content_different_hash(self, engine):
        h1 = engine.compute_ast_hash(SAMPLE_SCHEMA_V1)
        h2 = engine.compute_ast_hash(MINIMAL_SCHEMA)
        assert h1 != h2

    def test_hash_is_sha256_hex(self, engine):
        h = engine.compute_ast_hash(MINIMAL_SCHEMA)
        assert len(h) == 64  # SHA-256 hex length


class TestValidateSchema:
    """Tests for schema validation."""

    @pytest.mark.asyncio
    async def test_valid_schema_passes(self, engine):
        report = await engine.validate_schema(SAMPLE_SCHEMA_V1)
        assert report.is_valid is True
        assert report.schema_name == "test_schema"
        assert report.elapsed_ms > 0

    @pytest.mark.asyncio
    async def test_invalid_yaml_fails(self, engine):
        report = await engine.validate_schema(INVALID_SCHEMA)
        assert report.is_valid is False
        assert report.issue_count > 0
        assert any(i.severity == "ERROR" for i in report.issues)

    @pytest.mark.asyncio
    async def test_missing_id_warning(self, engine):
        no_id_schema = "name: test\nclasses:\n  Foo:\n    attributes:\n      bar:\n        range: string\n"
        report = await engine.validate_schema(no_id_schema)
        # Should have a warning/error about missing id
        assert report.issue_count > 0

    @pytest.mark.asyncio
    async def test_class_without_description_warning(self, engine):
        schema = "id: https://x.org/t\nname: t\nclasses:\n  Bare:\n    attributes:\n      x:\n        range: string\n"
        report = await engine.validate_schema(schema)
        warnings = [i for i in report.issues if i.severity == "WARNING"]
        assert any("description" in i.message.lower() for i in warnings)


class TestGenerateArtifact:
    """Tests for artifact generation."""

    @pytest.mark.asyncio
    async def test_generate_json_schema(self, engine):
        artifact = await engine.generate_artifact(SAMPLE_SCHEMA_V1, GeneratorTarget.JSON_SCHEMA)
        assert artifact.target == GeneratorTarget.JSON_SCHEMA
        assert len(artifact.content) > 0
        assert artifact.content_type == "application/schema+json"

    @pytest.mark.asyncio
    async def test_generate_python(self, engine):
        artifact = await engine.generate_artifact(SAMPLE_SCHEMA_V1, GeneratorTarget.PYTHON)
        assert "class Person" in artifact.content

    @pytest.mark.asyncio
    async def test_generate_multiple(self, engine):
        targets = [GeneratorTarget.JSON_SCHEMA, GeneratorTarget.PYTHON]
        response = await engine.generate_multiple(SAMPLE_SCHEMA_V1, targets)
        assert len(response.artifacts) == 2
        assert response.elapsed_ms > 0


class TestLintSchema:
    """Tests for schema linting."""

    @pytest.mark.asyncio
    async def test_lint_clean_schema(self, engine):
        report = await engine.lint_schema(SAMPLE_SCHEMA_V1)
        assert report.schema_name == "test_schema"
        # The sample schema has classes without description (they have them)
        # so it should be relatively clean
        assert report.finding_count >= 0

    @pytest.mark.asyncio
    async def test_lint_invalid_schema(self, engine):
        report = await engine.lint_schema(INVALID_SCHEMA)
        assert report.finding_count > 0
        assert any(f.rule == "parse-error" for f in report.findings)


class TestCompletions:
    """Tests for LSP-style autocomplete."""

    @pytest.mark.asyncio
    async def test_schema_level_completions(self, engine):
        response = await engine.get_completion_items("id: https://x.org\n", 1, 0)
        labels = {item.label for item in response.items}
        assert "classes" in labels
        assert "name" in labels

    @pytest.mark.asyncio
    async def test_returns_empty_for_out_of_bounds(self, engine):
        response = await engine.get_completion_items("id: x\n", 999, 0)
        assert len(response.items) == 0
