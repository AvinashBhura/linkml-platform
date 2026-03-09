"""Dependency injection providers for FastAPI."""

from __future__ import annotations

import uuid
from typing import AsyncGenerator, Optional

import structlog
from fastapi import Depends, Header, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import Settings, get_settings

logger = structlog.get_logger(__name__)

# ── Database engine (lazy singleton) ─────────────────────────────────────────

_engine = None
_session_factory: Optional[async_sessionmaker] = None


def _get_engine(settings: Settings):
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.database_echo,
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
        )
    return _engine


def _get_session_factory(settings: Settings) -> async_sessionmaker:
    global _session_factory
    if _session_factory is None:
        engine = _get_engine(settings)
        _session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return _session_factory


# ── Public dependencies ──────────────────────────────────────────────────────


async def get_db(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> AsyncGenerator[AsyncSession, None]:
    """Yield an async DB session scoped to the request.

    Automatically sets ``tenant_id`` on the session info so the
    TenantMixin auto-filter engages.
    """
    factory = _get_session_factory(settings)
    async with factory() as session:
        tenant_id: Optional[uuid.UUID] = getattr(request.state, "tenant_id", None)
        if tenant_id:
            session.info["tenant_id"] = tenant_id

        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_current_user_id(request: Request) -> uuid.UUID:
    """Extract user_id from request state (set by auth flow).

    For development, accepts ``X-User-ID`` header as fallback.
    """
    user_id: Optional[uuid.UUID] = getattr(request.state, "user_id", None)
    if user_id:
        return user_id

    raw = request.headers.get("X-User-ID")
    if raw:
        try:
            uid = uuid.UUID(raw)
            request.state.user_id = uid
            return uid
        except ValueError:
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not determine authenticated user.",
    )


async def verify_jwt_token(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    settings: Settings = Depends(get_settings),
) -> Optional[dict]:
    """Decode and verify a Bearer JWT token.

    Returns decoded claims dict or None when SSO is disabled.
    Populates request.state with tenant_id and user_id from claims.
    """
    if settings.sso_provider == "none":
        return None

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token.",
        )

    token = authorization.removeprefix("Bearer ").strip()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            audience=settings.sso_audience or None,
        )
    except JWTError as exc:
        logger.warning("jwt_decode_failed", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc

    request.state.jwt_claims = claims
    if "sub" in claims:
        request.state.user_id = claims["sub"]
    if "tenant_id" in claims:
        try:
            request.state.tenant_id = uuid.UUID(claims["tenant_id"])
        except ValueError:
            pass

    return claims
