"""Audit logging middleware — records every mutating request."""

from __future__ import annotations

import uuid
from typing import Optional

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = structlog.get_logger(__name__)

# HTTP methods that represent mutations
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class AuditMiddleware(BaseHTTPMiddleware):
    """Log every mutating HTTP request to structured logs.

    Full database-backed audit logging is handled by the service layer;
    this middleware provides a catch-all request-level audit trail.
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)

        if request.method in _MUTATING_METHODS:
            tenant_id: Optional[uuid.UUID] = getattr(request.state, "tenant_id", None)
            user_id: Optional[str] = getattr(request.state, "user_id", None)

            logger.info(
                "audit_request",
                method=request.method,
                path=str(request.url.path),
                status_code=response.status_code,
                tenant_id=str(tenant_id) if tenant_id else None,
                user_id=user_id,
                client_ip=request.client.host if request.client else None,
            )

        return response
