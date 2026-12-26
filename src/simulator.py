"""
simulator.py — Replayable synthetic incident scenario simulator for ExecutionOps.

Allows recruiters and engineers to trigger realistic outage scenarios and inspect
end-to-end NLU analysis, risk scoring, explainability, blast radius, and runbooks.
All scenarios are synthetic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from src.dependencies import ServiceTopology
from src.explainability import ExplanationReport, build_explanation_report
from src.knowledge_base import KnowledgeBase


@dataclass(frozen=True)
class SimulationScenario:
    scenario_id: str
    title: str
    application: str
    environment: str
    severity: str
    description: str
    error_rate: Optional[float]
    avg_latency_ms: Optional[float]
    affected_users: Optional[int]
    business_impact: Optional[float]
    expected_category: str
    timeline_events: List[str]


SCENARIOS: List[SimulationScenario] = [
    SimulationScenario(
        scenario_id="db_connection_exhaustion",
        title="Database Connection Pool Exhaustion (Simulated)",
        application="orders-db",
        environment="Production",
        severity="Critical",
        description=(
            "PostgreSQL connection pool exhausted during peak checkout resulting in "
            "too many connections errors and blocked order transactions."
        ),
        error_rate=24.5,
        avg_latency_ms=4800.0,
        affected_users=18500,
        business_impact=145000.0,
        expected_category="Database and Storage",
        timeline_events=[
            "T+0m: Deployment order-service v3.12 rolled out to 100% of pods",
            "T+4m: Active DB connections rose from 35 to 100/100 (PgBouncer queued)",
            "T+6m: Checkout error rate jumped to 24.5%, p95 latency reached 4.8s",
            "T+8m: ExecutionOps ingested alert & opened triage workflow",
        ],
    ),
    SimulationScenario(
        scenario_id="api_latency_spike",
        title="API Gateway Tail Latency Spike (Simulated)",
        application="api-gateway",
        environment="Production",
        severity="High",
        description=(
            "Database seems fine and CPU is normal, but the API gateway is slow "
            "and requests time out with p95 latency above 5 seconds."
        ),
        error_rate=6.2,
        avg_latency_ms=5200.0,
        affected_users=12000,
        business_impact=58000.0,
        expected_category="Performance and Latency",
        timeline_events=[
            "T+0m: TLS cipher reconfiguration pushed to ingress proxies",
            "T+2m: Edge p95 latency jumped from 190ms to 5200ms",
            "T+3m: Database health and worker CPU stayed within normal bounds",
            "T+5m: Alert correlated across gateway and checkout clients",
        ],
    ),
    SimulationScenario(
        scenario_id="memory_pressure",
        title="Worker Pod Memory Leak & OOMKill (Simulated)",
        application="notification-worker",
        environment="Production",
        severity="High",
        description=(
            "Kubernetes pods are experiencing memory pressure and OOM kills with "
            "steady heap growth after batch template rendering."
        ),
        error_rate=9.8,
        avg_latency_ms=1650.0,
        affected_users=4200,
        business_impact=19000.0,
        expected_category="Infrastructure and Capacity Constraints",
        timeline_events=[
            "T+0m: Resident memory crossed 75% container cgroup limit",
            "T+15m: Frequent full GC pauses raised processing latency to 1.65s",
            "T+22m: Three worker pods terminated with Exit Code 137 (OOMKilled)",
            "T+24m: Restart storm triggered ExecutionOps capacity alert",
        ],
    ),
    SimulationScenario(
        scenario_id="network_failure",
        title="VPC DNS Resolution & TLS Timeout (Simulated)",
        application="api-gateway",
        environment="Production",
        severity="Critical",
        description=(
            "DNS resolution failed for internal service hostnames across the VPC "
            "causing packet loss and widespread connection timeouts."
        ),
        error_rate=31.0,
        avg_latency_ms=6400.0,
        affected_users=34000,
        business_impact=210000.0,
        expected_category="Network and Connectivity",
        timeline_events=[
            "T+0m: Security group egress update deployed to production VPC",
            "T+1m: CoreDNS lookup failures climbed to 31%",
            "T+2m: Upstream callers reported ECONNRESET and host unreachable",
            "T+3m: High-blast-radius alert routed to Approver queue",
        ],
    ),
    SimulationScenario(
        scenario_id="service_unavailability",
        title="Third-Party Payment Gateway Outage (Simulated)",
        application="payments-service",
        environment="Production",
        severity="Critical",
        description=(
            "Login works fine and our servers are healthy, but the external payment "
            "gateway API returns HTTP 502 errors blocking card checkouts."
        ),
        error_rate=42.0,
        avg_latency_ms=3900.0,
        affected_users=21000,
        business_impact=320000.0,
        expected_category="External Dependency and Integrations",
        timeline_events=[
            "T+0m: External payment acquirer started returning HTTP 502",
            "T+1m: Circuit breaker transitioned to OPEN state",
            "T+2m: Internal auth/login unaffected; card payments queued",
            "T+4m: Escalated with vendor status verification checklist",
        ],
    ),
    SimulationScenario(
        scenario_id="deployment_regression",
        title="Bad Release HTTP 500 Regression (Simulated)",
        application="checkout-api",
        environment="Production",
        severity="High",
        description=(
            "Checkout API is throwing HTTP 500 internal server error exceptions "
            "immediately after deploying build v4.8.1 with missing config field."
        ),
        error_rate=19.4,
        avg_latency_ms=920.0,
        affected_users=9500,
        business_impact=88000.0,
        expected_category="Application Failure and Exceptions",
        timeline_events=[
            "T+0m: Release v4.8.1 promoted to production",
            "T+1m: Unhandled KeyError exceptions triggered HTTP 500 spike (19.4%)",
            "T+3m: Canary rollback recommendation queued for Approver review",
            "T+4m: Rollback simulation ready without touching live infra",
        ],
    ),
]

SCENARIO_MAP: Dict[str, SimulationScenario] = {s.scenario_id: s for s in SCENARIOS}


def list_scenarios() -> List[SimulationScenario]:
    return list(SCENARIOS)


def replay_scenario(scenario_id: str) -> dict:
    """Execute full simulated triage pipeline for a scenario without persisting unless requested."""
    if scenario_id not in SCENARIO_MAP:
        raise KeyError(f"Unknown scenario '{scenario_id}'. Available: {sorted(SCENARIO_MAP)}")
    sc = SCENARIO_MAP[scenario_id]
    explanation: ExplanationReport = build_explanation_report(
        description=sc.description,
        title=sc.title,
        severity=sc.severity,
        error_rate=sc.error_rate,
        avg_latency_ms=sc.avg_latency_ms,
        affected_users=sc.affected_users,
        business_impact=sc.business_impact,
    )
    kb_hits = KnowledgeBase().search(sc.description, top_k=2)
    blast = ServiceTopology().analyze_blast_radius(sc.application, severity=sc.severity)
    return {
        "scenario": sc,
        "explanation": explanation,
        "kb_recommendations": kb_hits,
        "blast_radius": blast,
        "simulation_notice": "Synthetic replay — no live infrastructure or real customer data touched.",
    }
