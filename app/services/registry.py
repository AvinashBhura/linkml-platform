"""Schema Registry & Discovery service — graph integration and semantic search."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Optional

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models.schema import SchemaProject, SchemaStatus, SchemaVersion
from ..schemas.registry import (
    CrosswalkEntry,
    CrosswalkResponse,
    RegistrySearchHit,
    RegistrySearchResponse,
)

logger = structlog.get_logger(__name__)


class RegistryService:
    """Enterprise schema registry with graph-backed search and crosswalks."""

    # ── Schema Registration (Graph Push) ─────────────────────────────────

    async def register_schema(
        self,
        db: AsyncSession,
        version_id: uuid.UUID,
        publish_to_graph: bool = True,
        generate_embeddings: bool = False,
    ) -> dict:
        """Register a schema version in the discovery index.

        Optionally pushes class/slot triples to the SPARQL endpoint
        and generates embeddings for semantic search.
        """
        version = await db.get(SchemaVersion, version_id)
        if not version:
            raise ValueError(f"Version '{version_id}' not found.")

        result: dict[str, Any] = {"version_id": str(version_id), "actions": []}

        if publish_to_graph:
            try:
                await self._push_to_graph(version)
                result["actions"].append("graph_published")
            except Exception as exc:
                logger.error("graph_push_failed", error=str(exc))
                result["actions"].append(f"graph_push_failed: {exc}")

        if generate_embeddings:
            try:
                await self._generate_embeddings(version)
                result["actions"].append("embeddings_generated")
            except Exception as exc:
                logger.error("embedding_gen_failed", error=str(exc))
                result["actions"].append(f"embedding_failed: {exc}")

        logger.info("schema_registered", version_id=str(version_id))
        return result

    async def _push_to_graph(self, version: SchemaVersion) -> None:
        """Push schema triples to SPARQL/Neptune endpoint."""
        settings = get_settings()
        if not settings.sparql_endpoint:
            logger.warning("sparql_endpoint_not_configured")
            return

        await asyncio.to_thread(self._sync_push_graph, version, settings.sparql_endpoint)

    @staticmethod
    def _sync_push_graph(version: SchemaVersion, endpoint: str) -> None:
        """Synchronous SPARQL INSERT (runs in thread)."""
        from linkml_runtime.loaders import yaml_loader
        from linkml_runtime.linkml_model.meta import SchemaDefinition

        schema = yaml_loader.load(version.yaml_content, target_class=SchemaDefinition)

        # Build RDF triples from schema elements
        triples: list[str] = []
        schema_uri = schema.id or f"urn:linkml:{schema.name}"

        for cls_name, cls_def in (schema.classes or {}).items():
            cls_uri = f"{schema_uri}/{cls_name}"
            triples.append(f"<{cls_uri}> a <http://www.w3.org/2002/07/owl#Class> .")
            triples.append(
                f'<{cls_uri}> <http://www.w3.org/2000/01/rdf-schema#label> "{cls_name}" .'
            )
            if getattr(cls_def, "description", None):
                desc = cls_def.description.replace('"', '\\"')
                triples.append(
                    f'<{cls_uri}> <http://www.w3.org/2000/01/rdf-schema#comment> "{desc}" .'
                )

        if not triples:
            return

        insert_query = f"INSERT DATA {{ {' '.join(triples)} }}"

        from SPARQLWrapper import SPARQLWrapper
        sparql = SPARQLWrapper(endpoint)
        sparql.setMethod("POST")
        sparql.setQuery(insert_query)
        sparql.query()

    async def _generate_embeddings(self, version: SchemaVersion) -> None:
        """Generate vector embeddings for semantic search."""
        settings = get_settings()
        if not settings.enable_semantic_search:
            logger.warning("semantic_search_disabled")
            return

        await asyncio.to_thread(self._sync_generate_embeddings, version)

    @staticmethod
    def _sync_generate_embeddings(version: SchemaVersion) -> list[float]:
        """Generate embeddings using sentence-transformers (runs in thread)."""
        from sentence_transformers import SentenceTransformer
        from linkml_runtime.loaders import yaml_loader
        from linkml_runtime.linkml_model.meta import SchemaDefinition

        schema = yaml_loader.load(version.yaml_content, target_class=SchemaDefinition)

        # Build a text representation for embedding
        parts: list[str] = [f"Schema: {schema.name}"]
        if schema.description:
            parts.append(schema.description)
        for cls_name, cls_def in (schema.classes or {}).items():
            parts.append(f"Class: {cls_name}")
            if getattr(cls_def, "description", None):
                parts.append(cls_def.description)

        text = " ".join(parts)
        model = SentenceTransformer("all-MiniLM-L6-v2")
        embedding = model.encode(text)
        return embedding.tolist()

    # ── Search ───────────────────────────────────────────────────────────

    async def search_schemas(
        self,
        db: AsyncSession,
        query: str = "",
        domain: Optional[str] = None,
        status: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> RegistrySearchResponse:
        """Faceted search across published schemas."""
        stmt = (
            select(SchemaVersion, SchemaProject)
            .join(SchemaProject, SchemaVersion.branch_id == SchemaProject.id)  # simplified join
        )

        # Apply filters
        conditions = []
        if status:
            conditions.append(SchemaVersion.status == status)
        if domain:
            conditions.append(SchemaProject.domain == domain)
        if query:
            conditions.append(
                or_(
                    SchemaProject.name.ilike(f"%{query}%"),
                    SchemaProject.description.ilike(f"%{query}%"),
                    SchemaVersion.yaml_content.ilike(f"%{query}%"),
                )
            )

        if conditions:
            stmt = stmt.where(*conditions)

        # Pagination
        offset = (page - 1) * page_size
        stmt = stmt.offset(offset).limit(page_size)

        result = await db.execute(stmt)
        rows = result.all()

        hits: list[RegistrySearchHit] = []
        for version, project in rows:
            hits.append(RegistrySearchHit(
                schema_id=version.id,
                project_name=project.name,
                version=version.version,
                domain=project.domain or "",
                status=version.status.value if hasattr(version.status, "value") else str(version.status),
                description=project.description or "",
                score=1.0,
            ))

        return RegistrySearchResponse(
            total=len(hits),
            page=page,
            page_size=page_size,
            hits=hits,
        )

    # ── Crosswalks ───────────────────────────────────────────────────────

    async def get_crosswalks(
        self,
        class_name: str,
        schema_id: Optional[uuid.UUID] = None,
    ) -> CrosswalkResponse:
        """Find related classes across schemas via SPARQL graph traversal."""
        settings = get_settings()
        if not settings.sparql_endpoint:
            return CrosswalkResponse(element=class_name, crosswalks=[])

        crosswalks = await asyncio.to_thread(
            self._sync_query_crosswalks, class_name, settings.sparql_endpoint
        )
        return CrosswalkResponse(element=class_name, crosswalks=crosswalks)

    @staticmethod
    def _sync_query_crosswalks(class_name: str, endpoint: str) -> list[CrosswalkEntry]:
        """Query SPARQL for crosswalk mappings (runs in thread)."""
        from SPARQLWrapper import SPARQLWrapper, JSON

        query = f"""
        SELECT ?source ?target ?mappingType WHERE {{
            ?source <http://www.w3.org/2000/01/rdf-schema#label> "{class_name}" .
            ?source <http://www.w3.org/2004/02/skos/core#mappingRelation> ?mapping .
            ?mapping <http://www.w3.org/2004/02/skos/core#mappingType> ?mappingType .
            ?mapping <http://www.w3.org/2004/02/skos/core#target> ?target .
        }} LIMIT 50
        """

        sparql = SPARQLWrapper(endpoint)
        sparql.setQuery(query)
        sparql.setReturnFormat(JSON)
        results = sparql.query().convert()

        crosswalks: list[CrosswalkEntry] = []
        for binding in results.get("results", {}).get("bindings", []):
            crosswalks.append(CrosswalkEntry(
                source_schema="",
                source_element=class_name,
                target_schema="",
                target_element=binding.get("target", {}).get("value", ""),
                mapping_type=binding.get("mappingType", {}).get("value", "related_match"),
            ))

        return crosswalks
