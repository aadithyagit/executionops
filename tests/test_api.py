"""Integration tests for ExecutionOps FastAPI layer, RBAC, ingestion, and HITL workflow."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.api import create_app


def _get_token(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _build_client(tmp_path: Path):
    app = create_app(db_path=tmp_path / "api_test.db")
    return TestClient(app)


def test_health_and_ready(tmp_path: Path):
    with _build_client(tmp_path) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "healthy"
        assert "X-Request-ID" in h.headers

        r = client.get("/ready")
        assert r.status_code == 200
        assert r.json()["database"] == "connected"
        assert "001" in r.json()["migrations_applied"]


def test_auth_and_rbac_boundaries(tmp_path: Path):
    with _build_client(tmp_path) as client:
        assert client.get("/api/v1/incidents").status_code == 401

        viewer_tok = _get_token(client, "viewer", "viewer-demo-123")
        v_headers = {"Authorization": f"Bearer {viewer_tok}"}
        assert client.get("/api/v1/incidents", headers=v_headers).status_code == 200
        # Viewer cannot create incidents
        denied = client.post(
            "/api/v1/incidents",
            headers=v_headers,
            json={"title": "Test", "description": "API is slow", "severity": "High"},
        )
        assert denied.status_code == 403

        op_tok = _get_token(client, "operator", "operator-demo-123")
        op_headers = {"Authorization": f"Bearer {op_tok}"}
        created = client.post(
            "/api/v1/incidents",
            headers=op_headers,
            json={
                "title": "Checkout DB pool full",
                "description": "PostgreSQL connection pool exhausted during checkout",
                "application": "orders-db",
                "environment": "Production",
                "severity": "Critical",
                "error_rate": 22.0,
                "avg_latency_ms": 4200.0,
            },
        )
        assert created.status_code == 201
        inc_id = created.json()["incident"]["incident_id"]
        rec_id = created.json()["recommendations"][0]["rec_id"]

        # Operator cannot approve recommendations
        op_approve = client.post(
            f"/api/v1/incidents/{inc_id}/approve",
            headers=op_headers,
            json={"rec_id": rec_id, "decision": "Approved", "comments": "trying"},
        )
        assert op_approve.status_code == 403

        # Approver approves -> simulates -> verifies (rollback simulation)
        app_tok = _get_token(client, "approver", "approver-demo-123")
        a_headers = {"Authorization": f"Bearer {app_tok}"}
        assert client.post(
            f"/api/v1/incidents/{inc_id}/approve",
            headers=a_headers,
            json={"rec_id": rec_id, "decision": "Approved", "comments": "Approved for dry-run"},
        ).status_code == 200

        sim = client.post(
            f"/api/v1/incidents/{inc_id}/remediate/simulate",
            headers=a_headers,
            json={"rec_id": rec_id, "action_label": "Recycle idle connections (dry-run)"},
        )
        assert sim.status_code == 200
        assert sim.json()["simulation_mode"] is True
        exec_id = sim.json()["execution_id"]

        ver = client.post(
            f"/api/v1/incidents/{inc_id}/remediate/verify",
            headers=a_headers,
            json={"execution_id": exec_id, "passed": False, "notes": "Simulated latency persisted"},
        )
        assert ver.status_code == 200
        assert ver.json()["stage"] == "rolled_back"


def test_webhook_idempotency_and_telemetry_ingest(tmp_path: Path):
    with _build_client(tmp_path) as client:
        op_tok = _get_token(client, "operator", "operator-demo-123")
        headers = {"Authorization": f"Bearer {op_tok}"}

        payload = {
            "source": "alertmanager",
            "idempotency_key": "alert-key-001",
            "payload": {
                "alerts": [
                    {
                        "labels": {"alertname": "HighLatency", "service": "api-gateway", "severity": "critical"},
                        "annotations": {"summary": "API gateway p95 latency spike", "description": "Requests time out at 4s"},
                    }
                ]
            },
        }
        first = client.post("/api/v1/webhooks/alert", headers=headers, json=payload)
        assert first.status_code == 200 and first.json()["duplicate"] is False
        second = client.post("/api/v1/webhooks/alert", headers=headers, json=payload)
        assert second.status_code == 200 and second.json()["duplicate"] is True
        assert second.json()["incident_id"] == first.json()["incident_id"]

        prom = client.post(
            "/api/v1/telemetry/ingest",
            headers=headers,
            json={
                "format": "prometheus",
                "prometheus_text": 'http_error_rate_percent{service="checkout-api"} 18.0\nhttp_request_latency_p95_ms{service="auth-service"} 120.0\n',
                "create_incidents": True,
            },
        )
        assert prom.status_code == 200
        assert prom.json()["samples_parsed"] == 2
        assert prom.json()["alerts_detected"] == 1

        otel_sample = json.loads(
            (Path(__file__).resolve().parent.parent / "data" / "sample_telemetry" / "otel_sample.json").read_text(encoding="utf-8")
        )
        otel = client.post(
            "/api/v1/telemetry/ingest",
            headers=headers,
            json={"format": "otel", "otel_payload": otel_sample, "create_incidents": False},
        )
        assert otel.status_code == 200
        assert otel.json()["alerts_detected"] == 3


def test_intelligence_endpoints(tmp_path: Path):
    with _build_client(tmp_path) as client:
        op_tok = _get_token(client, "operator", "operator-demo-123")
        headers = {"Authorization": f"Bearer {op_tok}"}

        exp = client.post(
            "/api/v1/analyze",
            headers=headers,
            json={"description": "Database seems fine, API is slow", "severity": "High", "avg_latency_ms": 3000},
        )
        assert exp.status_code == 200
        assert exp.json()["explanation"]["is_provisional_risk"] is True
        assert exp.json()["explanation"]["contradictory_evidence"]

        assert client.get("/api/v1/kb/search?q=postgres+connection+pool", headers=headers).status_code == 200
        assert client.get("/api/v1/correlate", headers=headers).status_code == 200
        blast = client.get("/api/v1/dependencies/orders-db?severity=Critical", headers=headers)
        assert blast.status_code == 200
        assert "checkout-api" in blast.json()["blast_radius"]["upstream_impacted"]

        replay = client.post("/api/v1/simulator/replay/db_connection_exhaustion", headers=headers)
        assert replay.status_code == 200
        assert replay.json()["explanation"]["primary_category"] == "Database and Storage"

        analytics = client.get("/api/v1/analytics", headers=headers)
        assert analytics.status_code == 200
        assert "data_source_label" in analytics.json()
