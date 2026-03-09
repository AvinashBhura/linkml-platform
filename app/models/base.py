"""SQLAlchemy declarative base with tenant-isolation and timestamp mixins."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, String, event
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, declared_attr, mapped_column


class Base(DeclarativeBase):
    """Global declarative base — all models inherit from this."""
    pass


# ── Mixins ───────────────────────────────────────────────────────────────────


class TimestampMixin:
    """Adds created_at / updated_at columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class TenantMixin:
    """Row-level tenant isolation.

    Every model that includes this mixin gets a ``tenant_id`` FK.
    The ``_apply_tenant_filter`` event listener ensures queries are
    automatically scoped to the active tenant when one is set on
    the session's ``info`` dict (key ``tenant_id``).
    """

    @declared_attr
    def tenant_id(cls) -> Mapped[uuid.UUID]:  # noqa: N805
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )


# ── Automatic tenant filtering ───────────────────────────────────────────────


@event.listens_for(Session, "do_orm_execute")
def _apply_tenant_filter(orm_execute_state):
    """Automatically inject a WHERE tenant_id = :tid clause.

    Activated only when the session carries ``info["tenant_id"]``.
    Models must use :class:`TenantMixin` for this to apply.
    """
    tid = orm_execute_state.session.info.get("tenant_id")
    if tid is None:
        return

    if orm_execute_state.is_select:
        mapper = orm_execute_state.bind_arguments.get("mapper")
        if mapper is not None:
            entity = mapper.entity
            if hasattr(entity, "tenant_id"):
                orm_execute_state.statement = orm_execute_state.statement.filter_by(
                    tenant_id=tid,
                )
