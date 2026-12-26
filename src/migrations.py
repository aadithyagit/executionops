"""
migrations.py — Lightweight versioned schema migrations for ExecutionOps.

Works identically across SQLite and PostgreSQL using SQLAlchemy so local demos
and PostgreSQL deployments share a single reproducible migration ledger.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable, List, Optional, Tuple

from sqlalchemy import Engine, inspect, select, text

from src.db_models import Base, SchemaMigrationORM, build_engine

logger = logging.getLogger(__name__)

MigrationFn = Callable[[Engine], None]


def _migration_001_core_schema(engine: Engine) -> None:
    """Create core operational, RBAC, ingestion, and remediation lifecycle tables."""
    Base.metadata.create_all(bind=engine)


def _migration_002_legacy_is_demo_column(engine: Engine) -> None:
    """Ensure legacy SQLite databases created before v1.1 include incidents.is_demo."""
    insp = inspect(engine)
    if "incidents" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("incidents")}
    if "is_demo" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE incidents ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0"))


def _migration_003_incident_service_index(engine: Engine) -> None:
    """Add composite index supporting correlation and dashboard queries."""
    insp = inspect(engine)
    if "incidents" not in insp.get_table_names():
        return
    existing = {idx.get("name") for idx in insp.get_indexes("incidents")}
    if "idx_incidents_app_status" not in existing:
        with engine.begin() as conn:
            conn.execute(
                text("CREATE INDEX IF NOT EXISTS idx_incidents_app_status ON incidents (application, status)")
            )


MIGRATIONS: List[Tuple[str, str, MigrationFn]] = [
    ("001", "Create core, RBAC, webhook idempotency, and remediation execution tables", _migration_001_core_schema),
    ("002", "Ensure incidents.is_demo exists on legacy SQLite databases", _migration_002_legacy_is_demo_column),
    ("003", "Add composite index idx_incidents_app_status", _migration_003_incident_service_index),
]


def run_migrations(database_url: Optional[str] = None, engine: Optional[Engine] = None) -> List[str]:
    """Apply all pending migrations idempotently and return newly applied version IDs."""
    eng = engine or build_engine(database_url)
    Base.metadata.create_all(bind=eng, tables=[SchemaMigrationORM.__table__])

    applied_now: List[str] = []
    with eng.begin() as conn:
        already = set(conn.execute(select(SchemaMigrationORM.version)).scalars().all())

    for version, description, fn in MIGRATIONS:
        if version in already:
            continue
        fn(eng)
        with eng.begin() as conn:
            conn.execute(
                SchemaMigrationORM.__table__.insert().values(
                    version=version,
                    description=description,
                    applied_at=datetime.now(timezone.utc).isoformat(),
                )
            )
        applied_now.append(version)
        logger.info("Applied migration %s: %s", version, description)
    return applied_now


def get_applied_migrations(database_url: Optional[str] = None, engine: Optional[Engine] = None) -> List[dict]:
    """Return ordered list of applied schema migrations."""
    eng = engine or build_engine(database_url)
    Base.metadata.create_all(bind=eng, tables=[SchemaMigrationORM.__table__])
    with eng.begin() as conn:
        rows = conn.execute(
            select(
                SchemaMigrationORM.version,
                SchemaMigrationORM.description,
                SchemaMigrationORM.applied_at,
            ).order_by(SchemaMigrationORM.version)
        ).all()
    return [{"version": r.version, "description": r.description, "applied_at": r.applied_at} for r in rows]
