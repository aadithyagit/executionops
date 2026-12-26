"""
api.py — FastAPI REST service layer for ExecutionOps.

Exposes the incident intelligence engine, RBAC authentication, explainability,
knowledge base search, incident correlation, dependency blast radius, simulator,
idempotent webhook/telemetry ingestion, HITL remediation workflow, analytics,
and evaluation benchmarks.

Run: uvicorn src.api:app --host 0.0.0.0 --port 8000 --reload
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src import __version__
from src.analytics import compute_operational_analytics
from src.auth import (
    AuthenticatedUser,
    authenticate_user,
    create_access_token,
    ensure_users_table,
    list_demo_users,
    verify_access_token,
)
from src.config import load_settings
from src.correlation import correlate_incidents
from src.database import (
    DEFAULT_DB_PATH,
    get_all_approvals,
    get_all_audit_events,
    get_all_incidents,
    get_incident_by_id,
    get_recommendations_for_incident,
    initialize_database,
    insert_audit_event,
    insert_incident,
    insert_recommendation,
    is_sample_data_loaded,
    mark_sample_data_loaded,
    search_incidents,
)
from src.dependencies import ServiceTopology
from src.explainability import build_explanation_report
from src.ingestion import (
    derive_alerts_from_telemetry,
    ingest_webhook_alert,
    parse_otel_metrics_json,
    parse_prometheus_text,
)
from src.knowledge_base import KnowledgeBase
from src.logging_config import configure_structured_logging
from src.migrations import get_applied_migrations, run_migrations
from src.models import AuditEvent, Incident
from src.recommendations import generate_recommendations
from src.remediation_workflow import (
    decide_recommendation,
    get_executions_for_incident,
    simulate_remediation_action,
    verify_remediation,
)
from src.risk_scoring import calculate_risk_score
from src.root_cause import analyze_root_cause
from src.sample_data import load_sample_data
from src.simulator import list_scenarios, replay_scenario

logger = logging.getLogger("executionops.api")
EVAL_RESULTS_PATH = Path(__file__).resolve().parent.parent / "data" / "eval_results.json"


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class AnalyzeRequest(BaseModel):
    title: str = Field("", max_length=200)
    description: str = Field(..., min_length=1, max_length=4000)
    severity: str = Field("Medium", pattern="^(Critical|High|Medium|Low)$")
    error_rate: Optional[float] = Field(None, ge=0.0, le=100.0)
    avg_latency_ms: Optional[float] = Field(None, ge=0.0)
    affected_users: Optional[int] = Field(None, ge=0)
    business_impact: Optional[float] = Field(None, ge=0.0)


class CreateIncidentRequest(AnalyzeRequest):
    application: str = Field("api-gateway", min_length=1, max_length=128)
    environment: str = Field("Production", pattern="^(Production|Staging|Development)$")


class ApprovalDecisionRequest(BaseModel):
    rec_id: str
    decision: str = Field(..., pattern="^(Approved|Rejected|Changes Requested)$")
    comments: str = Field("", max_length=1000)


class SimulateRemediationRequest(BaseModel):
    rec_id: str
    action_label: str = Field(..., min_length=2, max_length=256)


class VerifyRemediationRequest(BaseModel):
    execution_id: str
    passed: bool
    notes: str = Field("", max_length=1000)


class WebhookAlertRequest(BaseModel):
    source: str = Field("generic", max_length=64)
    idempotency_key: Optional[str] = Field(None, max_length=128)
    payload: Dict[str, Any]


class TelemetryIngestRequest(BaseModel):
    format: str = Field("prometheus", pattern="^(prometheus|otel)$")
    prometheus_text: Optional[str] = None
    otel_payload: Optional[Dict[str, Any]] = None
    create_incidents: bool = False


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app(db_path: Optional[Path] = None) -> FastAPI:
    settings = load_settings()
    active_db = db_path or settings.sqlite_path
    active_db_url = f"sqlite:///{active_db.as_posix()}" if db_path is not None else settings.database_url
    configure_structured_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        initialize_database(active_db)
        ensure_users_table(active_db)
        try:
            run_migrations(database_url=active_db_url)
        except Exception as exc:  # pragma: no cover - defensive startup log
            logger.warning("SQLAlchemy migration note: %s", exc)
        if settings.demo_mode and not is_sample_data_loaded(active_db):
            load_sample_data(active_db)
            mark_sample_data_loaded(active_db)
        yield

    application = FastAPI(
        title="ExecutionOps API",
        description=(
            "AI-assisted incident intelligence platform API with deterministic NLU, "
            "explainable risk scoring, RBAC, runbook retrieval, correlation, and "
            "human-in-the-loop simulated remediation."
        ),
        version=__version__,
        lifespan=lifespan,
    )
    application.state.db_path = active_db

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8501", "http://127.0.0.1:8501", "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:10]}"
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        response.headers["X-Request-ID"] = req_id
        logger.info(
            "HTTP request completed",
            extra={
                "request_id": req_id,
                "path": request.url.path,
                "status_code": response.status_code,
                "latency_ms": elapsed_ms,
            },
        )
        return response

    @application.exception_handler(HTTPException)
    async def http_error_handler(_request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.status_code, "message": exc.detail}},
        )

    # --- Dependencies ---

    def get_db_path() -> Path:
        return application.state.db_path

    def get_current_user(authorization: Optional[str] = Header(None)) -> AuthenticatedUser:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or invalid Bearer token. Obtain one via POST /auth/login.",
            )
        token = authorization.split(" ", 1)[1].strip()
        user = verify_access_token(token)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token is invalid or expired.",
            )
        return user

    def require_permission(permission: str):
        def _checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
            if not user.has_permission(permission):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Role '{user.role}' lacks required permission '{permission}'.",
                )
            return user
        return _checker

    # --- Health & Auth ---

    @application.get("/health")
    def health():
        return {
            "status": "healthy",
            "service": "ExecutionOps",
            "version": __version__,
            "demo_mode": settings.demo_mode,
        }

    @application.get("/ready")
    def ready(db: Path = Depends(get_db_path)):
        try:
            _ = get_all_incidents(db)
            migrations = get_applied_migrations(database_url=active_db_url)
            return {
                "status": "ready",
                "database": "connected",
                "dialect": "postgresql" if settings.is_postgres else "sqlite",
                "migrations_applied": [m["version"] for m in migrations],
            }
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}")

    @application.get("/auth/demo-roles")
    def demo_roles():
        return {
            "demo_mode": settings.demo_mode,
            "roles": list_demo_users() if settings.demo_mode else [],
            "note": "Demo accounts are for local evaluation only; rotate/disable in production.",
        }

    @application.post("/auth/login")
    def login(body: LoginRequest, db: Path = Depends(get_db_path)):
        user = authenticate_user(body.username, body.password, db_path=db)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        token = create_access_token(user.username, user.role, user.display_name)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "username": user.username,
                "display_name": user.display_name,
                "role": user.role,
                "permissions": sorted(user.permissions),
            },
        }

    @application.get("/auth/me")
    def me(user: AuthenticatedUser = Depends(get_current_user)):
        return {
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "permissions": sorted(user.permissions),
        }

    # --- Analysis & Explainability ---

    @application.post("/api/v1/analyze")
    def analyze(body: AnalyzeRequest, _user: AuthenticatedUser = Depends(require_permission("analyze:run"))):
        report = build_explanation_report(
            description=body.description,
            title=body.title,
            severity=body.severity,
            error_rate=body.error_rate,
            avg_latency_ms=body.avg_latency_ms,
            affected_users=body.affected_users,
            business_impact=body.business_impact,
        )
        kb_matches = [
            {
                "doc_id": r.doc_id,
                "title": r.title,
                "score": r.score,
                "mode": r.retrieval_mode,
                "attribution": r.attribution,
            }
            for r in KnowledgeBase().search(body.description, top_k=3)
        ]
        return {"explanation": report.__dict__, "kb_recommendations": kb_matches}

    # --- Incidents CRUD ---

    @application.get("/api/v1/incidents")
    def list_incidents(
        severity: Optional[str] = Query(None),
        status_filter: Optional[str] = Query(None, alias="status"),
        environment: Optional[str] = Query(None),
        keyword: Optional[str] = Query(None),
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("incidents:read")),
    ):
        items = search_incidents(
            severity=severity, status=status_filter, environment=environment, keyword=keyword, db_path=db
        )
        return {"count": len(items), "incidents": items}

    @application.get("/api/v1/incidents/{incident_id}")
    def get_incident(
        incident_id: str,
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("incidents:read")),
    ):
        inc = get_incident_by_id(incident_id, db_path=db)
        if not inc:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
        recs = get_recommendations_for_incident(incident_id, db_path=db)
        execs = get_executions_for_incident(incident_id, db_path=db)
        return {"incident": inc, "recommendations": recs, "executions": execs}

    @application.get("/api/v1/incidents/{incident_id}/explain")
    def explain_incident(
        incident_id: str,
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("incidents:read")),
    ):
        inc = get_incident_by_id(incident_id, db_path=db)
        if not inc:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
        report = build_explanation_report(
            description=inc["description"],
            title=inc["title"],
            severity=inc["severity"],
            error_rate=inc.get("error_rate"),
            avg_latency_ms=inc.get("avg_latency_ms"),
            affected_users=inc.get("affected_users"),
            business_impact=inc.get("business_impact"),
        )
        return {"incident_id": incident_id, "explanation": report.__dict__}

    @application.post("/api/v1/incidents", status_code=201)
    def create_incident(
        body: CreateIncidentRequest,
        db: Path = Depends(get_db_path),
        user: AuthenticatedUser = Depends(require_permission("incidents:write")),
    ):
        risk = calculate_risk_score(
            severity=body.severity,
            error_rate=body.error_rate,
            avg_latency_ms=body.avg_latency_ms,
            affected_users=body.affected_users,
            business_impact=body.business_impact,
        )
        rca = analyze_root_cause(
            {
                "title": body.title or body.description[:80],
                "description": body.description,
                "severity": body.severity,
                "error_rate": body.error_rate or 0.0,
                "avg_latency_ms": body.avg_latency_ms or 0.0,
                "affected_users": body.affected_users or 0,
                "business_impact": body.business_impact or 0.0,
                "root_cause": "",
            }
        )
        inc = Incident(
            title=body.title or body.description[:80],
            description=body.description,
            application=body.application,
            environment=body.environment,
            severity=body.severity,
            status="Open",
            error_rate=float(body.error_rate or 0.0),
            avg_latency_ms=float(body.avg_latency_ms or 0.0),
            affected_users=int(body.affected_users or 0),
            business_impact=float(body.business_impact or 0.0),
            root_cause=rca.suspected_cause,
            recommended_remediation="Review generated recommendations and obtain Approver sign-off.",
            assigned_owner=user.username,
            risk_score=risk.total_score,
            risk_level=risk.risk_level,
            is_demo=0,
        )
        insert_incident(inc.to_dict(), db)
        recs = generate_recommendations(inc.to_dict(), rca.suspected_cause)
        for rec in recs:
            insert_recommendation(rec.to_dict(), db)
        insert_audit_event(
            AuditEvent(
                incident_id=inc.incident_id,
                event_type="creation",
                actor=f"{user.username} ({user.role})",
                description=f"Incident created via API with risk score {risk.total_score:.1f} ({risk.risk_level}).",
            ).to_dict(),
            db,
        )
        return {"incident": inc.to_dict(), "recommendations": [r.to_dict() for r in recs]}

    # --- HITL Remediation & Approvals ---

    @application.post("/api/v1/incidents/{incident_id}/approve")
    def approve_recommendation(
        incident_id: str,
        body: ApprovalDecisionRequest,
        db: Path = Depends(get_db_path),
        user: AuthenticatedUser = Depends(require_permission("recommendations:approve")),
    ):
        inc = get_incident_by_id(incident_id, db_path=db)
        if not inc:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
        try:
            record = decide_recommendation(
                rec_id=body.rec_id,
                incident_id=incident_id,
                decision=body.decision,
                actor=user.username,
                role=user.role,
                comments=body.comments,
                db_path=db,
            )
            return {"approval": record.to_dict()}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @application.post("/api/v1/incidents/{incident_id}/remediate/simulate")
    def simulate_action(
        incident_id: str,
        body: SimulateRemediationRequest,
        db: Path = Depends(get_db_path),
        user: AuthenticatedUser = Depends(require_permission("remediation:simulate")),
    ):
        try:
            return simulate_remediation_action(
                rec_id=body.rec_id,
                incident_id=incident_id,
                actor=user.username,
                role=user.role,
                action_label=body.action_label,
                db_path=db,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @application.post("/api/v1/incidents/{incident_id}/remediate/verify")
    def verify_action(
        incident_id: str,
        body: VerifyRemediationRequest,
        db: Path = Depends(get_db_path),
        user: AuthenticatedUser = Depends(require_permission("remediation:simulate")),
    ):
        try:
            return verify_remediation(
                execution_id=body.execution_id,
                incident_id=incident_id,
                actor=user.username,
                role=user.role,
                passed=body.passed,
                notes=body.notes,
                db_path=db,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @application.get("/api/v1/approvals")
    def list_approvals(
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("audit:read")),
    ):
        return {"approvals": get_all_approvals(db)}

    @application.get("/api/v1/audit")
    def list_audit(
        limit: int = Query(100, ge=1, le=1000),
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("audit:read")),
    ):
        return {"events": get_all_audit_events(limit=limit, db_path=db)}

    # --- Ingestion & Telemetry ---

    @application.post("/api/v1/webhooks/alert")
    def webhook_alert(
        body: WebhookAlertRequest,
        x_idempotency_key: Optional[str] = Header(None),
        db: Path = Depends(get_db_path),
        user: AuthenticatedUser = Depends(require_permission("telemetry:ingest")),
    ):
        key = body.idempotency_key or x_idempotency_key
        res = ingest_webhook_alert(
            payload=body.payload,
            source=body.source,
            idempotency_key=key,
            actor=f"{user.username} ({user.role})",
            db_path=db,
        )
        return res

    @application.post("/api/v1/telemetry/ingest")
    def ingest_telemetry(
        body: TelemetryIngestRequest,
        db: Path = Depends(get_db_path),
        user: AuthenticatedUser = Depends(require_permission("telemetry:ingest")),
    ):
        if body.format == "prometheus":
            if not body.prometheus_text:
                raise HTTPException(status_code=400, detail="prometheus_text is required for format=prometheus.")
            samples = parse_prometheus_text(body.prometheus_text)
        else:
            if not body.otel_payload:
                raise HTTPException(status_code=400, detail="otel_payload is required for format=otel.")
            samples = parse_otel_metrics_json(body.otel_payload)

        alerts = derive_alerts_from_telemetry(samples)
        created: List[dict] = []
        if body.create_incidents:
            for alert in alerts:
                created.append(
                    ingest_webhook_alert(
                        payload=alert,
                        source=f"telemetry:{body.format}",
                        actor=f"{user.username} ({user.role})",
                        db_path=db,
                    )
                )
        return {
            "samples_parsed": len(samples),
            "alerts_detected": len(alerts),
            "alerts": alerts,
            "ingested": created,
        }

    # --- KB, Correlation, Dependencies, Simulator, Analytics, Eval ---

    @application.get("/api/v1/kb/search")
    def kb_search(
        q: str = Query(..., min_length=2),
        top_k: int = Query(3, ge=1, le=10),
        force_keyword: bool = Query(False),
        _user: AuthenticatedUser = Depends(require_permission("kb:read")),
    ):
        hits = KnowledgeBase().search(q, top_k=top_k, force_keyword=force_keyword)
        return {"query": q, "results": [h.__dict__ for h in hits]}

    @application.get("/api/v1/correlate")
    def correlate(
        threshold: float = Query(0.45, ge=0.1, le=1.0),
        window_minutes: int = Query(180, ge=10, le=10080),
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("incidents:read")),
    ):
        incidents = get_all_incidents(db)
        links, clusters = correlate_incidents(incidents, threshold=threshold, window_minutes=window_minutes)
        return {
            "links": [lk.__dict__ for lk in links[:30]],
            "clusters": [c.__dict__ for c in clusters],
        }

    @application.get("/api/v1/dependencies/{service}")
    def dependency_blast_radius(
        service: str,
        severity: str = Query("High", pattern="^(Critical|High|Medium|Low)$"),
        _user: AuthenticatedUser = Depends(require_permission("dependencies:read")),
    ):
        topo = ServiceTopology()
        report = topo.analyze_blast_radius(service, severity=severity)
        return {"services": topo.list_services(), "blast_radius": report.__dict__}

    @application.get("/api/v1/simulator/scenarios")
    def simulator_list(_user: AuthenticatedUser = Depends(require_permission("simulator:run"))):
        return {
            "scenarios": [
                {
                    "scenario_id": s.scenario_id,
                    "title": s.title,
                    "application": s.application,
                    "severity": s.severity,
                    "expected_category": s.expected_category,
                }
                for s in list_scenarios()
            ]
        }

    @application.post("/api/v1/simulator/replay/{scenario_id}")
    def simulator_replay(
        scenario_id: str,
        _user: AuthenticatedUser = Depends(require_permission("simulator:run")),
    ):
        try:
            out = replay_scenario(scenario_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {
            "scenario": out["scenario"].__dict__,
            "explanation": out["explanation"].__dict__,
            "kb_recommendations": [r.__dict__ for r in out["kb_recommendations"]],
            "blast_radius": out["blast_radius"].__dict__,
            "simulation_notice": out["simulation_notice"],
        }

    @application.get("/api/v1/analytics")
    def analytics(
        db: Path = Depends(get_db_path),
        _user: AuthenticatedUser = Depends(require_permission("analytics:read")),
    ):
        return compute_operational_analytics(db)

    @application.get("/api/v1/eval")
    def eval_results(_user: AuthenticatedUser = Depends(require_permission("eval:read"))):
        if not EVAL_RESULTS_PATH.exists():
            raise HTTPException(status_code=404, detail="Evaluation report not yet generated.")
        return json.loads(EVAL_RESULTS_PATH.read_text(encoding="utf-8"))

    return application


app = create_app()
