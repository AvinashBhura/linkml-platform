"""FastAPI application factory.

Entry point: ``uvicorn app.main:app --reload``
"""

from __future__ import annotations

import logging

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .middleware.audit import AuditMiddleware
from .middleware.tenant import TenantMiddleware


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        description=(
            "Cloud-native SaaS platform for collaborative authoring, "
            "validation, and governance of LinkML semantic data models."
        ),
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        debug=settings.debug,
    )

    # ── Middleware (order matters: outermost first) ───────────────────────
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(AuditMiddleware)
    application.add_middleware(TenantMiddleware)

    # ── Routers ──────────────────────────────────────────────────────────
    from .routers import admin, diff, generators, gitops, governance, registry, schemas, validation

    prefix = settings.api_v1_prefix
    application.include_router(schemas.router, prefix=prefix)
    application.include_router(validation.router, prefix=prefix)
    application.include_router(generators.router, prefix=prefix)
    application.include_router(diff.router, prefix=prefix)
    application.include_router(gitops.router, prefix=prefix)
    application.include_router(governance.router, prefix=prefix)
    application.include_router(registry.router, prefix=prefix)
    application.include_router(admin.router, prefix=prefix)

    # ── WebSocket endpoint ───────────────────────────────────────────────
    if settings.enable_websockets:
        _register_ws(application)

    # ── Health check ─────────────────────────────────────────────────────
    @application.get("/health", tags=["Health"])
    async def health():
        return {"status": "healthy", "env": settings.app_env}

    # ── Structured logging ───────────────────────────────────────────────
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer() if settings.debug else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level.upper())
        ),
    )

    return application


def _register_ws(application: FastAPI) -> None:
    """Register the WebSocket collaboration endpoint."""
    import uuid as _uuid

    from fastapi import WebSocket, WebSocketDisconnect

    from .services.websocket_manager import ws_manager

    @application.websocket("/ws/collaborate/{schema_version_id}/{user_id}")
    async def collaborate(
        websocket: WebSocket,
        schema_version_id: _uuid.UUID,
        user_id: str,
    ):
        await ws_manager.connect(schema_version_id, user_id, websocket)
        try:
            while True:
                data = await websocket.receive_text()
                await ws_manager.handle_message(schema_version_id, user_id, data)
        except WebSocketDisconnect:
            await ws_manager.disconnect(schema_version_id, user_id)


# Create the app instance for uvicorn
app = create_app()
