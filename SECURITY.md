# Security Policy & Boundaries — ExecutionOps

## Reporting Security Issues
Do not open public issues with credentials, tokens, or vulnerability exploits. Contact the maintainer via email listed on the GitHub profile.

## Implemented Controls
- **Password Storage:** Salted `PBKDF2-HMAC-SHA256` (120,000 iterations) with constant-time verification (`hmac.compare_digest`).
- **Session Tokens:** HS256 signed JWT tokens with expiration (`EXECUTIONOPS_TOKEN_TTL_SECONDS`).
- **RBAC Enforcement:** Least-privilege roles (`viewer`, `operator`, `approver`) enforced on FastAPI endpoints and Streamlit HITL controls. Default guest UI session starts as read-only `viewer`.
- **SQL Injection Defense:** Parameterized SQL queries across `src/database.py` and SQLAlchemy ORM bindings in `src/db_models.py`.
- **Webhook Deduplication:** SHA-256 payload digest / explicit idempotency keys persisted in `ingested_webhooks`.
- **Non-Destructive Execution:** All remediation simulations and rollbacks operate purely in dry-run advisory mode; no shell, cloud, or database mutation commands are executed.
- **Zero-Secret Demo:** No real API keys or customer records are required or committed.

## Remaining Production Limitations
- Demo fallback signing secret and demo passwords exist when `EXECUTIONOPS_DEMO_MODE=true`; rotate via environment variables and disable demo mode outside local evaluation.
- Enterprise SSO (OIDC/SAML), MFA, centralized secret vaulting (e.g., AWS Secrets Manager), and rate limiting at an API gateway are not included in this student portfolio build.
- Webhook ingestion does not enforce HMAC signatures yet for external PagerDuty/Alertmanager callers — deploy behind a verified gateway before exposing publicly.
- Runbooks and incident telemetry are synthetic.
