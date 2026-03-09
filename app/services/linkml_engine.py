"""Core LinkML Engine Service.

Production-ready service wrapping LinkML parsing, validation, and
artifact generation with proper async handling, error management,
structured logging, and dependency injection.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import time
from typing import Any, Optional

import structlog
import yaml
from linkml_runtime.loaders import yaml_loader
from linkml_runtime.linkml_model.meta import SchemaDefinition

from ..schemas.linkml_ops import (
    CompletionItem,
    CompletionResponse,
    GeneratedArtifact,
    GenerateResponse,
    GeneratorTarget,
    LintFinding,
    LintReport,
    ValidationIssue,
    ValidationReport,
)

logger = structlog.get_logger(__name__)


# ── LinkML metamodel keywords for LSP autocomplete ──────────────────────────

_SCHEMA_LEVEL_KEYS = [
    "id", "name", "title", "description", "license", "version",
    "prefixes", "imports", "default_range", "default_curi_maps",
    "classes", "slots", "enums", "types", "subsets",
]
_CLASS_LEVEL_KEYS = [
    "description", "is_a", "mixins", "slots", "slot_usage",
    "attributes", "class_uri", "tree_root", "abstract", "mixin",
    "unique_keys", "rules",
]
_SLOT_LEVEL_KEYS = [
    "description", "range", "required", "multivalued", "identifier",
    "key", "slot_uri", "domain", "inlined", "inlined_as_list",
    "minimum_value", "maximum_value", "pattern", "ifabsent",
    "recommended", "readonly",
]
_ENUM_LEVEL_KEYS = ["description", "permissible_values", "enum_uri", "code_set"]


class LinkMLEngineService:
    """Core service for all LinkML schema operations.

    All CPU-bound LinkML calls are offloaded via ``asyncio.to_thread``
    to avoid blocking the event loop.
    """

    # ── Schema Parsing ───────────────────────────────────────────────────

    async def parse_schema(self, yaml_str: str) -> SchemaDefinition:
        """Parse a LinkML YAML string into a SchemaDefinition object.

        Raises ``ValueError`` with a descriptive message on parse failure.
        """
        logger.debug("parse_schema_start", content_length=len(yaml_str))
        try:
            schema = await asyncio.to_thread(self._sync_parse, yaml_str)
            logger.info("parse_schema_ok", schema_name=schema.name)
            return schema
        except Exception as exc:
            logger.error("parse_schema_failed", error=str(exc))
            raise ValueError(f"Failed to parse LinkML schema: {exc}") from exc

    @staticmethod
    def _sync_parse(yaml_str: str) -> SchemaDefinition:
        """Synchronous parse — runs in a thread."""
        raw = yaml.safe_load(yaml_str)
        if not isinstance(raw, dict):
            raise ValueError("YAML content must be a mapping (dict), got " + type(raw).__name__)
        schema = yaml_loader.load(yaml_str, target_class=SchemaDefinition)
        return schema

    # ── AST Hashing ──────────────────────────────────────────────────────

    @staticmethod
    def compute_ast_hash(yaml_str: str) -> str:
        """Deterministic SHA-256 over normalised YAML for content-addressing."""
        normalised = yaml.safe_load(yaml_str)
        canonical = yaml.dump(normalised, default_flow_style=False, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    # ── Validation ───────────────────────────────────────────────────────

    async def validate_schema(self, yaml_str: str) -> ValidationReport:
        """Validate LinkML YAML and return a structured report.

        Uses linkml-runtime parsing as primary validation. Extended
        validation rules are applied on the parsed AST.
        """
        t0 = time.perf_counter()
        issues: list[ValidationIssue] = []
        schema_name: Optional[str] = None

        try:
            schema = await self.parse_schema(yaml_str)
            schema_name = schema.name
        except ValueError as exc:
            issues.append(
                ValidationIssue(severity="ERROR", message=str(exc), source_path="/")
            )
            elapsed = (time.perf_counter() - t0) * 1000
            return ValidationReport(
                is_valid=False,
                issue_count=len(issues),
                issues=issues,
                schema_name=schema_name,
                elapsed_ms=round(elapsed, 2),
            )

        # Extended validation rules on the parsed AST
        issues.extend(await asyncio.to_thread(self._extended_validation, schema))

        has_errors = any(i.severity == "ERROR" for i in issues)
        elapsed = (time.perf_counter() - t0) * 1000

        return ValidationReport(
            is_valid=not has_errors,
            issue_count=len(issues),
            issues=issues,
            schema_name=schema_name,
            elapsed_ms=round(elapsed, 2),
        )

    @staticmethod
    def _extended_validation(schema: SchemaDefinition) -> list[ValidationIssue]:
        """Structural / best-practice validation rules on a parsed schema."""
        issues: list[ValidationIssue] = []

        # Rule: schema must have an id
        if not schema.id:
            issues.append(
                ValidationIssue(
                    severity="ERROR",
                    message="Schema is missing a required 'id' (URI).",
                    source_path="/id",
                )
            )

        # Rule: every class should have a description
        for cls_name, cls_def in (schema.classes or {}).items():
            if not getattr(cls_def, "description", None):
                issues.append(
                    ValidationIssue(
                        severity="WARNING",
                        message=f"Class '{cls_name}' is missing a description.",
                        source_path=f"/classes/{cls_name}/description",
                    )
                )

            # Rule: slots/attributes should have a range
            for attr_name, attr_def in (getattr(cls_def, "attributes", {}) or {}).items():
                if not getattr(attr_def, "range", None):
                    issues.append(
                        ValidationIssue(
                            severity="WARNING",
                            message=f"Attribute '{cls_name}.{attr_name}' has no range specified.",
                            source_path=f"/classes/{cls_name}/attributes/{attr_name}/range",
                        )
                    )

        return issues

    # ── Artifact Generation ──────────────────────────────────────────────

    async def generate_artifact(
        self,
        yaml_str: str,
        target: GeneratorTarget,
    ) -> GeneratedArtifact:
        """Run a LinkML generator and return the produced artifact.

        Generators are CPU-bound and synchronous, so they are executed
        in a thread pool.
        """
        logger.info("generate_artifact_start", target=target.value)
        t0 = time.perf_counter()
        try:
            content = await asyncio.to_thread(self._sync_generate, yaml_str, target)
            elapsed = (time.perf_counter() - t0) * 1000
            logger.info("generate_artifact_ok", target=target.value, elapsed_ms=round(elapsed, 2))
            return GeneratedArtifact(
                target=target,
                content=content,
                content_type=self._content_type_for(target),
            )
        except Exception as exc:
            logger.error("generate_artifact_failed", target=target.value, error=str(exc))
            raise RuntimeError(f"Generator [{target.value}] failed: {exc}") from exc

    @staticmethod
    def _sync_generate(yaml_str: str, target: GeneratorTarget) -> str:
        """Run the appropriate LinkML generator synchronously."""
        # Import generators lazily to avoid heavy startup cost
        schema_obj = yaml_loader.load(yaml_str, target_class=SchemaDefinition)

        if target == GeneratorTarget.JSON_SCHEMA:
            from linkml.generators.jsonschemagen import JsonSchemaGenerator
            return JsonSchemaGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.OWL:
            from linkml.generators.owlgen import OwlSchemaGenerator
            return OwlSchemaGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.PYTHON:
            from linkml.generators.pythongen import PythonGenerator
            return PythonGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.SQL_DDL:
            from linkml.generators.sqlddlgen import SQLDDLGenerator
            return SQLDDLGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.GRAPHQL:
            from linkml.generators.graphqlgen import GraphqlGenerator
            return GraphqlGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.MARKDOWN:
            from linkml.generators.markdowngen import MarkdownGenerator
            return MarkdownGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.JSON_LD_CONTEXT:
            from linkml.generators.jsonldcontextgen import ContextGenerator
            return ContextGenerator(yaml_str).serialize()

        elif target == GeneratorTarget.SHACL:
            from linkml.generators.shaclgen import ShaclGenerator
            return ShaclGenerator(yaml_str).serialize()

        else:
            raise ValueError(f"Unsupported generator target: {target.value}")

    @staticmethod
    def _content_type_for(target: GeneratorTarget) -> str:
        mapping = {
            GeneratorTarget.OWL: "application/rdf+xml",
            GeneratorTarget.JSON_LD_CONTEXT: "application/ld+json",
            GeneratorTarget.JSON_SCHEMA: "application/schema+json",
            GeneratorTarget.GRAPHQL: "text/plain",
            GeneratorTarget.SQL_DDL: "text/sql",
            GeneratorTarget.PYTHON: "text/x-python",
            GeneratorTarget.MARKDOWN: "text/markdown",
            GeneratorTarget.SHACL: "text/turtle",
        }
        return mapping.get(target, "text/plain")

    async def generate_multiple(
        self,
        yaml_str: str,
        targets: list[GeneratorTarget],
    ) -> GenerateResponse:
        """Run multiple generators concurrently."""
        t0 = time.perf_counter()
        tasks = [self.generate_artifact(yaml_str, t) for t in targets]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        artifacts: list[GeneratedArtifact] = []
        for res in results:
            if isinstance(res, Exception):
                logger.error("generate_multiple_partial_failure", error=str(res))
            else:
                artifacts.append(res)

        elapsed = (time.perf_counter() - t0) * 1000
        return GenerateResponse(artifacts=artifacts, elapsed_ms=round(elapsed, 2))

    # ── Linting ──────────────────────────────────────────────────────────

    async def lint_schema(self, yaml_str: str) -> LintReport:
        """Run linting rules and return structured findings."""
        findings: list[LintFinding] = []
        schema_name: Optional[str] = None

        try:
            schema = await self.parse_schema(yaml_str)
            schema_name = schema.name
        except ValueError as exc:
            findings.append(
                LintFinding(rule="parse-error", severity="error", message=str(exc))
            )
            return LintReport(finding_count=1, findings=findings)

        findings.extend(await asyncio.to_thread(self._lint_rules, schema))
        return LintReport(
            finding_count=len(findings),
            findings=findings,
            schema_name=schema_name,
        )

    @staticmethod
    def _lint_rules(schema: SchemaDefinition) -> list[LintFinding]:
        """Pluggable lint rules on a parsed schema."""
        findings: list[LintFinding] = []

        if not schema.id:
            findings.append(LintFinding(
                rule="required-id", severity="error",
                message="Schema is missing a top-level 'id'.",
            ))

        if not schema.name:
            findings.append(LintFinding(
                rule="required-name", severity="error",
                message="Schema is missing a top-level 'name'.",
            ))

        if not getattr(schema, "description", None):
            findings.append(LintFinding(
                rule="recommended-description", severity="warning",
                message="Schema is missing a top-level description.",
                element="schema",
            ))

        for cls_name, cls_def in (schema.classes or {}).items():
            if not getattr(cls_def, "description", None):
                findings.append(LintFinding(
                    rule="class-description", severity="warning",
                    message=f"Class '{cls_name}' has no description.",
                    element=cls_name, path=f"classes.{cls_name}",
                ))

            for attr_name, attr_def in (getattr(cls_def, "attributes", {}) or {}).items():
                if not getattr(attr_def, "range", None):
                    findings.append(LintFinding(
                        rule="slot-range", severity="warning",
                        message=f"Slot '{cls_name}.{attr_name}' has no range.",
                        element=f"{cls_name}.{attr_name}",
                        path=f"classes.{cls_name}.attributes.{attr_name}",
                    ))

        return findings

    # ── LSP Autocomplete ─────────────────────────────────────────────────

    async def get_completion_items(
        self,
        yaml_str: str,
        cursor_line: int,
        cursor_column: int,
    ) -> CompletionResponse:
        """Return context-aware completion items based on cursor position.

        Uses a heuristic approach: determine the indentation depth and
        current context (schema-level, inside a class, inside a slot) to
        suggest relevant LinkML metamodel keys.
        """
        lines = yaml_str.split("\n")
        if cursor_line >= len(lines):
            return CompletionResponse(items=[])

        current_line = lines[cursor_line] if cursor_line < len(lines) else ""
        indent = len(current_line) - len(current_line.lstrip())

        items = await asyncio.to_thread(
            self._resolve_completions, lines, cursor_line, indent
        )
        return CompletionResponse(items=items)

    @staticmethod
    def _resolve_completions(
        lines: list[str], cursor_line: int, indent: int
    ) -> list[CompletionItem]:
        """Heuristic context detection for completions."""
        context = "schema"

        # Walk backwards to determine context
        for i in range(cursor_line - 1, -1, -1):
            line = lines[i].rstrip()
            if not line or line.startswith("#"):
                continue
            line_indent = len(line) - len(line.lstrip())
            stripped = line.lstrip()

            if line_indent < indent:
                if stripped.startswith("classes:"):
                    context = "class"
                    break
                elif stripped.startswith("slots:") or stripped.startswith("attributes:"):
                    context = "slot"
                    break
                elif stripped.startswith("enums:"):
                    context = "enum"
                    break
                elif stripped.endswith(":") and line_indent > 0:
                    # Likely inside a named element (class/enum/slot)
                    # Use deeper indent heuristic: if parent is at class-level depth
                    context = "class"
                    break

        keywords_map = {
            "schema": _SCHEMA_LEVEL_KEYS,
            "class": _CLASS_LEVEL_KEYS,
            "slot": _SLOT_LEVEL_KEYS,
            "enum": _ENUM_LEVEL_KEYS,
        }
        keywords = keywords_map.get(context, _SCHEMA_LEVEL_KEYS)

        items = []
        for kw in keywords:
            items.append(CompletionItem(
                label=kw,
                kind="keyword",
                detail=f"LinkML {context}-level key",
                insert_text=f"{kw}: ",
            ))
        return items
