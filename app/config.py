"""Application configuration via environment variables (Pydantic Settings).

All paths and secrets are injected through env vars, making the app
fully portable across machines and environments.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralised, env-driven configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────────────────────
    app_name: str = "LinkML Platform"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # ── Database ─────────────────────────────────────────────────────────
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/linkml_platform"
    database_echo: bool = False
    database_pool_size: int = 20
    database_max_overflow: int = 10

    # ── Redis / Celery ───────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # ── AWS ──────────────────────────────────────────────────────────────
    aws_region: str = "us-east-1"
    aws_s3_bucket: str = "linkml-platform-artifacts"
    aws_kms_key_id: str = ""  # per-tenant override available
    aws_neptune_endpoint: str = ""
    aws_neptune_port: int = 8182

    # ── Auth / JWT ───────────────────────────────────────────────────────
    jwt_secret_key: str = "CHANGE-ME-IN-PRODUCTION"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    sso_provider: Literal["cognito", "okta", "azure_ad", "none"] = "none"
    sso_issuer_url: str = ""
    sso_audience: str = ""

    # ── SPARQL ───────────────────────────────────────────────────────────
    sparql_endpoint: str = ""

    # ── Feature Flags ────────────────────────────────────────────────────
    enable_websockets: bool = True
    enable_semantic_search: bool = False  # requires sentence-transformers


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
