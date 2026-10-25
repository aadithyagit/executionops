"""
recommendations.py — Remediation recommendation engine for ExecutionOps.

Maps root-cause patterns to concrete, human-reviewable remediation steps.
No commands are executed. All recommendations require human approval
before any action is taken.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List

from src.models import Recommendation, RecommendationRisk

# ---------------------------------------------------------------------------
# Recommendation templates
# ---------------------------------------------------------------------------
# Each template maps to a pattern keyword found in the suspected root cause.

_TEMPLATES = [
    {
        "keywords": ["database bottleneck", "connection pool", "slow queries", "db"],
        "action": "Investigate database performance and connection pool utilization",
        "reason": (
            "Elevated latency and/or error rates correlated with database signals "
            "suggest a database bottleneck may be contributing to the incident."
        ),
        "expected_benefit": (
            "Identify slow queries, lock contention, or pool exhaustion; "
            "resolve the root cause of latency degradation."
        ),
        "risk_level": RecommendationRisk.MEDIUM.value,
        "requires_approval": True,
        "verification_steps": [
            "Review slow-query logs (pg_stat_statements, MySQL slow log, etc.)",
            "Check connection pool utilization and wait times",
            "Inspect active transactions for long-running or blocking queries",
            "Review database CPU, I/O, and memory metrics",
            "Confirm query plan has not regressed after a recent schema change",
            "Verify that connection pool max-size is appropriate for current load",
        ],
    },
    {
        "keywords": ["application exception", "http 500", "500", "dependency failure", "code bug"],
        "action": "Inspect application logs and verify recent deployment health",
        "reason": (
            "Elevated HTTP 500 error rates indicate unhandled application exceptions "
            "or a failing downstream dependency."
        ),
        "expected_benefit": (
            "Identify the exception type and call stack; "
            "determine whether a rollback or hotfix is required."
        ),
        "risk_level": RecommendationRisk.HIGH.value,
        "requires_approval": True,
        "verification_steps": [
            "Search application logs for WARN/ERROR entries around incident start time",
            "Check the health status of all downstream services and APIs",
            "Review the most recent deployment or configuration change",
            "Confirm error rate trend after any corrective action",
            "Validate integration tests pass on the candidate fix",
            "Coordinate rollback with the release team if a deployment is suspect",
        ],
    },
    {
        "keywords": ["memory pressure", "memory leak", "oom", "heap"],
        "action": "Analyze memory utilization and assess for leak or misconfiguration",
        "reason": (
            "Memory-related signals suggest a process is consuming excessive heap memory, "
            "potentially due to a leak or an undersized memory limit."
        ),
        "expected_benefit": (
            "Prevent OOM kills, service restarts, and cascading failures "
            "caused by memory exhaustion."
        ),
        "risk_level": RecommendationRisk.MEDIUM.value,
        "requires_approval": True,
        "verification_steps": [
            "Review memory utilization charts for the affected service over the last 24 hours",
            "Check for steady memory growth trends (a hallmark of leaks)",
            "Inspect garbage-collection logs for excessive GC pauses",
            "Review heap dumps or memory profiles if available",
            "Assess whether the memory limit is appropriate for the workload",
            "Verify that temporary files and caches are being cleared appropriately",
        ],
    },
    {
        "keywords": ["authentication", "identity provider", "idp", "credentials", "oauth", "sso"],
        "action": "Verify identity provider availability and credential validity",
        "reason": (
            "Authentication failure signals suggest the identity provider may be unavailable "
            "or that credentials / certificates have expired."
        ),
        "expected_benefit": (
            "Restore authentication flows for affected users and services."
        ),
        "risk_level": RecommendationRisk.HIGH.value,
        "requires_approval": True,
        "verification_steps": [
            "Check identity provider status page and health endpoint",
            "Verify TLS certificate expiry dates for auth endpoints",
            "Inspect authentication logs for specific error codes (e.g., 401, 403)",
            "Confirm service account credentials have not expired or been revoked",
            "Test OAuth token exchange or SAML assertion manually from a clean client",
            "Review recent changes to network policies, firewalls, or DNS that affect IdP connectivity",
        ],
    },
    {
        "keywords": ["pipeline failure", "scheduled job", "batch", "etl", "workflow"],
        "action": "Investigate job executor and upstream data availability",
        "reason": (
            "Scheduled pipeline failures may be caused by upstream data unavailability, "
            "executor resource exhaustion, or dependency service failures."
        ),
        "expected_benefit": (
            "Resume data processing, prevent downstream data staleness, "
            "and restore SLA compliance for scheduled workflows."
        ),
        "risk_level": RecommendationRisk.LOW.value,
        "requires_approval": False,
        "verification_steps": [
            "Review job scheduler logs for the failed execution",
            "Check availability of upstream data sources and external APIs",
            "Verify executor resource limits (memory, CPU, disk) were not exceeded",
            "Inspect dependency service health that the pipeline relies upon",
            "Confirm that any recent schema or format changes in source data were handled",
            "Re-run the job in a controlled test environment before production retry",
        ],
    },
    {
        "keywords": ["capacity constraint", "scaling", "traffic spike", "throughput"],
        "action": "Review resource utilization and evaluate scaling configuration",
        "reason": (
            "High user impact combined with elevated latency suggests the service "
            "may not have sufficient compute capacity to handle current request volume."
        ),
        "expected_benefit": (
            "Reduce latency, improve availability, and prevent service degradation "
            "under sustained high traffic."
        ),
        "risk_level": RecommendationRisk.MEDIUM.value,
        "requires_approval": True,
        "verification_steps": [
            "Check CPU and memory utilization across service instances",
            "Review auto-scaling policies and verify they are configured correctly",
            "Confirm request-per-second volume against known service capacity limits",
            "Inspect load balancer metrics for queue depths or connection timeouts",
            "Evaluate whether a manual scaling action is warranted as a temporary measure",
            "Review caching layers for opportunities to reduce backend load",
        ],
    },
    {
        "keywords": ["elevated error rate", "error rate", "dependency", "configuration change"],
        "action": "Review recent changes and inspect dependency health",
        "reason": (
            "An elevated error rate without a more specific diagnosis may indicate "
            "a recent configuration or deployment change, or a dependency failure."
        ),
        "expected_benefit": (
            "Identify and revert or mitigate the change causing the error rate elevation."
        ),
        "risk_level": RecommendationRisk.MEDIUM.value,
        "requires_approval": False,
        "verification_steps": [
            "Review the deployment and configuration change log for the past 24 hours",
            "Check the health of all direct dependencies (databases, APIs, queues)",
            "Inspect error messages in application logs for a common pattern",
            "Confirm alerting thresholds and confirm the incident is not a false positive",
            "Coordinate with the on-call team to determine a rollback plan if needed",
        ],
    },
    {
        "keywords": ["performance", "latency", "slow", "sluggish", "response time", "load time"],
        "action": "Profile request latency percentiles and inspect thread/connection pools",
        "reason": (
            "Latency degradation indicates bottlenecks in downstream calls, database locks, "
            "or saturated execution thread pools."
        ),
        "expected_benefit": (
            "Identify the specific slow call stack or external dependency and recover baseline response times."
        ),
        "risk_level": RecommendationRisk.LOW.value,
        "requires_approval": False,
        "verification_steps": [
            "Inspect distributed traces (p95 and p99) for slowest spans and operations",
            "Verify thread pool saturation and queue depth across backend application nodes",
            "Check ingress gateway and reverse proxy response latency metrics",
            "Review cache hit rates (Redis/Memcached) for sudden regressions",
            "Confirm client network round-trip time vs backend server processing time",
        ],
    },
    {
        "keywords": ["payment", "external dependency", "third-party", "vendor", "gateway", "checkout"],
        "action": "Verify third-party integration health and evaluate fallback/circuit-breaker",
        "reason": (
            "External vendor or payment service timeouts directly halt transactions and require verification of vendor status."
        ),
        "expected_benefit": (
            "Restore transactions or enable circuit breaker to prevent user-facing failures."
        ),
        "risk_level": RecommendationRisk.HIGH.value,
        "requires_approval": True,
        "verification_steps": [
            "Check official status page and incident board of the external vendor or payment provider",
            "Review outbound HTTP client timeout settings and retry backoff logs",
            "Verify API credentials, signing keys, and webhook endpoints are intact",
            "Check circuit breaker metrics to verify if traffic is failing fast or queueing",
            "Enable alternative payment routing or backup gateway if configured",
        ],
    },
]

# General-purpose fallback recommendation
_FALLBACK_TEMPLATE = {
    "action": "Conduct systematic incident investigation following runbook procedures",
    "reason": "No specific pattern matched this incident. A structured investigation is recommended.",
    "expected_benefit": "Identify the root cause and reduce time to resolution.",
    "risk_level": RecommendationRisk.LOW.value,
    "requires_approval": False,
    "verification_steps": [
        "Gather all available metrics and logs for the affected service",
        "Check for recent deployments, configuration changes, or infrastructure events",
        "Engage the on-call owner and relevant SMEs",
        "Document findings in the incident record",
        "Update the status to reflect the investigation progress",
    ],
}


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

def generate_recommendations(
    incident_dict: dict,
    suspected_cause: str,
) -> List[Recommendation]:
    """
    Generate a list of Recommendation objects for a given incident and cause.

    Parameters
    ----------
    incident_dict   : Incident row dictionary
    suspected_cause : Text output from the root-cause analysis engine

    Returns
    -------
    List of Recommendation objects (not yet persisted to the database)
    """
    incident_id = incident_dict.get("incident_id", "UNKNOWN")
    cause_lower = suspected_cause.lower()

    matched_templates = []
    for tmpl in _TEMPLATES:
        if any(kw in cause_lower for kw in tmpl["keywords"]):
            matched_templates.append(tmpl)

    if not matched_templates:
        matched_templates = [_FALLBACK_TEMPLATE]

    recommendations: List[Recommendation] = []
    for tmpl in matched_templates[:3]:   # cap at 3 per incident
        rec = Recommendation(
            incident_id=incident_id,
            action=tmpl["action"],
            reason=tmpl["reason"],
            expected_benefit=tmpl["expected_benefit"],
            risk_level=tmpl["risk_level"],
            requires_approval=tmpl["requires_approval"],
            verification_steps=tmpl["verification_steps"],
        )
        recommendations.append(rec)

    return recommendations
