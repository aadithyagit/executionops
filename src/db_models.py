"""
db_models.py — SQLAlchemy ORM layer supporting SQLite (local/demo) and PostgreSQL.

Provides database-agnostic models and session helpers so ExecutionOps can run
on zero-config SQLite locally or switch to PostgreSQL by setting DATABASE_URL.
"""

from __future__ import annotations

from typing import Generator, Optional

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import load_settings


class Base(DeclarativeBase):
    pass


class IncidentORM(Base):
    __tablename__ = "incidents"

    incident_id = Column(String(64), primary_key=True)
    title = Column(Text, nullable=False)
    description = Column(Text, nullable=False)
    application = Column(String(128), nullable=False)
    environment = Column(String(64), nullable=False, index=True)
    severity = Column(String(32), nullable=False, index=True)
    status = Column(String(64), nullable=False, default="Open", index=True)
    error_rate = Column(Float, nullable=False, default=0.0)
    avg_latency_ms = Column(Float, nullable=False, default=0.0)
    affected_users = Column(Integer, nullable=False, default=0)
    business_impact = Column(Float, nullable=False, default=0.0)
    root_cause = Column(Text, nullable=False, default="")
    recommended_remediation = Column(Text, nullable=False, default="")
    assigned_owner = Column(String(128), nullable=False, default="")
    resolution_notes = Column(Text, nullable=False, default="")
    risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(32), nullable=False, default="Low")
    is_demo = Column(Integer, nullable=False, default=0)
    created_at = Column(String(64), nullable=False, index=True)
    updated_at = Column(String(64), nullable=False)


class RecommendationORM(Base):
    __tablename__ = "recommendations"

    rec_id = Column(String(64), primary_key=True)
    incident_id = Column(String(64), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    action = Column(Text, nullable=False)
    reason = Column(Text, nullable=False)
    expected_benefit = Column(Text, nullable=False)
    risk_level = Column(String(32), nullable=False)
    requires_approval = Column(Integer, nullable=False, default=1)
    verification_steps = Column(Text, nullable=False, default="")
    status = Column(String(32), nullable=False, default="Pending", index=True)
    created_at = Column(String(64), nullable=False)


class ApprovalDecisionORM(Base):
    __tablename__ = "approval_decisions"

    approval_id = Column(String(64), primary_key=True)
    rec_id = Column(String(64), ForeignKey("recommendations.rec_id"), nullable=False, index=True)
    incident_id = Column(String(64), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    decision = Column(String(32), nullable=False)
    decision_maker = Column(String(128), nullable=False)
    comments = Column(Text, nullable=False, default="")
    decided_at = Column(String(64), nullable=False)


class StatusHistoryORM(Base):
    __tablename__ = "status_history"

    history_id = Column(String(64), primary_key=True)
    incident_id = Column(String(64), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    from_status = Column(String(64), nullable=False)
    to_status = Column(String(64), nullable=False)
    changed_by = Column(String(128), nullable=False)
    notes = Column(Text, nullable=False, default="")
    changed_at = Column(String(64), nullable=False)


class AuditEventORM(Base):
    __tablename__ = "audit_events"

    event_id = Column(String(64), primary_key=True)
    incident_id = Column(String(64), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    actor = Column(String(128), nullable=False)
    description = Column(Text, nullable=False)
    occurred_at = Column(String(64), nullable=False, index=True)


class MetaORM(Base):
    __tablename__ = "meta"

    key = Column(String(128), primary_key=True)
    value = Column(Text, nullable=False)


class UserORM(Base):
    __tablename__ = "users"

    username = Column(String(64), primary_key=True)
    display_name = Column(String(128), nullable=False)
    role = Column(String(32), nullable=False)
    password_hash = Column(Text, nullable=False)
    is_demo = Column(Integer, nullable=False, default=1)
    created_at = Column(String(64), nullable=False)


class IngestedWebhookORM(Base):
    __tablename__ = "ingested_webhooks"

    idempotency_key = Column(String(128), primary_key=True)
    source = Column(String(64), nullable=False)
    incident_id = Column(String(64), ForeignKey("incidents.incident_id"), nullable=True)
    payload_sha256 = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="processed")
    received_at = Column(String(64), nullable=False, index=True)


class RemediationExecutionORM(Base):
    __tablename__ = "remediation_executions"

    execution_id = Column(String(64), primary_key=True)
    rec_id = Column(String(64), ForeignKey("recommendations.rec_id"), nullable=False, index=True)
    incident_id = Column(String(64), ForeignKey("incidents.incident_id"), nullable=False, index=True)
    stage = Column(String(64), nullable=False)  # approved | simulated | verified | rolled_back
    actor = Column(String(128), nullable=False)
    simulation_mode = Column(Boolean, nullable=False, default=True)
    outcome = Column(Text, nullable=False, default="")
    rollback_notes = Column(Text, nullable=False, default="")
    created_at = Column(String(64), nullable=False)


class SchemaMigrationORM(Base):
    __tablename__ = "schema_migrations"

    version = Column(String(32), primary_key=True)
    description = Column(Text, nullable=False)
    applied_at = Column(String(64), nullable=False)


Index("idx_incidents_app_status", IncidentORM.application, IncidentORM.status)


def build_engine(database_url: Optional[str] = None):
    """Create a SQLAlchemy engine tuned for either SQLite or PostgreSQL."""
    url = database_url or load_settings().database_url
    kwargs = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
    return create_engine(url, **kwargs)


def create_session_factory(database_url: Optional[str] = None):
    engine = build_engine(database_url)
    return engine, sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_session(database_url: Optional[str] = None) -> Generator[Session, None, None]:
    _, SessionLocal = create_session_factory(database_url)
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
