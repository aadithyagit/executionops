"""Unit tests for explainability, correlation, dependency graph, simulator, analytics, and SQLAlchemy migrations."""

import pytest

from src.analytics import compute_operational_analytics
from src.correlation import correlate_incidents
from src.database import initialize_database, insert_incident
from src.dependencies import ServiceTopology
from src.explainability import build_explanation_report
from src.migrations import get_applied_migrations, run_migrations
from src.models import Incident
from src.simulator import list_scenarios, replay_scenario


def test_explainability_report_structure_and_provisional_disclosure():
    report = build_explanation_report(
        description="The database seems fine and CPU is normal, but the API is slow.",
        severity="High",
        avg_latency_ms=3200.0,
    )
    assert report.primary_category == "Performance and Latency"
    assert report.contradictory_evidence
    assert report.is_provisional_risk is True
    assert "Error Rate" in report.missing_information
    by_factor = {c["factor"]: c for c in report.risk_factor_contributions}
    assert by_factor["Error Rate"]["included"] is False
    assert by_factor["Average Latency"]["included"] is True
    assert by_factor["Severity"]["included"] is True
    assert report.rejected_alternatives
    assert "hypothesis" in report.hypothesis_disclaimer.lower()


def test_service_topology_blast_radius_and_figure():
    topo = ServiceTopology()
    blast = topo.analyze_blast_radius("orders-db", severity="Critical")
    assert "order-service" in blast.upstream_impacted
    assert "api-gateway" in blast.upstream_impacted
    assert blast.is_simulated_estimate is True
    assert 0.0 < blast.estimated_blast_radius_pct <= 100.0
    fig = topo.build_plotly_figure(focus_service="orders-db", severity="Critical")
    assert len(fig.data) == 2


def test_correlation_engine_groups_related_incidents():
    inc1 = {
        "incident_id": "INC-1",
        "title": "Orders DB connection pool exhausted",
        "description": "PostgreSQL connection pool exhausted during peak checkout",
        "application": "orders-db",
        "created_at": "2026-12-26T10:00:00",
    }
    inc2 = {
        "incident_id": "INC-2",
        "title": "Checkout DB connection timeout",
        "description": "Checkout unable to acquire PostgreSQL connection pool slot",
        "application": "checkout-api",
        "created_at": "2026-12-26T10:20:00",
    }
    inc3 = {
        "incident_id": "INC-3",
        "title": "Email template spacing bug",
        "description": "Weekly digest footer formatting off slightly",
        "application": "notification-worker",
        "created_at": "2026-12-20T01:00:00",
    }
    links, clusters = correlate_incidents([inc1, inc2, inc3], threshold=0.40)
    assert len(links) >= 1
    assert links[0].incident_a == "INC-1" and links[0].incident_b == "INC-2"
    assert len(clusters) == 1
    assert set(clusters[0].incident_ids) == {"INC-1", "INC-2"}


def test_simulator_all_scenarios_match_expected_categories():
    scenarios = list_scenarios()
    assert len(scenarios) == 6
    for sc in scenarios:
        out = replay_scenario(sc.scenario_id)
        assert out["explanation"].primary_category == sc.expected_category
    with pytest.raises(KeyError):
        replay_scenario("does_not_exist")


def test_sqlalchemy_migrations_idempotent(tmp_path):
    url = f"sqlite:///{(tmp_path / 'mig_test.db').as_posix()}"
    first = run_migrations(database_url=url)
    assert first == ["001", "002", "003"]
    second = run_migrations(database_url=url)
    assert second == []
    applied = get_applied_migrations(database_url=url)
    assert [m["version"] for m in applied] == ["001", "002", "003"]


def test_operational_analytics_labels_simulated_data(tmp_path):
    db = tmp_path / "analytics.db"
    initialize_database(db)
    empty = compute_operational_analytics(db)
    assert empty["total_incidents"] == 0

    inc = Incident(
        title="Sim DB outage",
        description="DB pool full",
        application="orders-db",
        environment="Production",
        severity="Critical",
        status="Resolved",
        error_rate=10.0,
        avg_latency_ms=2500.0,
        affected_users=500,
        business_impact=10000.0,
        root_cause="DB pool",
        recommended_remediation="Investigate",
        assigned_owner="ops",
        is_demo=1,
    )
    insert_incident(inc.to_dict(), db)
    res = compute_operational_analytics(db)
    assert "SIMULATED DEMO DATA" in res["data_source_label"]
    assert res["total_incidents"] == 1
    assert res["mttd_minutes"] is None  # Never fabricated without webhook timestamps
