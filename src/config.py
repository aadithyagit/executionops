"""
config.py — Centralized environment configuration for ExecutionOps.

Reads environment variables with safe local defaults so the platform
runs out of the box without paid API keys or external infrastructure.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = BASE_DIR / "data" / "executionops.db"


@dataclass(frozen=True)
class Settings:
    """Validated runtime configuration."""

    app_name: str
    environment: str
    database_url: str
    sqlite_path: Path
    auth_secret: str
    auth_enabled: bool
    token_ttl_seconds: int
    log_level: str
    demo_mode: bool

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql") or self.database_url.startswith("postgres://")


def _parse_bool(value: str, default: bool) -> bool:
    if not value:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_settings() -> Settings:
    """Load settings from environment variables with safe defaults."""
    env_name = os.getenv("EXECUTIONOPS_ENV", "development").strip().lower()
    sqlite_override = os.getenv("EXECUTIONOPS_DB_PATH", "").strip()
    sqlite_path = Path(sqlite_override) if sqlite_override else DEFAULT_SQLITE_PATH

    raw_db_url = os.getenv("DATABASE_URL", "").strip()
    database_url = raw_db_url if raw_db_url else f"sqlite:///{sqlite_path.as_posix()}"
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    auth_secret = os.getenv("EXECUTIONOPS_AUTH_SECRET", "").strip()
    if not auth_secret:
        # Local demo fallback secret; never suitable for production.
        auth_secret = "executionops-local-dev-secret-change-in-prod"

    token_ttl = int(os.getenv("EXECUTIONOPS_TOKEN_TTL_SECONDS", "28800"))
    if token_ttl <= 0:
        token_ttl = 28800

    return Settings(
        app_name="ExecutionOps",
        environment=env_name,
        database_url=database_url,
        sqlite_path=sqlite_path,
        auth_secret=auth_secret,
        auth_enabled=_parse_bool(os.getenv("EXECUTIONOPS_AUTH_ENABLED", "true"), True),
        token_ttl_seconds=token_ttl,
        log_level=os.getenv("EXECUTIONOPS_LOG_LEVEL", "INFO").upper(),
        demo_mode=_parse_bool(os.getenv("EXECUTIONOPS_DEMO_MODE", "true"), True),
    )
