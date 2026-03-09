"""GitOps endpoints — branches, pull requests, merge, and GitHub integration."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_current_user_id, get_db
from ..schemas.governance import PullRequestCreate, PullRequestResponse
from ..services.gitops import GitOpsService

router = APIRouter(prefix="/git", tags=["GitOps"])

_gitops = GitOpsService()


@router.post("/pull-requests", response_model=PullRequestResponse, status_code=201)
async def create_pull_request(
    body: PullRequestCreate,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Create a pull request with automatic semantic diff computation."""
    try:
        pr = await _gitops.create_pull_request(
            db,
            title=body.title,
            description=body.description,
            source_branch_id=body.source_branch_id,
            target_branch_id=body.target_branch_id,
            author_id=user_id,
        )
        return pr
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/pull-requests/{pr_id}/merge", status_code=200)
async def merge_pull_request(
    pr_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user_id),
):
    """Merge a pull request into the target branch."""
    try:
        version = await _gitops.merge_pull_request(db, pr_id, user_id)
        return {"status": "merged", "version_id": str(version.id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/push-github")
async def push_to_github(
    repo_url: str,
    file_path: str,
    yaml_content: str,
    branch: str = "main",
    github_token: str = "",
):
    """Push a schema to a GitHub repository."""
    try:
        result = await _gitops.push_to_github(
            yaml_content, repo_url, file_path, branch, github_token=github_token
        )
        return result
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/pull-github")
async def pull_from_github(
    repo_url: str,
    file_path: str,
    branch: str = "main",
    github_token: str = "",
):
    """Pull a schema from a GitHub repository."""
    try:
        content = await _gitops.pull_from_github(repo_url, file_path, branch, github_token)
        return {"yaml_content": content}
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
