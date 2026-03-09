"""Pydantic contracts for auth and user management endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


# ── Tenant ───────────────────────────────────────────────────────────────────


class TenantCreate(BaseModel):
    name: str = Field(..., max_length=255, examples=["Acme Corp"])
    slug: str = Field(..., max_length=128, pattern=r"^[a-z0-9\-]+$", examples=["acme-corp"])
    kms_key_arn: Optional[str] = Field(default="", examples=["arn:aws:kms:us-east-1:..."])


class TenantResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── User ─────────────────────────────────────────────────────────────────────


class UserCreate(BaseModel):
    email: str = Field(..., max_length=320, examples=["alice@acme.com"])
    display_name: str = Field(default="", max_length=255)
    sso_subject: Optional[str] = None


class UserResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Auth / Token ─────────────────────────────────────────────────────────────


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., description="Seconds until expiry")


class TokenClaims(BaseModel):
    sub: str
    tenant_id: str
    email: Optional[str] = None
    roles: list[str] = Field(default_factory=list)
