"""Celery worker tasks for long-running, CPU-bound operations.

Start the worker:
    celery -A app.workers.celery_tasks worker --loglevel=info
"""

from __future__ import annotations

import os

from celery import Celery

from ..config import get_settings

settings = get_settings()

celery_app = Celery(
    "linkml_platform",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@celery_app.task(bind=True, name="generate_artifact", max_retries=3)
def generate_artifact_task(self, yaml_content: str, target: str) -> dict:
    """Run a LinkML generator as a background Celery task.

    Returns the generated artifact content as a dict.
    """
    from ..services.linkml_engine import LinkMLEngineService
    from ..schemas.linkml_ops import GeneratorTarget

    engine = LinkMLEngineService()
    try:
        generator_target = GeneratorTarget(target)
        # Sync call — Celery workers run synchronously
        content = engine._sync_generate(yaml_content, generator_target)
        return {
            "status": "completed",
            "target": target,
            "content": content,
            "content_type": engine._content_type_for(generator_target),
        }
    except Exception as exc:
        self.retry(exc=exc, countdown=2 ** self.request.retries)


@celery_app.task(bind=True, name="lint_schema", max_retries=2)
def lint_schema_task(self, yaml_content: str) -> dict:
    """Run schema linting as a background task."""
    from ..services.linkml_engine import LinkMLEngineService

    engine = LinkMLEngineService()
    try:
        schema = engine._sync_parse(yaml_content)
        findings = engine._lint_rules(schema)
        return {
            "status": "completed",
            "finding_count": len(findings),
            "findings": [f.model_dump() for f in findings],
        }
    except Exception as exc:
        self.retry(exc=exc, countdown=2 ** self.request.retries)
