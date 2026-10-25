"""
sample_data.py — Realistic sample incidents for ExecutionOps demo purposes.

ALL DATA IS SIMULATED. Labels clearly state this throughout the UI.
Incidents are only inserted once (controlled by the meta table flag).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import List

from src.database import (
    insert_audit_event,
    insert_incident,
    insert_recommendation,
    insert_status_history,
    is_sample_data_loaded,
    mark_sample_data_loaded,
)
from src.models import (
    AuditEvent,
    Incident,
    Recommendation,
    RiskLevel,
    Severity,
    StatusHistory,
)
from src.recommendations import generate_recommendations
from src.risk_scoring import score_incident
from src.root_cause import analyze_root_cause

logger = logging.getLogger(__name__)


def _ts(days_ago: float, hours_ago: float = 0) -> str:
    dt = datetime.utcnow() - timedelta(days=days_ago, hours=hours_ago)
    return dt.isoformat()


# ---------------------------------------------------------------------------
# Sample incident definitions
# ---------------------------------------------------------------------------

RAW_INCIDENTS = [
    {
        "title": "Payment API Latency Spike — Production",
        "description": (
            "The payment processing API is experiencing response times exceeding 4 seconds, "
            "causing timeout errors for customers attempting to complete purchases. "
            "Database connection pool utilization is at 95%. "
            "Approximately 12,000 transactions have been impacted in the last hour."
        ),
        "application": "Payment Gateway",
        "environment": "Production",
        "severity": Severity.CRITICAL.value,
        "status": "Investigating",
        "error_rate": 18.5,
        "avg_latency_ms": 4200.0,
        "affected_users": 12000,
        "business_impact": 120000.0,
        "root_cause": "Suspected database connection pool exhaustion causing query queuing",
        "recommended_remediation": "Investigate slow queries, increase connection pool size",
        "assigned_owner": "payments-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.3),
        "updated_at": _ts(0.2),
    },
    {
        "title": "Authentication Service — Elevated 401 Error Rate",
        "description": (
            "The authentication service is returning 401 Unauthorized errors at an abnormally "
            "high rate across all environments. Users are unable to log in. "
            "The OAuth token endpoint is returning malformed responses. "
            "Identity provider health check is failing intermittently."
        ),
        "application": "Auth Service",
        "environment": "Production",
        "severity": Severity.CRITICAL.value,
        "status": "Awaiting Approval",
        "error_rate": 42.0,
        "avg_latency_ms": 850.0,
        "affected_users": 35000,
        "business_impact": 200000.0,
        "root_cause": "Identity provider connectivity issue; possible certificate expiry",
        "recommended_remediation": "Verify IdP health, inspect certificate validity, rotate credentials",
        "assigned_owner": "platform-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(1.0),
        "updated_at": _ts(0.5),
    },
    {
        "title": "Database Connection Pool Exhaustion — Order Service",
        "description": (
            "The order management service has exhausted its PostgreSQL connection pool. "
            "New requests are failing with 'connection pool timeout' errors. "
            "Long-running transactions from a nightly report query are suspected. "
            "pg_stat_activity shows 200 active connections against a pool limit of 200."
        ),
        "application": "Order Service",
        "environment": "Production",
        "severity": Severity.HIGH.value,
        "status": "Investigating",
        "error_rate": 31.0,
        "avg_latency_ms": 6500.0,
        "affected_users": 8500,
        "business_impact": 75000.0,
        "root_cause": "Database connection pool exhausted by long-running report queries",
        "recommended_remediation": "Kill long-running queries, increase pool size, add query timeout",
        "assigned_owner": "backend-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.5),
        "updated_at": _ts(0.4),
    },
    {
        "title": "Increased HTTP 500 Responses — Checkout Service",
        "description": (
            "Checkout service is returning HTTP 500 errors on approximately 22% of requests "
            "following a deployment at 14:30 UTC. Error logs indicate a NullPointerException "
            "in the discount-calculation module. Rollback has been discussed but not approved."
        ),
        "application": "Checkout Service",
        "environment": "Production",
        "severity": Severity.HIGH.value,
        "status": "Awaiting Approval",
        "error_rate": 22.0,
        "avg_latency_ms": 1800.0,
        "affected_users": 6000,
        "business_impact": 55000.0,
        "root_cause": "NullPointerException in discount-calculation module after v2.4.1 deployment",
        "recommended_remediation": "Rollback to v2.4.0, inspect discount module null checks",
        "assigned_owner": "checkout-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.25),
        "updated_at": _ts(0.15),
    },
    {
        "title": "Memory Utilization Spike — Recommendation Engine",
        "description": (
            "The machine-learning recommendation engine is consuming 92% of available heap memory. "
            "Garbage collection pauses are exceeding 8 seconds. "
            "The process was restarted twice in the last 4 hours but memory growth resumes within 30 minutes. "
            "Suspected memory leak in the model inference cache."
        ),
        "application": "Recommendation Engine",
        "environment": "Production",
        "severity": Severity.HIGH.value,
        "status": "Investigating",
        "error_rate": 8.5,
        "avg_latency_ms": 3200.0,
        "affected_users": 25000,
        "business_impact": 40000.0,
        "root_cause": "Memory leak in inference cache causing progressive heap exhaustion",
        "recommended_remediation": "Heap dump analysis, cache size limits, redeploy with fix",
        "assigned_owner": "ml-platform@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.8),
        "updated_at": _ts(0.6),
    },
    {
        "title": "Nightly Data Pipeline Failure — Analytics ETL",
        "description": (
            "The nightly analytics ETL pipeline failed at 02:15 UTC. "
            "The upstream raw event storage returned access-denied errors. "
            "Downstream dashboards are showing stale data from the previous day. "
            "IAM role permissions may have been inadvertently modified during yesterday's infrastructure update."
        ),
        "application": "Analytics Pipeline",
        "environment": "Production",
        "severity": Severity.MEDIUM.value,
        "status": "Investigating",
        "error_rate": 100.0,
        "avg_latency_ms": 0.0,
        "affected_users": 150,
        "business_impact": 15000.0,
        "root_cause": "IAM role permission error blocking raw event storage access",
        "recommended_remediation": "Restore IAM permissions, re-run pipeline, validate output",
        "assigned_owner": "data-platform@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.6),
        "updated_at": _ts(0.5),
    },
    {
        "title": "API Gateway Timeout Spike — Mobile Backend",
        "description": (
            "The mobile application API gateway is reporting 30% of requests timing out. "
            "Request volume is 3.5× normal levels following a marketing campaign launch. "
            "Auto-scaling is enabled but instances are not scaling fast enough due to a 5-minute warm-up period."
        ),
        "application": "Mobile API Gateway",
        "environment": "Production",
        "severity": Severity.HIGH.value,
        "status": "Resolved",
        "error_rate": 30.0,
        "avg_latency_ms": 8000.0,
        "affected_users": 55000,
        "business_impact": 90000.0,
        "root_cause": "Traffic spike from marketing campaign exceeded auto-scaling capacity",
        "recommended_remediation": "Pre-warm instances, adjust scaling thresholds, implement request queuing",
        "assigned_owner": "mobile-platform@executionops.demo",
        "resolution_notes": (
            "Pre-warmed additional instances manually. Auto-scaling policies updated "
            "to reduce warm-up period to 90 seconds. Traffic normalized at 16:45 UTC."
        ),
        "created_at": _ts(3.0),
        "updated_at": _ts(2.8),
    },
    {
        "title": "Inventory Service — Intermittent 503 Responses",
        "description": (
            "The inventory management service is returning 503 Service Unavailable "
            "on approximately 5% of read requests. Health check endpoints are passing "
            "but individual product queries are failing. Suspected Redis cache cluster issue."
        ),
        "application": "Inventory Service",
        "environment": "Staging",
        "severity": Severity.MEDIUM.value,
        "status": "Open",
        "error_rate": 5.0,
        "avg_latency_ms": 950.0,
        "affected_users": 0,
        "business_impact": 0.0,
        "root_cause": "Suspected Redis cache cluster node failure causing fallback latency",
        "recommended_remediation": "Inspect Redis cluster health, promote replica, test failover",
        "assigned_owner": "backend-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.1),
        "updated_at": _ts(0.1),
    },
    {
        "title": "User Profile Service — High Read Latency",
        "description": (
            "User profile read operations are experiencing latency of 1.8 seconds "
            "against an SLA of 200 ms. The PostgreSQL EXPLAIN plan shows a sequential scan "
            "on the profiles table. A missing index is suspected after a schema migration "
            "dropped the composite index on (user_id, tenant_id)."
        ),
        "application": "User Profile Service",
        "environment": "Production",
        "severity": Severity.MEDIUM.value,
        "status": "Resolved",
        "error_rate": 0.5,
        "avg_latency_ms": 1800.0,
        "affected_users": 18000,
        "business_impact": 25000.0,
        "root_cause": "Missing composite index after schema migration",
        "recommended_remediation": "Recreate composite index concurrently without table lock",
        "assigned_owner": "backend-team@executionops.demo",
        "resolution_notes": (
            "Created index CONCURRENTLY on (user_id, tenant_id). "
            "Read latency returned to 95 ms p99 within 10 minutes."
        ),
        "created_at": _ts(5.0),
        "updated_at": _ts(4.8),
    },
    {
        "title": "Email Notification Service — Delivery Failures",
        "description": (
            "Transactional email delivery success rate dropped from 99.8% to 72%. "
            "The SMTP relay is returning connection refused errors. "
            "Third-party email provider status page shows a degraded service incident. "
            "Fallback provider is not configured."
        ),
        "application": "Notification Service",
        "environment": "Production",
        "severity": Severity.MEDIUM.value,
        "status": "Closed",
        "error_rate": 28.0,
        "avg_latency_ms": 500.0,
        "affected_users": 45000,
        "business_impact": 20000.0,
        "root_cause": "Third-party SMTP provider outage with no failover configured",
        "recommended_remediation": "Enable backup SMTP provider, add provider health monitoring",
        "assigned_owner": "platform-team@executionops.demo",
        "resolution_notes": (
            "Switched to backup SMTP provider. Email delivery restored. "
            "Post-incident action item: implement automatic SMTP failover."
        ),
        "created_at": _ts(7.0),
        "updated_at": _ts(6.5),
    },
    {
        "title": "Search Service — Index Lag Warning",
        "description": (
            "The product search index has fallen 45 minutes behind real-time inventory updates. "
            "Customers are seeing search results that do not reflect current stock status. "
            "Elasticsearch indexing throughput has dropped due to a misconfigured bulk API timeout."
        ),
        "application": "Search Service",
        "environment": "Production",
        "severity": Severity.LOW.value,
        "status": "Open",
        "error_rate": 0.2,
        "avg_latency_ms": 280.0,
        "affected_users": 5000,
        "business_impact": 8000.0,
        "root_cause": "Elasticsearch bulk indexing timeout causing indexer lag",
        "recommended_remediation": "Adjust bulk API timeout, increase indexing worker threads",
        "assigned_owner": "search-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.2),
        "updated_at": _ts(0.2),
    },
    {
        "title": "Dev Environment — CI/CD Pipeline Build Failures",
        "description": (
            "All CI/CD pipeline builds in the development environment are failing "
            "with dependency resolution errors. The internal package registry is unreachable. "
            "Engineers cannot deploy to development or run integration tests."
        ),
        "application": "CI/CD Platform",
        "environment": "Development",
        "severity": Severity.LOW.value,
        "status": "Investigating",
        "error_rate": 100.0,
        "avg_latency_ms": 0.0,
        "affected_users": 45,
        "business_impact": 5000.0,
        "root_cause": "Internal package registry unavailable due to disk space exhaustion",
        "recommended_remediation": "Free disk space on registry host, restart registry service",
        "assigned_owner": "devops-team@executionops.demo",
        "resolution_notes": "",
        "created_at": _ts(0.15),
        "updated_at": _ts(0.1),
    },
]


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

def load_sample_data(db_path=None) -> None:
    """
    Insert sample incidents, recommendations, and audit events if not already loaded.
    Idempotent: safe to call on every application startup.
    """
    kwargs = {"db_path": db_path} if db_path else {}

    if is_sample_data_loaded(**kwargs):
        logger.info("Sample data already loaded — skipping.")
        return

    logger.info("Loading %d sample incidents…", len(RAW_INCIDENTS))

    for raw in RAW_INCIDENTS:
        # Mark explicitly as demo record
        raw["is_demo"] = 1

        # Score the incident
        result = score_incident(raw)
        raw["risk_score"] = result.total_score
        raw["risk_level"] = result.risk_level

        # Ensure required fields
        if "incident_id" not in raw:
            import uuid
            raw["incident_id"] = f"INC-{uuid.uuid4().hex[:8].upper()}"

        # Insert incident
        insert_incident(raw, **kwargs)

        # Root-cause analysis + recommendations
        rca = analyze_root_cause(raw)
        recs = generate_recommendations(raw, rca.suspected_cause)
        for rec in recs:
            insert_recommendation(rec.to_dict(), **kwargs)

        # Initial audit event
        event = AuditEvent(
            incident_id=raw["incident_id"],
            event_type="creation",
            actor="system",
            description=f"[SIMULATED] Incident created: {raw['title']}",
        )
        insert_audit_event(event.to_dict(), **kwargs)

        # Status history (Open → current status)
        if raw["status"] != "Open":
            history = StatusHistory(
                incident_id=raw["incident_id"],
                from_status="Open",
                to_status=raw["status"],
                changed_by="system",
                notes="[SIMULATED] Automatic status transition for demo data",
            )
            insert_status_history(history.to_dict(), **kwargs)

    mark_sample_data_loaded(**kwargs)
    logger.info("Sample data load complete.")
