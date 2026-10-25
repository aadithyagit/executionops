"""
test_models.py — Unit tests for domain models, enums, and transition rules.
"""
import pytest
from src.models import (
    Incident,
    Recommendation,
    ApprovalRecord,
    AuditEvent,
    StatusHistory,
    RootCauseResult,
    RiskScoreResult,
    IncidentStatus,
    Severity,
    RiskLevel,
    VALID_TRANSITIONS,
    is_valid_transition,
)


class TestEnums:
    def test_severity_values(self):
        assert Severity.CRITICAL.value == "Critical"
        assert Severity.HIGH.value == "High"
        assert Severity.MEDIUM.value == "Medium"
        assert Severity.LOW.value == "Low"

    def test_incident_status_values(self):
        assert IncidentStatus.OPEN.value == "Open"
        assert IncidentStatus.INVESTIGATING.value == "Investigating"
        assert IncidentStatus.AWAITING_APPROVAL.value == "Awaiting Approval"
        assert IncidentStatus.APPROVED.value == "Approved"
        assert IncidentStatus.RESOLVED.value == "Resolved"
        assert IncidentStatus.CLOSED.value == "Closed"


class TestStatusTransitions:
    def test_open_can_transition_to_investigating(self):
        assert is_valid_transition(IncidentStatus.OPEN, IncidentStatus.INVESTIGATING)

    def test_open_can_transition_to_closed(self):
        assert is_valid_transition(IncidentStatus.OPEN, IncidentStatus.CLOSED)

    def test_investigating_to_awaiting_approval(self):
        assert is_valid_transition(IncidentStatus.INVESTIGATING, IncidentStatus.AWAITING_APPROVAL)

    def test_awaiting_approval_to_approved(self):
        assert is_valid_transition(IncidentStatus.AWAITING_APPROVAL, IncidentStatus.APPROVED)

    def test_approved_to_resolved(self):
        assert is_valid_transition(IncidentStatus.APPROVED, IncidentStatus.RESOLVED)

    def test_resolved_to_closed(self):
        assert is_valid_transition(IncidentStatus.RESOLVED, IncidentStatus.CLOSED)

    def test_closed_has_no_transitions(self):
        assert VALID_TRANSITIONS[IncidentStatus.CLOSED] == []

    def test_invalid_transition_open_to_resolved(self):
        assert not is_valid_transition(IncidentStatus.OPEN, IncidentStatus.RESOLVED)

    def test_invalid_transition_closed_to_open(self):
        assert not is_valid_transition(IncidentStatus.CLOSED, IncidentStatus.OPEN)

    def test_invalid_transition_investigating_to_closed(self):
        assert not is_valid_transition(IncidentStatus.INVESTIGATING, IncidentStatus.CLOSED)


class TestIncident:
    def test_auto_generates_incident_id(self):
        inc = Incident(
            title="Test", description="Test", application="App",
            environment="Production", severity="High", status="Open",
            error_rate=5.0, avg_latency_ms=300.0, affected_users=100,
            business_impact=5000.0, root_cause="", recommended_remediation="",
            assigned_owner="team",
        )
        assert inc.incident_id.startswith("INC-")

    def test_auto_generates_timestamps(self):
        inc = Incident(
            title="Test", description="Test", application="App",
            environment="Production", severity="High", status="Open",
            error_rate=5.0, avg_latency_ms=300.0, affected_users=100,
            business_impact=5000.0, root_cause="", recommended_remediation="",
            assigned_owner="team",
        )
        assert inc.created_at is not None
        assert inc.updated_at is not None

    def test_to_dict_has_all_keys(self):
        inc = Incident(
            title="Test", description="Test", application="App",
            environment="Production", severity="High", status="Open",
            error_rate=5.0, avg_latency_ms=300.0, affected_users=100,
            business_impact=5000.0, root_cause="", recommended_remediation="",
            assigned_owner="team",
        )
        d = inc.to_dict()
        expected_keys = [
            "incident_id", "title", "description", "application", "environment",
            "severity", "status", "error_rate", "avg_latency_ms", "affected_users",
            "business_impact", "root_cause", "recommended_remediation",
            "assigned_owner", "resolution_notes", "created_at", "updated_at",
            "risk_score", "risk_level", "is_demo",
        ]
        for key in expected_keys:
            assert key in d, f"Missing key: {key}"

    def test_unique_ids_each_time(self):
        inc1 = Incident(
            title="Test", description="", application="", environment="Production",
            severity="Low", status="Open", error_rate=0.0, avg_latency_ms=0.0,
            affected_users=0, business_impact=0.0, root_cause="",
            recommended_remediation="", assigned_owner="",
        )
        inc2 = Incident(
            title="Test", description="", application="", environment="Production",
            severity="Low", status="Open", error_rate=0.0, avg_latency_ms=0.0,
            affected_users=0, business_impact=0.0, root_cause="",
            recommended_remediation="", assigned_owner="",
        )
        assert inc1.incident_id != inc2.incident_id


class TestRecommendationModel:
    def test_auto_generates_rec_id(self):
        rec = Recommendation(
            incident_id="INC-001", action="Test", reason="Test",
            expected_benefit="Test", risk_level="Medium",
            requires_approval=True, verification_steps=["Step 1"],
        )
        assert rec.rec_id.startswith("REC-")

    def test_to_dict_serializes_steps(self):
        rec = Recommendation(
            incident_id="INC-001", action="Test", reason="Test",
            expected_benefit="Test", risk_level="Medium",
            requires_approval=True, verification_steps=["Step 1", "Step 2"],
        )
        d = rec.to_dict()
        assert "Step 1|Step 2" == d["verification_steps"]


class TestAuditEventModel:
    def test_auto_generates_event_id(self):
        evt = AuditEvent(
            incident_id="INC-001", event_type="creation",
            actor="system", description="Test event",
        )
        assert evt.event_id.startswith("EVT-")

    def test_to_dict(self):
        evt = AuditEvent(
            incident_id="INC-001", event_type="creation",
            actor="system", description="Test event",
        )
        d = evt.to_dict()
        assert d["incident_id"] == "INC-001"
        assert d["event_type"] == "creation"


class TestRiskScoreResult:
    def test_fields(self):
        result = RiskScoreResult(
            total_score=72.5,
            risk_level="High",
            severity_score=75.0,
            error_rate_score=40.0,
            latency_score=50.0,
            affected_users_score=30.0,
            business_impact_score=25.0,
            explanation="Test explanation",
        )
        assert result.total_score == 72.5
        assert result.risk_level == "High"


class TestRootCauseResult:
    def test_disclaimer_is_set(self):
        result = RootCauseResult(
            suspected_cause="Test cause",
            signals=["Signal 1"],
            confidence=0.75,
            confidence_label="High",
        )
        assert len(result.disclaimer) > 0

    def test_signals_list(self):
        result = RootCauseResult(
            suspected_cause="Test",
            signals=["A", "B"],
            confidence=0.5,
            confidence_label="Medium",
        )
        assert result.signals == ["A", "B"]
