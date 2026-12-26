# Changelog

## [2.0.0] — 2026-12-26
### Added
- FastAPI REST service layer (`src/api.py`) with `/health`, `/ready`, RBAC-protected routes, correlation IDs, and structured JSON logs (`src/logging_config.py`).
- PBKDF2-HMAC-SHA256 authentication, HS256 JWT tokens, and Viewer/Operator/Approver RBAC (`src/auth.py`).
- SQLAlchemy ORM schema supporting SQLite default and PostgreSQL via `DATABASE_URL` (`src/db_models.py`), plus idempotent versioned migrations (`src/migrations.py`).
- 168-item labelled synthetic SRE evaluation suite (`data/eval_incidents.json`), benchmark runner comparing keyword baseline vs deterministic NLU vs 5-fold CV TF-IDF+LogReg (`scripts/evaluate_nlu.py`), baseline vs post-fix delta tracking, and 14+ regression tests.
- Explainability panel (`src/explainability.py`), local TF-IDF runbook & historical incident KB with keyword fallback (`src/knowledge_base.py`), correlation engine (`src/correlation.py`), simulated NetworkX dependency graph & blast radius (`src/dependencies.py`), 6-scenario replay simulator (`src/simulator.py`), 7-stage HITL remediation workflow with simulated rollback (`src/remediation_workflow.py`), operational analytics (`src/analytics.py`), and idempotent webhook + Prometheus/OpenTelemetry parsers (`src/ingestion.py`).
- Modular Streamlit `ui/` architecture shrinking `app.py` from 1,430 lines (64 KB) to ~125 lines.
- Full documentation suite (`ARCHITECTURE.md`, `SECURITY.md`, `CONTRIBUTING.md`, `LICENSE`, `docs/EVALUATION.md`, `docs/DEPLOYMENT.md`, `docs/ADR/`).

### Fixed
- Missing `NETWORK_CONNECTIVITY` `KEYWORD_PAIRS` entry and SRE lexicon/vague-input/negation gaps in `src/nlu.py` surfaced by baseline evaluation.
- Removed local Windows paths (`file:///f:/...`, `F:\...`) and inconsistent test counts (127/138/144) across docs.
- Added missing `Dict` typing import in `src/models.py`.

## [1.0.0] — 2026-11-21
- Initial public release with Streamlit UI, CLI analyzer, deterministic NLU, dynamic risk scoring, SQLite WAL persistence, Docker, and GitHub Actions CI.
