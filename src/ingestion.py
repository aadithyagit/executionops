"""
ingestion.py — Idempotent webhook alert ingestion & OpenTelemetry/Prometheus parsers.

Supports:
  - Alertmanager / PagerDuty / generic webhook JSON normalization
  - Persistent SHA-256 idempotency deduplication
  - Prometheus exposition format text parsing
  - OpenTelemetry JSON metrics sample parsing
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.database import (
    DEFAULT_DB_PATH,
    db_connection,
    insert_audit_event,
    insert_incident,
    insert_recommendation,
)
from src.models import AuditEvent, Incident
from src.nlu import analyze_natural_language
from src.recommendations import generate_recommendations
from src.risk_scoring import calculate_risk_score
from src.root_cause import analyze_root_cause


def ensure_webhooks_table(db_path: Path = DEFAULT_DB_PATH) -> None:
    with db_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ingested_webhooks (
                idempotency_key TEXT PRIMARY KEY,
                source          TEXT NOT NULL,
                incident_id     TEXT REFERENCES incidents(incident_id),
                payload_sha256  TEXT NOT NULL,
                status          TEXT NOT NULL DEFAULT 'processed',
                received_at     TEXT NOT NULL
            )
            """
        )


def _normalize_severity(raw: str) -> str:
    low = (raw or "medium").strip().lower()
    if low in {"critical", "p1", "sev1", "emergency", "page"}:
        return "Critical"
    if low in {"high", "p2", "sev2", "error", "warning"}:
        return "High"
    if low in {"low", "p4", "sev4", "info"}:
        return "Low"
    return "Medium"


def normalize_alert_payload(payload: dict, source: str = "generic") -> dict:
    """Normalize Alertmanager, PagerDuty, or generic alert JSON into a common schema."""
    src = source.strip().lower()
    if src == "alertmanager" and "alerts" in payload and payload["alerts"]:
        first = payload["alerts"][0]
        labels = first.get("labels", {})
        ann = first.get("annotations", {})
        return {
            "source": "alertmanager",
            "title": ann.get("summary") or labels.get("alertname", "Alertmanager Incident"),
            "description": ann.get("description") or ann.get("summary") or labels.get("alertname", ""),
            "application": labels.get("service") or labels.get("job") or "unknown-service",
            "environment": labels.get("env", "Production").title(),
            "severity": _normalize_severity(labels.get("severity", "warning")),
            "error_rate": None,
            "avg_latency_ms": None,
            "affected_users": None,
            "business_impact": None,
        }

    return {
        "source": src or "generic",
        "title": str(payload.get("title") or payload.get("summary") or "Webhook Alert"),
        "description": str(payload.get("description") or payload.get("message") or payload.get("title") or ""),
        "application": str(payload.get("service") or payload.get("application") or "unknown-service"),
        "environment": str(payload.get("environment") or "Production"),
        "severity": _normalize_severity(str(payload.get("severity") or "Medium")),
        "error_rate": payload.get("error_rate"),
        "avg_latency_ms": payload.get("avg_latency_ms"),
        "affected_users": payload.get("affected_users"),
        "business_impact": payload.get("business_impact"),
    }


def compute_idempotency_key(payload: dict, explicit_key: Optional[str] = None) -> Tuple[str, str]:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    key = explicit_key.strip() if explicit_key and explicit_key.strip() else f"sha256:{digest}"
    return key, digest


def ingest_webhook_alert(
    payload: dict,
    source: str = "generic",
    idempotency_key: Optional[str] = None,
    actor: str = "webhook-ingestor",
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """Ingest an alert webhook idempotently, creating an incident once per unique key."""
    ensure_webhooks_table(db_path)
    key, payload_sha = compute_idempotency_key(payload, idempotency_key)

    with db_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT incident_id, status, received_at FROM ingested_webhooks WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
        if existing:
            return {
                "duplicate": True,
                "idempotency_key": key,
                "incident_id": existing["incident_id"],
                "status": "deduplicated",
                "received_at": existing["received_at"],
            }

    norm = normalize_alert_payload(payload, source=source)
    nlu = analyze_natural_language(f"{norm['title']}. {norm['description']}")
    risk = calculate_risk_score(
        severity=norm["severity"],
        error_rate=norm["error_rate"],
        avg_latency_ms=norm["avg_latency_ms"],
        affected_users=norm["affected_users"],
        business_impact=norm["business_impact"],
    )
    rca = analyze_root_cause(
        {
            "title": norm["title"],
            "description": norm["description"],
            "severity": norm["severity"],
            "error_rate": norm["error_rate"] or 0.0,
            "avg_latency_ms": norm["avg_latency_ms"] or 0.0,
            "affected_users": norm["affected_users"] or 0,
            "business_impact": norm["business_impact"] or 0.0,
            "root_cause": "",
        }
    )

    inc = Incident(
        title=norm["title"][:200],
        description=norm["description"],
        application=norm["application"],
        environment=norm["environment"],
        severity=norm["severity"],
        status="Open",
        error_rate=float(norm["error_rate"] or 0.0),
        avg_latency_ms=float(norm["avg_latency_ms"] or 0.0),
        affected_users=int(norm["affected_users"] or 0),
        business_impact=float(norm["business_impact"] or 0.0),
        root_cause=rca.suspected_cause,
        recommended_remediation=f"Review category '{nlu.primary_category}' and follow approval workflow.",
        assigned_owner="on-call-triage",
        risk_score=risk.total_score,
        risk_level=risk.risk_level,
        is_demo=0,
    )
    insert_incident(inc.to_dict(), db_path)
    for rec in generate_recommendations(inc.to_dict(), rca.suspected_cause)[:2]:
        insert_recommendation(rec.to_dict(), db_path)
    insert_audit_event(
        AuditEvent(
            incident_id=inc.incident_id,
            event_type="webhook_ingested",
            actor=actor,
            description=f"Ingested alert from {norm['source']} (idempotency_key={key[:24]}...)",
        ).to_dict(),
        db_path,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    with db_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO ingested_webhooks (idempotency_key, source, incident_id, payload_sha256, status, received_at)
            VALUES (?, ?, ?, ?, 'processed', ?)
            """,
            (key, norm["source"], inc.incident_id, payload_sha, now_iso),
        )

    return {
        "duplicate": False,
        "idempotency_key": key,
        "incident_id": inc.incident_id,
        "category": nlu.primary_category,
        "risk_score": risk.total_score,
        "risk_level": risk.risk_level,
        "is_provisional_risk": risk.is_provisional,
        "status": "processed",
        "received_at": now_iso,
    }


PROM_LINE_RE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)$"
)


def parse_prometheus_text(text: str) -> List[dict]:
    """Parse Prometheus exposition text into structured metric dicts."""
    samples: List[dict] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m = PROM_LINE_RE.match(line)
        if not m:
            continue
        name, label_str, val_str = m.groups()
        labels: Dict[str, str] = {}
        if label_str:
            for pair in re.findall(r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"]*)"', label_str):
                labels[pair[0]] = pair[1]
        samples.append({"name": name, "labels": labels, "value": float(val_str)})
    return samples


def parse_otel_metrics_json(payload: dict) -> List[dict]:
    """Extract normalized metric datapoints from an OpenTelemetry OTLP/JSON export."""
    samples: List[dict] = []
    for rm in payload.get("resourceMetrics", []):
        res_attrs = {
            a.get("key"): a.get("value", {}).get("stringValue")
            for a in rm.get("resource", {}).get("attributes", [])
        }
        service = res_attrs.get("service.name", "unknown-service")
        for sm in rm.get("scopeMetrics", []):
            for metric in sm.get("metrics", []):
                m_name = metric.get("name", "unnamed")
                for kind in ("gauge", "sum"):
                    if kind in metric:
                        for dp in metric[kind].get("dataPoints", []):
                            val = dp.get("asDouble")
                            if val is None:
                                val = dp.get("asInt")
                            if val is not None:
                                samples.append(
                                    {
                                        "name": m_name,
                                        "service": service,
                                        "value": float(val),
                                        "unit": metric.get("unit", ""),
                                    }
                                )
    return samples


def derive_alerts_from_telemetry(samples: List[dict]) -> List[dict]:
    """Turn parsed Prometheus/OTel metrics into alert payloads when thresholds are exceeded."""
    alerts: List[dict] = []
    for s in samples:
        name = s["name"].lower()
        val = s["value"]
        svc = s.get("service") or s.get("labels", {}).get("service") or "unknown-service"
        if "error_rate" in name and val >= 5.0:
            alerts.append({
                "title": f"High HTTP error rate on {svc}",
                "description": f"Telemetry metric {s['name']} reported {val:.1f}% error rate (HTTP 500 spike).",
                "service": svc,
                "severity": "Critical" if val >= 15.0 else "High",
                "error_rate": val,
            })
        elif "latency" in name and val >= 1000.0:
            alerts.append({
                "title": f"Elevated API latency on {svc}",
                "description": f"Telemetry metric {s['name']} reached {val:.0f}ms (slow response / timeout risk).",
                "service": svc,
                "severity": "Critical" if val >= 3000.0 else "High",
                "avg_latency_ms": val,
            })
        elif "memory_usage" in name and val >= 85.0:
            alerts.append({
                "title": f"High memory pressure on {svc}",
                "description": f"Telemetry metric {s['name']} reached {val:.1f}% memory utilization (OOM risk).",
                "service": svc,
                "severity": "High",
            })
        elif "db_pool_utilization" in name and val >= 90.0:
            alerts.append({
                "title": f"Database connection pool saturation on {svc}",
                "description": f"Telemetry metric {s['name']} reached {val:.1f}% pool saturation.",
                "service": svc,
                "severity": "Critical",
            })
    return alerts
