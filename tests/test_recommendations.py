"""
test_recommendations.py — Unit tests for the recommendation engine.
"""
import pytest
from src.recommendations import generate_recommendations
from src.models import Recommendation


def _make_incident(incident_id="INC-TEST01", **kwargs):
    defaults = {
        "incident_id": incident_id,
        "title": "Test incident",
        "description": "Test description",
        "severity": "Medium",
        "error_rate": 5.0,
        "avg_latency_ms": 300.0,
        "affected_users": 500,
        "business_impact": 5000.0,
    }
    defaults.update(kwargs)
    return defaults


class TestGenerateRecommendations:
    def test_returns_list(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Generic cause")
        assert isinstance(recs, list)

    def test_recommendation_has_required_fields(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Database bottleneck connection pool")
        assert len(recs) > 0
        rec = recs[0]
        assert hasattr(rec, "action")
        assert hasattr(rec, "reason")
        assert hasattr(rec, "expected_benefit")
        assert hasattr(rec, "risk_level")
        assert hasattr(rec, "requires_approval")
        assert hasattr(rec, "verification_steps")

    def test_rec_id_generated(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Database bottleneck")
        assert len(recs) > 0
        assert recs[0].rec_id.startswith("REC-")

    def test_incident_id_matches(self):
        inc = _make_incident(incident_id="INC-ABC123")
        recs = generate_recommendations(inc, "Memory leak OOM")
        assert len(recs) > 0
        assert recs[0].incident_id == "INC-ABC123"

    def test_verification_steps_is_list(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "HTTP 500 application exception")
        assert len(recs) > 0
        assert isinstance(recs[0].verification_steps, list)

    def test_max_three_recommendations(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "database bottleneck http 500 spike memory leak capacity")
        assert len(recs) <= 3

    def test_fallback_for_unknown_cause(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "completely unknown unmatched cause xyz")
        assert len(recs) > 0

    def test_database_cause_matches(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Database bottleneck — possible slow queries")
        actions = [r.action.lower() for r in recs]
        assert any("database" in a or "performance" in a for a in actions)

    def test_memory_cause_matches(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Memory pressure or memory leak")
        actions = [r.action.lower() for r in recs]
        assert any("memory" in a for a in actions)

    def test_auth_cause_matches(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Authentication / identity provider failure")
        actions = [r.action.lower() for r in recs]
        assert any("identity" in a or "credential" in a or "auth" in a for a in actions)

    def test_pipeline_cause_no_approval_required(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Scheduled job / pipeline failure")
        pipeline_recs = [r for r in recs if "pipeline" in r.action.lower() or "job" in r.action.lower()]
        if pipeline_recs:
            assert pipeline_recs[0].requires_approval is False

    def test_risk_level_valid(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "HTTP 500 spike server error")
        for rec in recs:
            assert rec.risk_level in ("High", "Medium", "Low")

    def test_status_defaults_to_pending(self):
        inc = _make_incident()
        recs = generate_recommendations(inc, "Database bottleneck")
        for rec in recs:
            assert rec.status == "Pending"
