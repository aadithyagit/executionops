# ExecutionOps Architecture

## System Architecture

```mermaid
flowchart TB
    subgraph Clients["Clients & Entrypoints"]
        UI["Streamlit Dashboard (app.py + ui/*)"]
        CLI["CLI Analyzer (cli.py)"]
        EXT["Alert Webhooks / Prometheus / OTel"]
    end

    subgraph Service["FastAPI Service Layer (src/api.py)"]
        MW["Request ID + Structured JSON Logs"]
        AUTH["Auth & RBAC (src/auth.py: viewer / operator / approver)"]
        ING["Ingestion & Idempotency (src/ingestion.py)"]
    end

    subgraph Core["Deterministic Intelligence Engine (src/)"]
        NLU["Layered NLU (src/nlu.py)"]
        RISK["Dynamic Risk Scoring (src/risk_scoring.py)"]
        RCA["Root-Cause Rules (src/root_cause.py)"]
        EXP["Explainability Builder (src/explainability.py)"]
        KB["Local TF-IDF KB & Runbooks (src/knowledge_base.py)"]
        CORR["Incident Correlation (src/correlation.py)"]
        DEP["Service Topology / Blast Radius (src/dependencies.py)"]
        SIM["Replay Simulator (src/simulator.py)"]
        HITL["HITL Remediation Lifecycle (src/remediation_workflow.py)"]
        LLM["Optional LLM Summarizer (deterministic fallback)"]
    end

    subgraph Storage["Persistence Layer"]
        DB["SQLite WAL (default) / PostgreSQL (DATABASE_URL)"]
        MIG["SQLAlchemy Models & Versioned Migrations"]
    end

    UI --> AUTH
    UI --> Core
    CLI --> Core
    EXT --> ING --> AUTH
    Service --> Core
    Core --> DB
    MIG --> DB
```

## Module Map
- **`app.py` + `ui/`**: Lean Streamlit shell (`~130` lines) dispatching to focused view modules (`styles.py`, `auth_panel.py`, `core_views.py`, `intelligence_views.py`, `remediation_view.py`, `analytics_eval_views.py`).
- **`src/api.py`**: FastAPI REST API with OpenAPI docs at `/docs`, `/health`, `/ready`, RBAC guards, and standardized error payloads.
- **`src/auth.py`**: Salted PBKDF2-HMAC-SHA256 hashing, HS256 JWT tokens, and Viewer/Operator/Approver permission matrix.
- **`src/nlu.py` / `src/risk_scoring.py` / `src/root_cause.py` / `src/explainability.py`**: Deterministic triage pipeline disclosing missing metrics, contradictory signals, rejected alternative rules, and uncertainty.
- **`src/knowledge_base.py`**: Local `scikit-learn` TF-IDF cosine retrieval with token-overlap keyword fallback and source attribution.
- **`src/correlation.py` / `src/dependencies.py`**: Heuristic alert grouping and NetworkX-based simulated service dependency blast radius.
- **`src/remediation_workflow.py`**: Controlled 7-stage lifecycle (`Detect → Analyse → Recommend → Approve → Simulate Action → Verify → Audit`) with dry-run execution and simulated rollback.
- **`src/db_models.py` / `src/migrations.py`**: SQLAlchemy 2.0 ORM supporting SQLite default and PostgreSQL via `DATABASE_URL` with an idempotent `schema_migrations` ledger.
- **`src/ingestion.py`**: Alertmanager/generic webhook normalizer with persistent SHA-256 idempotency deduplication, plus Prometheus exposition text and OTel JSON sample parsers.

## Scaling Bottlenecks & Production Evolution
At `10,000+` incidents/day, the local SQLite default hits single-writer contention and Streamlit lacks horizontal multi-user session scaling. Evolution path:
1. Switch `DATABASE_URL` to managed PostgreSQL (with PgBouncer connection pooling).
2. Place FastAPI behind an ASGI cluster + API gateway with Redis rate limiting and SSO/OIDC.
3. Move webhook ingestion and correlation onto an async queue worker pool (e.g., Celery/Redis or SQS).
4. Replace static topology JSON with live OpenTelemetry trace-derived service maps.
