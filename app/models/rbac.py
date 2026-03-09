"""RBAC models — roles, permissions, and user-role assignments."""

from __future__ import annotations

import uuid
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TenantMixin, TimestampMixin


class RoleScope(str, PyEnum):
    """Level at which a role assignment applies."""
    TENANT = "tenant"
    PROJECT = "project"
    BRANCH = "branch"


class Role(Base, TenantMixin, TimestampMixin):
    """Named role with a set of permission grants."""

    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_role_tenant_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(512), default="")
    permissions: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # permissions example: {"schema:read": true, "schema:write": true, "pr:approve": true}

    def __repr__(self) -> str:
        return f"<Role {self.name}>"


class UserRole(Base, TenantMixin, TimestampMixin):
    """Assignment of a role to a user, optionally scoped to a project or branch."""

    __tablename__ = "user_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id", "scope", "scope_id", name="uq_user_role_scope"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[RoleScope] = mapped_column(Enum(RoleScope), default=RoleScope.TENANT)
    scope_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), default=None)
    # scope_id references the project_id or branch_id depending on scope

    def __repr__(self) -> str:
        return f"<UserRole user={self.user_id} role={self.role_id}>"
