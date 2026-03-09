"""Admin endpoints — tenant and user management."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_db
from ..models.tenant import Tenant, User
from ..schemas.auth import TenantCreate, TenantResponse, UserCreate, UserResponse

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.post("/tenants", response_model=TenantResponse, status_code=201)
async def create_tenant(body: TenantCreate, db: AsyncSession = Depends(get_db)):
    """Create a new tenant (organisation)."""
    tenant = Tenant(
        name=body.name,
        slug=body.slug,
        kms_key_arn=body.kms_key_arn or "",
    )
    db.add(tenant)
    await db.flush()
    return tenant


@router.get("/tenants", response_model=list[TenantResponse])
async def list_tenants(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Tenant))
    return result.scalars().all()


@router.post("/users", response_model=UserResponse, status_code=201)
async def create_user(
    body: UserCreate,
    tenant_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Create a new user within a tenant."""
    user = User(
        tenant_id=tenant_id,
        email=body.email,
        display_name=body.display_name,
        sso_subject=body.sso_subject,
    )
    db.add(user)
    await db.flush()
    return user
