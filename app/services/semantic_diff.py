"""Semantic Diff Engine — compares two LinkML schemas at the AST level
and returns structured, categorised changes.

Unlike raw YAML text diffs, this engine understands the LinkML metamodel
and produces meaningful class/slot-level change reports with breaking-change
detection.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

import structlog
import yaml
from linkml_runtime.linkml_model.meta import (
    ClassDefinition,
    EnumDefinition,
    SchemaDefinition,
    SlotDefinition,
    TypeDefinition,
)
from linkml_runtime.loaders import yaml_loader

from ..schemas.diff import (
    ChangeEntry,
    ChangeSeverity,
    ChangeType,
    ElementType,
    SemanticDiffResult,
)

logger = structlog.get_logger(__name__)

# Fields whose modification constitutes a BREAKING change
_BREAKING_CLASS_FIELDS = {"is_a", "abstract", "mixin", "tree_root"}
_BREAKING_SLOT_FIELDS = {"range", "required", "identifier", "key", "domain", "multivalued"}


class SemanticDiffService:
    """Compare two LinkML schemas and produce structured semantic diffs."""

    # ── Public API ───────────────────────────────────────────────────────

    async def diff(
        self,
        source_yaml: str,
        target_yaml: str,
    ) -> SemanticDiffResult:
        """Compare *source* (before) and *target* (after) LinkML YAML.

        Returns a :class:`SemanticDiffResult` with every change categorised
        by element type, change type, and severity.
        """
        logger.debug("semantic_diff_start")
        return await asyncio.to_thread(self._sync_diff, source_yaml, target_yaml)

    # ── Core algorithm (sync, runs in thread) ────────────────────────────

    def _sync_diff(self, source_yaml: str, target_yaml: str) -> SemanticDiffResult:
        source = self._parse(source_yaml)
        target = self._parse(target_yaml)
        changes: list[ChangeEntry] = []

        # 1. Compare classes
        changes.extend(self._diff_classes(source, target))

        # 2. Compare top-level slots
        changes.extend(self._diff_top_slots(source, target))

        # 3. Compare enums
        changes.extend(self._diff_enums(source, target))

        # 4. Compare types
        changes.extend(self._diff_types(source, target))

        # 5. Compare prefixes
        changes.extend(self._diff_prefixes(source, target))

        # 6. Compare imports
        changes.extend(self._diff_imports(source, target))

        breaking = sum(1 for c in changes if c.severity == ChangeSeverity.BREAKING)
        summary = self._build_summary(changes, breaking)

        return SemanticDiffResult(
            source_schema_name=source.name,
            target_schema_name=target.name,
            total_changes=len(changes),
            breaking_changes=breaking,
            changes=changes,
            summary=summary,
        )

    # ── Parsers ──────────────────────────────────────────────────────────

    @staticmethod
    def _parse(yaml_str: str) -> SchemaDefinition:
        return yaml_loader.load(yaml_str, target_class=SchemaDefinition)

    # ── Class-level diffing ──────────────────────────────────────────────

    def _diff_classes(
        self, source: SchemaDefinition, target: SchemaDefinition
    ) -> list[ChangeEntry]:
        changes: list[ChangeEntry] = []
        src_classes = {name: cls for name, cls in (source.classes or {}).items()}
        tgt_classes = {name: cls for name, cls in (target.classes or {}).items()}
        all_names = set(src_classes) | set(tgt_classes)

        for name in sorted(all_names):
            if name not in src_classes:
                changes.append(ChangeEntry(
                    element_type=ElementType.CLASS,
                    element_name=name,
                    change_type=ChangeType.ADDED,
                    severity=ChangeSeverity.NON_BREAKING,
                    description=f"Class '{name}' was added.",
                ))
            elif name not in tgt_classes:
                changes.append(ChangeEntry(
                    element_type=ElementType.CLASS,
                    element_name=name,
                    change_type=ChangeType.REMOVED,
                    severity=ChangeSeverity.BREAKING,
                    description=f"Class '{name}' was removed.",
                ))
            else:
                changes.extend(
                    self._diff_class_fields(name, src_classes[name], tgt_classes[name])
                )

        return changes

    def _diff_class_fields(
        self, class_name: str, src: ClassDefinition, tgt: ClassDefinition
    ) -> list[ChangeEntry]:
        """Compare individual fields of a class definition."""
        changes: list[ChangeEntry] = []

        # Scalar fields to compare
        fields_to_compare = [
            "description", "is_a", "abstract", "mixin", "tree_root", "class_uri",
        ]

        for field in fields_to_compare:
            old = getattr(src, field, None)
            new = getattr(tgt, field, None)
            if old != new:
                severity = (
                    ChangeSeverity.BREAKING if field in _BREAKING_CLASS_FIELDS
                    else ChangeSeverity.NON_BREAKING
                )
                changes.append(ChangeEntry(
                    element_type=ElementType.CLASS,
                    element_name=class_name,
                    change_type=ChangeType.MODIFIED,
                    severity=severity,
                    field_name=field,
                    old_value=self._serializable(old),
                    new_value=self._serializable(new),
                    description=f"Class '{class_name}'.{field} changed from {old!r} to {new!r}.",
                ))

        # Compare mixins list
        src_mixins = set(getattr(src, "mixins", None) or [])
        tgt_mixins = set(getattr(tgt, "mixins", None) or [])
        for added in sorted(tgt_mixins - src_mixins):
            changes.append(ChangeEntry(
                element_type=ElementType.CLASS,
                element_name=class_name,
                change_type=ChangeType.MODIFIED,
                severity=ChangeSeverity.NON_BREAKING,
                field_name="mixins",
                old_value=None,
                new_value=added,
                description=f"Mixin '{added}' added to class '{class_name}'.",
            ))
        for removed in sorted(src_mixins - tgt_mixins):
            changes.append(ChangeEntry(
                element_type=ElementType.CLASS,
                element_name=class_name,
                change_type=ChangeType.MODIFIED,
                severity=ChangeSeverity.BREAKING,
                field_name="mixins",
                old_value=removed,
                new_value=None,
                description=f"Mixin '{removed}' removed from class '{class_name}'.",
            ))

        # Compare slots listed in the class
        src_slots = set(getattr(src, "slots", None) or [])
        tgt_slots = set(getattr(tgt, "slots", None) or [])
        for added in sorted(tgt_slots - src_slots):
            changes.append(ChangeEntry(
                element_type=ElementType.SLOT,
                element_name=f"{class_name}.{added}",
                change_type=ChangeType.ADDED,
                severity=ChangeSeverity.NON_BREAKING,
                description=f"Slot '{added}' added to class '{class_name}'.",
            ))
        for removed in sorted(src_slots - tgt_slots):
            changes.append(ChangeEntry(
                element_type=ElementType.SLOT,
                element_name=f"{class_name}.{removed}",
                change_type=ChangeType.REMOVED,
                severity=ChangeSeverity.BREAKING,
                description=f"Slot '{removed}' removed from class '{class_name}'.",
            ))

        # Compare attributes (inline slot definitions)
        changes.extend(self._diff_attributes(class_name, src, tgt))

        return changes

    def _diff_attributes(
        self, class_name: str, src: ClassDefinition, tgt: ClassDefinition
    ) -> list[ChangeEntry]:
        """Compare inline attributes of a class."""
        changes: list[ChangeEntry] = []
        src_attrs = dict(getattr(src, "attributes", {}) or {})
        tgt_attrs = dict(getattr(tgt, "attributes", {}) or {})
        all_attrs = set(src_attrs) | set(tgt_attrs)

        for attr_name in sorted(all_attrs):
            full_name = f"{class_name}.{attr_name}"
            if attr_name not in src_attrs:
                changes.append(ChangeEntry(
                    element_type=ElementType.SLOT,
                    element_name=full_name,
                    change_type=ChangeType.ADDED,
                    severity=ChangeSeverity.NON_BREAKING,
                    description=f"Attribute '{attr_name}' added to class '{class_name}'.",
                ))
            elif attr_name not in tgt_attrs:
                changes.append(ChangeEntry(
                    element_type=ElementType.SLOT,
                    element_name=full_name,
                    change_type=ChangeType.REMOVED,
                    severity=ChangeSeverity.BREAKING,
                    description=f"Attribute '{attr_name}' removed from class '{class_name}'.",
                ))
            else:
                changes.extend(
                    self._diff_slot_fields(full_name, src_attrs[attr_name], tgt_attrs[attr_name])
                )

        return changes

    # ── Slot-level diffing ───────────────────────────────────────────────

    def _diff_slot_fields(
        self, slot_name: str, src: SlotDefinition, tgt: SlotDefinition
    ) -> list[ChangeEntry]:
        changes: list[ChangeEntry] = []
        fields = [
            "description", "range", "required", "multivalued", "identifier",
            "key", "slot_uri", "inlined", "inlined_as_list",
            "minimum_value", "maximum_value", "pattern", "recommended",
        ]

        for field in fields:
            old = getattr(src, field, None)
            new = getattr(tgt, field, None)
            if old != new:
                severity = (
                    ChangeSeverity.BREAKING if field in _BREAKING_SLOT_FIELDS
                    else ChangeSeverity.NON_BREAKING
                )
                changes.append(ChangeEntry(
                    element_type=ElementType.SLOT,
                    element_name=slot_name,
                    change_type=ChangeType.MODIFIED,
                    severity=severity,
                    field_name=field,
                    old_value=self._serializable(old),
                    new_value=self._serializable(new),
                    description=f"Slot '{slot_name}'.{field} changed from {old!r} to {new!r}.",
                ))

        return changes

    def _diff_top_slots(
        self, source: SchemaDefinition, target: SchemaDefinition
    ) -> list[ChangeEntry]:
        """Compare top-level slot definitions (outside classes)."""
        changes: list[ChangeEntry] = []
        src_slots = {name: s for name, s in (source.slots or {}).items()}
        tgt_slots = {name: s for name, s in (target.slots or {}).items()}
        all_names = set(src_slots) | set(tgt_slots)

        for name in sorted(all_names):
            if name not in src_slots:
                changes.append(ChangeEntry(
                    element_type=ElementType.SLOT,
                    element_name=name,
                    change_type=ChangeType.ADDED,
                    severity=ChangeSeverity.NON_BREAKING,
                    description=f"Top-level slot '{name}' was added.",
                ))
            elif name not in tgt_slots:
                changes.append(ChangeEntry(
                    element_type=ElementType.SLOT,
                    element_name=name,
                    change_type=ChangeType.REMOVED,
                    severity=ChangeSeverity.BREAKING,
                    description=f"Top-level slot '{name}' was removed.",
                ))
            else:
                changes.extend(self._diff_slot_fields(name, src_slots[name], tgt_slots[name]))

        return changes

    # ── Enum diffing ─────────────────────────────────────────────────────

    def _diff_enums(
        self, source: SchemaDefinition, target: SchemaDefinition
    ) -> list[ChangeEntry]:
        changes: list[ChangeEntry] = []
        src_enums = {name: e for name, e in (source.enums or {}).items()}
        tgt_enums = {name: e for name, e in (target.enums or {}).items()}
        all_names = set(src_enums) | set(tgt_enums)

        for name in sorted(all_names):
            if name not in src_enums:
                changes.append(ChangeEntry(
                    element_type=ElementType.ENUM,
                    element_name=name,
                    change_type=ChangeType.ADDED,
                    severity=ChangeSeverity.NON_BREAKING,
                    description=f"Enum '{name}' was added.",
                ))
            elif name not in tgt_enums:
                changes.append(ChangeEntry(
                    element_type=ElementType.ENUM,
                    element_name=name,
                    change_type=ChangeType.REMOVED,
                    severity=ChangeSeverity.BREAKING,
                    description=f"Enum '{name}' was removed.",
                ))
            else:
                # Compare permissible values
                src_pvs = set(getattr(src_enums[name], "permissible_values", {}) or {})
                tgt_pvs = set(getattr(tgt_enums[name], "permissible_values", {}) or {})
                for added in sorted(tgt_pvs - src_pvs):
                    changes.append(ChangeEntry(
                        element_type=ElementType.ENUM,
                        element_name=name,
                        change_type=ChangeType.MODIFIED,
                        severity=ChangeSeverity.NON_BREAKING,
                        field_name="permissible_values",
                        new_value=added,
                        description=f"Value '{added}' added to enum '{name}'.",
                    ))
                for removed in sorted(src_pvs - tgt_pvs):
                    changes.append(ChangeEntry(
                        element_type=ElementType.ENUM,
                        element_name=name,
                        change_type=ChangeType.MODIFIED,
                        severity=ChangeSeverity.BREAKING,
                        field_name="permissible_values",
                        old_value=removed,
                        description=f"Value '{removed}' removed from enum '{name}'.",
                    ))

        return changes

    # ── Type diffing ─────────────────────────────────────────────────────

    def _diff_types(
        self, source: SchemaDefinition, target: SchemaDefinition
    ) -> list[ChangeEntry]:
        changes: list[ChangeEntry] = []
        src_types = {name: t for name, t in (source.types or {}).items()}
        tgt_types = {name: t for name, t in (target.types or {}).items()}
        all_names = set(src_types) | set(tgt_types)

        for name in sorted(all_names):
            if name not in src_types:
                changes.append(ChangeEntry(
                    element_type=ElementType.TYPE,
                    element_name=name,
                    change_type=ChangeType.ADDED,
                    severity=ChangeSeverity.NON_BREAKING,
                    description=f"Type '{name}' was added.",
                ))
            elif name not in tgt_types:
                changes.append(ChangeEntry(
                    element_type=ElementType.TYPE,
                    element_name=name,
                    change_type=ChangeType.REMOVED,
                    severity=ChangeSeverity.BREAKING,
                    description=f"Type '{name}' was removed.",
                ))

        return changes

    # ── Prefix diffing ───────────────────────────────────────────────────

    def _diff_prefixes(
        self, source: SchemaDefinition, target: SchemaDefinition
    ) -> list[ChangeEntry]:
        changes: list[ChangeEntry] = []
        src_pfxs = dict(getattr(source, "prefixes", {}) or {})
        tgt_pfxs = dict(getattr(target, "prefixes", {}) or {})
        all_names = set(src_pfxs) | set(tgt_pfxs)

        for name in sorted(all_names):
            if name not in src_pfxs:
                changes.append(ChangeEntry(
                    element_type=ElementType.PREFIX,
                    element_name=name,
                    change_type=ChangeType.ADDED,
                    severity=ChangeSeverity.INFO,
                    description=f"Prefix '{name}' was added.",
                ))
            elif name not in tgt_pfxs:
                changes.append(ChangeEntry(
                    element_type=ElementType.PREFIX,
                    element_name=name,
                    change_type=ChangeType.REMOVED,
                    severity=ChangeSeverity.INFO,
                    description=f"Prefix '{name}' was removed.",
                ))

        return changes

    # ── Import diffing ───────────────────────────────────────────────────

    def _diff_imports(
        self, source: SchemaDefinition, target: SchemaDefinition
    ) -> list[ChangeEntry]:
        changes: list[ChangeEntry] = []
        src_imports = set(getattr(source, "imports", []) or [])
        tgt_imports = set(getattr(target, "imports", []) or [])

        for added in sorted(tgt_imports - src_imports):
            changes.append(ChangeEntry(
                element_type=ElementType.IMPORT,
                element_name=added,
                change_type=ChangeType.ADDED,
                severity=ChangeSeverity.NON_BREAKING,
                description=f"Import '{added}' was added.",
            ))
        for removed in sorted(src_imports - tgt_imports):
            changes.append(ChangeEntry(
                element_type=ElementType.IMPORT,
                element_name=removed,
                change_type=ChangeType.REMOVED,
                severity=ChangeSeverity.NON_BREAKING,
                description=f"Import '{removed}' was removed.",
            ))

        return changes

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _serializable(value: Any) -> Any:
        """Convert non-JSON-serializable values for the diff output."""
        if value is None:
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, (list, tuple)):
            return [str(v) for v in value]
        return str(value)

    @staticmethod
    def _build_summary(changes: list[ChangeEntry], breaking: int) -> str:
        if not changes:
            return "No semantic changes detected."

        parts = [f"{len(changes)} change(s) detected"]
        if breaking:
            parts.append(f"including {breaking} BREAKING change(s)")

        # Count by element type
        by_type: dict[str, int] = {}
        for c in changes:
            by_type[c.element_type.value] = by_type.get(c.element_type.value, 0) + 1
        detail = ", ".join(f"{count} {etype}" for etype, count in sorted(by_type.items()))
        parts.append(f"({detail})")

        return " ".join(parts) + "."
