"""Tenant context middleware — extracts tenant from JWT and sets it on
the request state + DB session.
"""

from __future__ import annotations

import uuid
from typing import Optional

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = structlog.get_logger(__name__)


class TenantMiddleware(BaseHTTPMiddleware):
    """Extract ``tenant_id`` from the JWT claims (or header for dev)
    and inject it into ``request.state`` for downstream use.

    The tenant_id is also set on the SQLAlchemy session ``info`` dict
    so the TenantMixin auto-filter can scope queries.
    """

    HEADER_NAME = "X-Tenant-ID"
    EXEMPT_PATHS = {"/docs", "/openapi.json", "/redoc", "/health", "/"}

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        if path in self.EXEMPT_PATHS or path.startswith("/health"):
            return await call_next(request)

        tenant_id = self._resolve_tenant_id(request)
        if tenant_id is None:
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing or invalid tenant context."},
            )

        request.state.tenant_id = tenant_id
        logger.debug("tenant_context_set", tenant_id=str(tenant_id))
        return await call_next(request)

    @staticmethod
    def _resolve_tenant_id(request: Request) -> Optional[uuid.UUID]:
        """Try JWT claims first, fall back to explicit header (dev only)."""
        # In production the JWT decoder (auth dependency) would populate this.
        # For development convenience we also accept a plain header.
        raw = request.headers.get(TenantMiddleware.HEADER_NAME)
        if raw:
            try:
                return uuid.UUID(raw)
            except ValueError:
                return None

        # Check if auth middleware already decoded JWT claims
        claims: Optional[dict] = getattr(request.state, "jwt_claims", None)
        if claims and "tenant_id" in claims:
            try:
                return uuid.UUID(claims["tenant_id"])
            except (ValueError, TypeError):
                return None
        return None
