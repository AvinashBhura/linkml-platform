"""Schema CRUD, branch management, and version operations."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_current_user_id, get_db
from ..models.schema import SchemaBranch, SchemaProject, SchemaVersion
from ..schemas.linkml_ops import (
    BranchCreate,
    BranchResponse,
    SchemaProjectCreate,
    SchemaProjectResponse,
    SchemaVersionCreate,
    SchemaVersionResponse,
)
from ..services.gitops import GitOpsService
from ..services.linkml_engine import LinkMLEngineService

router = APIRouter(prefix="/schemas", tags=["Schemas"])

_engine = LinkMLEngineService()
_gitops = GitOpsService()


# ── Projects ─────────────────────────────────────────────────────────────────


@router.post("/projects", response_model=SchemaProjectResponse, status_code=201)
async def create_project(
    body: SchemaProjectCreate,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Create a new schema project with a default 'main' branch."""
    from starlette.requests import Request
    from fastapi import Request as Req

    project = SchemaProject(
        name=body.name,
        description=body.description,
        domain=body.domain,
        tenant_id=uuid.uuid4(),  # will be overridden by middleware in prod
    )
    db.add(project)
    await db.flush()

    # Create default branch
    branch = SchemaBranch(
        project_id=project.id,
        name="main",
        is_default=True,
        tenant_id=project.tenant_id,
    )
    db.add(branch)
    await db.flush()

    return project


@router.get("/projects", response_model=list[SchemaProjectResponse])
async def list_projects(db: AsyncSession = Depends(get_db)):
    """List all schema projects for the current tenant."""
    result = await db.execute(select(SchemaProject))
    return result.scalars().all()


@router.get("/projects/{project_id}", response_model=SchemaProjectResponse)
async def get_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get a schema project by ID."""
    project = await db.get(SchemaProject, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


# ── Branches ─────────────────────────────────────────────────────────────────


@router.post(
    "/projects/{project_id}/branches",
    response_model=BranchResponse,
    status_code=201,
)
async def create_branch(
    project_id: uuid.UUID,
    body: BranchCreate,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Create a new branch forked from an existing branch."""
    try:
        branch = await _gitops.create_branch(
            db, project_id, body.name, body.from_branch
        )
        return branch
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get(
    "/projects/{project_id}/branches",
    response_model=list[BranchResponse],
)
async def list_branches(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(SchemaBranch).where(SchemaBranch.project_id == project_id)
    )
    return result.scalars().all()


# ── Versions ─────────────────────────────────────────────────────────────────


@router.post(
    "/branches/{branch_id}/versions",
    response_model=SchemaVersionResponse,
    status_code=201,
)
async def commit_version(
    branch_id: uuid.UUID,
    body: SchemaVersionCreate,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Commit a new schema version to a branch."""
    try:
        version = await _gitops.commit_version(
            db, branch_id, body.yaml_content,
            body.commit_message, user_id, body.version,
        )
        return version
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/versions/{version_id}", response_model=SchemaVersionResponse)
async def get_version(version_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    version = await db.get(SchemaVersion, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Version not found.")
    return version
