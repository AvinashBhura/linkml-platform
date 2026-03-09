"""GitOps service — branching, versioning, PR workflows, and GitHub/GitLab integration."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from typing import Optional

import structlog
import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.governance import PullRequest
from ..models.schema import SchemaBranch, SchemaProject, SchemaStatus, SchemaVersion
from ..schemas.diff import SemanticDiffResult
from ..services.linkml_engine import LinkMLEngineService
from ..services.semantic_diff import SemanticDiffService

logger = structlog.get_logger(__name__)


class GitOpsService:
    """Manages branching, versioning, pull requests, and external Git integration."""

    def __init__(self) -> None:
        self._engine = LinkMLEngineService()
        self._differ = SemanticDiffService()

    # ── Branch operations ────────────────────────────────────────────────

    async def create_branch(
        self,
        db: AsyncSession,
        project_id: uuid.UUID,
        branch_name: str,
        from_branch: str = "main",
        tenant_id: uuid.UUID | None = None,
    ) -> SchemaBranch:
        """Create a new branch forked from an existing one."""
        # Find source branch
        result = await db.execute(
            select(SchemaBranch).where(
                SchemaBranch.project_id == project_id,
                SchemaBranch.name == from_branch,
            )
        )
        source = result.scalar_one_or_none()
        if not source:
            raise ValueError(f"Source branch '{from_branch}' not found.")

        branch = SchemaBranch(
            project_id=project_id,
            name=branch_name,
            is_default=False,
            head_version_id=source.head_version_id,
            tenant_id=tenant_id or source.tenant_id,
        )
        db.add(branch)
        await db.flush()
        logger.info("branch_created", branch=branch_name, from_branch=from_branch)
        return branch

    # ── Commit / Version ─────────────────────────────────────────────────

    async def commit_version(
        self,
        db: AsyncSession,
        branch_id: uuid.UUID,
        yaml_content: str,
        commit_message: str,
        author_id: uuid.UUID,
        version: str = "0.1.0",
        tenant_id: uuid.UUID | None = None,
    ) -> SchemaVersion:
        """Create a new immutable schema version on a branch."""
        # Validate the YAML first
        report = await self._engine.validate_schema(yaml_content)
        if not report.is_valid:
            errors = "; ".join(i.message for i in report.issues if i.severity == "ERROR")
            raise ValueError(f"Schema validation failed: {errors}")

        # Get the branch
        result = await db.execute(select(SchemaBranch).where(SchemaBranch.id == branch_id))
        branch = result.scalar_one_or_none()
        if not branch:
            raise ValueError(f"Branch '{branch_id}' not found.")

        ast_hash = self._engine.compute_ast_hash(yaml_content)

        schema_version = SchemaVersion(
            branch_id=branch_id,
            parent_version_id=branch.head_version_id,
            version=version,
            yaml_content=yaml_content,
            ast_hash=ast_hash,
            commit_message=commit_message,
            author_id=author_id,
            status=SchemaStatus.DRAFT,
            tenant_id=tenant_id or branch.tenant_id,
        )
        db.add(schema_version)
        await db.flush()

        # Update branch head
        branch.head_version_id = schema_version.id
        await db.flush()

        logger.info(
            "version_committed",
            branch=branch.name,
            version=version,
            ast_hash=ast_hash[:12],
        )
        return schema_version

    # ── Pull Requests ────────────────────────────────────────────────────

    async def create_pull_request(
        self,
        db: AsyncSession,
        title: str,
        description: str,
        source_branch_id: uuid.UUID,
        target_branch_id: uuid.UUID,
        author_id: uuid.UUID,
        tenant_id: uuid.UUID | None = None,
    ) -> PullRequest:
        """Create a pull request with an automatic semantic diff."""
        # Fetch branches and their head versions
        src_result = await db.execute(
            select(SchemaBranch).where(SchemaBranch.id == source_branch_id)
        )
        tgt_result = await db.execute(
            select(SchemaBranch).where(SchemaBranch.id == target_branch_id)
        )
        src_branch = src_result.scalar_one_or_none()
        tgt_branch = tgt_result.scalar_one_or_none()

        if not src_branch or not tgt_branch:
            raise ValueError("Source or target branch not found.")
        if not src_branch.head_version_id:
            raise ValueError("Source branch has no versions.")

        # Compute semantic diff if target has a version
        diff_data: dict = {}
        if tgt_branch.head_version_id:
            src_ver = await db.get(SchemaVersion, src_branch.head_version_id)
            tgt_ver = await db.get(SchemaVersion, tgt_branch.head_version_id)
            if src_ver and tgt_ver:
                diff_result = await self._differ.diff(tgt_ver.yaml_content, src_ver.yaml_content)
                diff_data = diff_result.model_dump(mode="json")

        pr = PullRequest(
            title=title,
            description=description,
            source_branch_id=source_branch_id,
            target_branch_id=target_branch_id,
            source_version_id=src_branch.head_version_id,
            status="open",
            semantic_diff=diff_data,
            author_id=author_id,
            tenant_id=tenant_id or src_branch.tenant_id,
        )
        db.add(pr)
        await db.flush()
        logger.info("pull_request_created", pr_id=str(pr.id), title=title)
        return pr

    async def merge_pull_request(
        self,
        db: AsyncSession,
        pr_id: uuid.UUID,
        merger_id: uuid.UUID,
    ) -> SchemaVersion:
        """Merge a pull request — copies source head to target branch."""
        pr = await db.get(PullRequest, pr_id)
        if not pr:
            raise ValueError("Pull request not found.")
        if pr.status != "open":
            raise ValueError(f"PR is '{pr.status}', cannot merge.")

        src_version = await db.get(SchemaVersion, pr.source_version_id)
        if not src_version:
            raise ValueError("Source version not found.")

        tgt_branch = await db.get(SchemaBranch, pr.target_branch_id)
        if not tgt_branch:
            raise ValueError("Target branch not found.")

        # Create a merge commit on the target branch
        merged_version = SchemaVersion(
            branch_id=tgt_branch.id,
            parent_version_id=tgt_branch.head_version_id,
            version=src_version.version,
            yaml_content=src_version.yaml_content,
            ast_hash=src_version.ast_hash,
            commit_message=f"Merge PR: {pr.title}",
            author_id=merger_id,
            status=SchemaStatus.DRAFT,
            tenant_id=tgt_branch.tenant_id,
        )
        db.add(merged_version)
        await db.flush()

        tgt_branch.head_version_id = merged_version.id
        pr.status = "merged"
        await db.flush()

        logger.info("pull_request_merged", pr_id=str(pr_id))
        return merged_version

    # ── GitHub / GitLab Integration ──────────────────────────────────────

    async def push_to_github(
        self,
        yaml_content: str,
        repo_url: str,
        file_path: str,
        branch: str = "main",
        commit_message: str = "Update LinkML schema",
        github_token: str = "",
    ) -> dict:
        """Push a schema to a GitHub repository via PyGithub."""
        return await asyncio.to_thread(
            self._sync_push_github,
            yaml_content, repo_url, file_path, branch, commit_message, github_token,
        )

    @staticmethod
    def _sync_push_github(
        yaml_content: str,
        repo_url: str,
        file_path: str,
        branch: str,
        commit_message: str,
        token: str,
    ) -> dict:
        from github import Github, GithubException

        # Extract owner/repo from URL
        parts = repo_url.rstrip("/").split("/")
        repo_name = f"{parts[-2]}/{parts[-1]}".replace(".git", "")

        g = Github(token)
        try:
            repo = g.get_repo(repo_name)
            try:
                contents = repo.get_contents(file_path, ref=branch)
                result = repo.update_file(
                    file_path, commit_message, yaml_content, contents.sha, branch=branch
                )
                return {"action": "updated", "sha": result["commit"].sha}
            except Exception:
                result = repo.create_file(
                    file_path, commit_message, yaml_content, branch=branch
                )
                return {"action": "created", "sha": result["commit"].sha}
        except GithubException as exc:
            raise RuntimeError(f"GitHub push failed: {exc}") from exc
        finally:
            g.close()

    async def pull_from_github(
        self,
        repo_url: str,
        file_path: str,
        branch: str = "main",
        github_token: str = "",
    ) -> str:
        """Pull a schema file from a GitHub repository."""
        return await asyncio.to_thread(
            self._sync_pull_github, repo_url, file_path, branch, github_token
        )

    @staticmethod
    def _sync_pull_github(
        repo_url: str, file_path: str, branch: str, token: str
    ) -> str:
        from github import Github, GithubException

        parts = repo_url.rstrip("/").split("/")
        repo_name = f"{parts[-2]}/{parts[-1]}".replace(".git", "")

        g = Github(token)
        try:
            repo = g.get_repo(repo_name)
            contents = repo.get_contents(file_path, ref=branch)
            return contents.decoded_content.decode("utf-8")
        except GithubException as exc:
            raise RuntimeError(f"GitHub pull failed: {exc}") from exc
        finally:
            g.close()
