"""
test_database.py — Unit tests for the SQLite database layer.
Uses a temporary in-memory or temp-file database to avoid polluting production data.
"""

import pytest
import tempfile
from pathlib import Path
from datetime import datetime

from src.database import (
    initialize_database,
    insert_incident,
    get_incident_by_id,
    get_all_incidents,
    update_incident,
    search_incidents,
    insert_recommendation,
    get_recommendations_for_incident,
    get_pending_recommendations,
    update_recommendation_status,
    insert_approval,
    get_approvals_for_incident,
    get_all_approvals,
    insert_status_history,
    get_status_history,
    insert_audit_event,
    get_audit_events_for_incident,
    get_all_audit_events,
    get_incident_counts_by_status,
    get_incident_counts_by_severity,
    is_sample_data_loaded,
    mark_sample_data_loaded,
    reset_demo_data,
)


@pytest.fixture
def tmp_db(tmp_path):
    """Provide a temporary, isolated database for each test."""
    db_path = tmp_path / "test_executionops.db"
    initialize_database(db_path)
    return db_path


def _sample_incident(incident_id="INC-TEST001"):
    return {
        "incident_id": incident_id,
        "title": "Test Incident",
        "description": "This is a test incident description.",
        "application": "Test App",
        "environment": "Staging",
        "severity": "Medium",
        "status": "Open",
        "error_rate": 5.0,
        "avg_latency_ms": 300.0,
        "affected_users": 100,
        "business_impact": 5000.0,
        "root_cause": "Test root cause",
        "recommended_remediation": "Test remediation",
        "assigned_owner": "test-team",
        "resolution_notes": "",
        "risk_score": 45.0,
        "risk_level": "Medium",
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat(),
    }


def _sample_recommendation(rec_id="REC-TEST001", incident_id="INC-TEST001"):
    return {
        "rec_id": rec_id,
        "incident_id": incident_id,
        "action": "Inspect database performance",
        "reason": "Test reason",
        "expected_benefit": "Test benefit",
        "risk_level": "Medium",
        "requires_approval": 1,
        "verification_steps": "Step 1|Step 2|Step 3",
        "status": "Pending",
        "created_at": datetime.utcnow().isoformat(),
    }


def _sample_approval(approval_id="APR-TEST001", rec_id="REC-TEST001", incident_id="INC-TEST001"):
    return {
        "approval_id": approval_id,
        "rec_id": rec_id,
        "incident_id": incident_id,
        "decision": "Approved",
        "decision_maker": "senior-engineer",
        "comments": "Looks good.",
        "decided_at": datetime.utcnow().isoformat(),
    }


def _sample_history(history_id="HST-TEST001", incident_id="INC-TEST001"):
    return {
        "history_id": history_id,
        "incident_id": incident_id,
        "from_status": "Open",
        "to_status": "Investigating",
        "changed_by": "ops-engineer",
        "notes": "Starting investigation",
        "changed_at": datetime.utcnow().isoformat(),
    }


def _sample_audit(event_id="EVT-TEST001", incident_id="INC-TEST001"):
    return {
        "event_id": event_id,
        "incident_id": incident_id,
        "event_type": "status_change",
        "actor": "ops-engineer",
        "description": "Status changed from Open to Investigating",
        "occurred_at": datetime.utcnow().isoformat(),
    }


class TestDatabaseInitialization:
    def test_initialize_creates_file(self, tmp_db):
        assert tmp_db.exists()

    def test_reinitialize_is_idempotent(self, tmp_db):
        # Should not raise
        initialize_database(tmp_db)
        initialize_database(tmp_db)


class TestIncidentCRUD:
    def test_insert_and_retrieve(self, tmp_db):
        inc = _sample_incident()
        insert_incident(inc, db_path=tmp_db)
        retrieved = get_incident_by_id("INC-TEST001", db_path=tmp_db)
        assert retrieved is not None
        assert retrieved["title"] == "Test Incident"

    def test_get_all_incidents(self, tmp_db):
        insert_incident(_sample_incident("INC-A"), db_path=tmp_db)
        insert_incident(_sample_incident("INC-B"), db_path=tmp_db)
        all_inc = get_all_incidents(db_path=tmp_db)
        assert len(all_inc) == 2

    def test_update_incident(self, tmp_db):
        inc = _sample_incident()
        insert_incident(inc, db_path=tmp_db)
        update_incident("INC-TEST001", {"status": "Investigating"}, db_path=tmp_db)
        updated = get_incident_by_id("INC-TEST001", db_path=tmp_db)
        assert updated["status"] == "Investigating"

    def test_nonexistent_incident_returns_none(self, tmp_db):
        result = get_incident_by_id("INC-DOESNOTEXIST", db_path=tmp_db)
        assert result is None

    def test_empty_database_returns_empty_list(self, tmp_db):
        all_inc = get_all_incidents(db_path=tmp_db)
        assert all_inc == []


class TestIncidentSearch:
    def test_search_by_severity(self, tmp_db):
        inc1 = _sample_incident("INC-S1")
        inc1["severity"] = "Critical"
        inc2 = _sample_incident("INC-S2")
        inc2["severity"] = "Low"
        insert_incident(inc1, db_path=tmp_db)
        insert_incident(inc2, db_path=tmp_db)
        results = search_incidents(severity="Critical", db_path=tmp_db)
        assert len(results) == 1
        assert results[0]["incident_id"] == "INC-S1"

    def test_search_by_status(self, tmp_db):
        inc1 = _sample_incident("INC-ST1")
        inc1["status"] = "Investigating"
        insert_incident(inc1, db_path=tmp_db)
        insert_incident(_sample_incident("INC-ST2"), db_path=tmp_db)
        results = search_incidents(status="Investigating", db_path=tmp_db)
        assert len(results) == 1

    def test_search_by_keyword(self, tmp_db):
        inc = _sample_incident("INC-KW1")
        inc["title"] = "Payment API Timeout"
        insert_incident(inc, db_path=tmp_db)
        results = search_incidents(keyword="Payment", db_path=tmp_db)
        assert len(results) == 1

    def test_search_no_match_returns_empty(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        results = search_incidents(keyword="XYZNOTFOUND", db_path=tmp_db)
        assert results == []

    def test_search_all_returns_all(self, tmp_db):
        insert_incident(_sample_incident("INC-ALL1"), db_path=tmp_db)
        insert_incident(_sample_incident("INC-ALL2"), db_path=tmp_db)
        results = search_incidents(db_path=tmp_db)
        assert len(results) == 2

    def test_search_by_is_demo(self, tmp_db):
        inc_user = _sample_incident("INC-USER1")
        inc_user["is_demo"] = 0
        inc_demo = _sample_incident("INC-DEMO1")
        inc_demo["is_demo"] = 1
        insert_incident(inc_user, db_path=tmp_db)
        insert_incident(inc_demo, db_path=tmp_db)

        user_results = search_incidents(is_demo=0, db_path=tmp_db)
        demo_results = search_incidents(is_demo=1, db_path=tmp_db)

        assert len(user_results) == 1
        assert user_results[0]["incident_id"] == "INC-USER1"
        assert len(demo_results) == 1
        assert demo_results[0]["incident_id"] == "INC-DEMO1"


class TestRecommendations:
    def test_insert_and_retrieve(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_recommendation(_sample_recommendation(), db_path=tmp_db)
        recs = get_recommendations_for_incident("INC-TEST001", db_path=tmp_db)
        assert len(recs) == 1
        assert recs[0]["action"] == "Inspect database performance"

    def test_pending_recommendations(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_recommendation(_sample_recommendation(), db_path=tmp_db)
        pending = get_pending_recommendations(db_path=tmp_db)
        assert len(pending) == 1

    def test_update_recommendation_status(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_recommendation(_sample_recommendation(), db_path=tmp_db)
        update_recommendation_status("REC-TEST001", "Approved", db_path=tmp_db)
        pending = get_pending_recommendations(db_path=tmp_db)
        assert len(pending) == 0


class TestApprovals:
    def test_insert_and_retrieve(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_recommendation(_sample_recommendation(), db_path=tmp_db)
        insert_approval(_sample_approval(), db_path=tmp_db)
        approvals = get_approvals_for_incident("INC-TEST001", db_path=tmp_db)
        assert len(approvals) == 1
        assert approvals[0]["decision"] == "Approved"

    def test_get_all_approvals(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_recommendation(_sample_recommendation(), db_path=tmp_db)
        insert_approval(_sample_approval(), db_path=tmp_db)
        all_apr = get_all_approvals(db_path=tmp_db)
        assert len(all_apr) == 1


class TestStatusHistory:
    def test_insert_and_retrieve(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_status_history(_sample_history(), db_path=tmp_db)
        history = get_status_history("INC-TEST001", db_path=tmp_db)
        assert len(history) == 1
        assert history[0]["from_status"] == "Open"
        assert history[0]["to_status"] == "Investigating"


class TestAuditEvents:
    def test_insert_and_retrieve(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_audit_event(_sample_audit(), db_path=tmp_db)
        events = get_audit_events_for_incident("INC-TEST001", db_path=tmp_db)
        assert len(events) == 1
        assert events[0]["event_type"] == "status_change"

    def test_get_all_audit_events(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        insert_audit_event(_sample_audit(), db_path=tmp_db)
        all_events = get_all_audit_events(db_path=tmp_db)
        assert len(all_events) == 1


class TestAggregates:
    def test_incident_counts_by_status(self, tmp_db):
        insert_incident(_sample_incident("INC-AGG1"), db_path=tmp_db)
        inc2 = _sample_incident("INC-AGG2")
        inc2["status"] = "Investigating"
        insert_incident(inc2, db_path=tmp_db)
        counts = get_incident_counts_by_status(db_path=tmp_db)
        assert counts.get("Open", 0) >= 1
        assert counts.get("Investigating", 0) >= 1

    def test_incident_counts_by_severity(self, tmp_db):
        inc = _sample_incident("INC-SEV1")
        inc["severity"] = "Critical"
        insert_incident(inc, db_path=tmp_db)
        counts = get_incident_counts_by_severity(db_path=tmp_db)
        assert counts.get("Critical", 0) >= 1


class TestMetaAndReset:
    def test_sample_data_not_loaded_initially(self, tmp_db):
        assert is_sample_data_loaded(db_path=tmp_db) is False

    def test_mark_sample_data_loaded(self, tmp_db):
        mark_sample_data_loaded(db_path=tmp_db)
        assert is_sample_data_loaded(db_path=tmp_db) is True

    def test_reset_clears_all_data(self, tmp_db):
        insert_incident(_sample_incident(), db_path=tmp_db)
        mark_sample_data_loaded(db_path=tmp_db)
        reset_demo_data(db_path=tmp_db)
        assert get_all_incidents(db_path=tmp_db) == []
        assert is_sample_data_loaded(db_path=tmp_db) is False
