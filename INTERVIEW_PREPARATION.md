# ExecutionOps — Interview Preparation Guide

> **Disclaimer:** Independently developed student portfolio project by **Aadithya Sreekaant P**. Not affiliated with Myridius or any employer. All incidents and telemetry are simulated.

## 1. 30-Second Pitch
> "ExecutionOps is an AI-assisted incident intelligence platform built with Python, FastAPI, modular Streamlit, SQLAlchemy, and SQLite/PostgreSQL. Instead of wrapping an LLM that might hallucinate causes, it uses a layered deterministic NLU engine with negation handling and vague-input refusal, dynamic 0–100 risk scoring that redistributes weights when metrics are missing, local TF-IDF runbook retrieval, incident correlation, simulated blast-radius visualization, idempotent webhook/Prometheus/OTel ingestion, and role-gated human-in-the-loop remediation. Verified results: 177/177 pytest tests passing at 87% coverage, and an 168-item synthetic SRE benchmark showing accuracy improving from 50.64% to 89.74% after fixing real baseline gaps."

## 2. Two-Minute Detailed Walkthrough
1. **Problem & Safety Principle:** Alert fatigue + missing telemetry + unreliable black-box AI guesses. ExecutionOps always separates *hypotheses* from *verified root causes* and refuses vague inputs instead of fabricating diagnoses.
2. **Layered Intelligence (`src/nlu.py`, `src/explainability.py`):** Text normalization → multiword phrases → keyword pairs → negation/contradiction penalties → dynamic risk scoring with provisional disclosures → rejected alternative hypotheses.
3. **Evaluation Rigor (`scripts/evaluate_nlu.py`):** Benchmarked against a naive keyword baseline (63.46%) and 5-fold CV TF-IDF+LogReg (73.72%). Caught a real bug where `NETWORK_CONNECTIVITY` lacked keyword pairs entirely and 9/12 vague inputs slipped through.
4. **Enterprise Platform Layer (`src/api.py`, `src/auth.py`, `src/db_models.py`):** FastAPI service with PBKDF2-HMAC-SHA256 auth, HS256 JWT tokens, Viewer/Operator/Approver RBAC, SQLAlchemy migrations portable from SQLite to PostgreSQL, structured JSON logging with `X-Request-ID`, and idempotent webhook ingestion.
5. **HITL Safety (`src/remediation_workflow.py`):** `Detect → Analyse → Recommend → Approve → Simulate Action → Verify → Audit`, with simulated rollback and zero destructive execution.

## 3. Core Source Modules
- `app.py` + `ui/*`: Lean Streamlit UI split into 7 focused modules (down from 1,430-line monolith).
- `src/nlu.py`, `src/risk_scoring.py`, `src/root_cause.py`, `src/explainability.py`: Triage & transparent explanation.
- `src/knowledge_base.py`: TF-IDF cosine retrieval + keyword fallback + source attribution.
- `src/correlation.py`, `src/dependencies.py`, `src/simulator.py`: Alert grouping, NetworkX blast radius, 6-scenario replay.
- `src/ingestion.py`: Webhook normalization, SHA-256 idempotency keys, Prometheus & OTel parsers.
- `src/auth.py`, `src/api.py`, `src/remediation_workflow.py`: Security, REST API, HITL lifecycle.
- `src/db_models.py`, `src/migrations.py`: SQLAlchemy SQLite/PostgreSQL portability.

## 4. 20+ Technical Interview Questions & Answers

1. **Is this real AI or just keyword matching?**  
   Layered deterministic NLU (phrase scoring, keyword-pair tuples, negation penalties, vague-input refusal, evidence synthesis) paired with optional LLM summarization and a local TF-IDF semantic retrieval + LogReg ML comparison baseline. Every claim is measured on 168 synthetic SRE incidents (`docs/EVALUATION.md`).
2. **Why not call an LLM for every incident?**  
   Cost, latency (`0.15 ms` local vs `~1–3s` API), hallucination on vague text, privacy, and deterministic auditability.
3. **Why did your baseline deterministic NLU score lower than naive keywords initially?**  
   Great catch from real eval: `NETWORK_CONNECTIVITY` literally had no `KEYWORD_PAIRS` entry (0.15 recall), and low-signal SRE terms missed lexicons. Fixing those gaps moved accuracy from 50.64% → 89.74% (macro-F1 0.6048 → 0.9172).
4. **Is 89.74% an unbiased production accuracy?**  
   No — I explicitly disclose that fixes were guided by baseline failure analysis on synthetic incidents. A blind holdout of real tickets would be required before quoting production accuracy.
5. **Show me a failure case the system still gets wrong.**  
   `EVAL-026` ("Storage volume IOPS throttling caused WAL flush stalls") misclassifies as Infrastructure instead of Database, and `EVAL-116` ("CRM webhook sync failing because SaaS vendor revoked token") classifies as Auth instead of External Dependency because cross-domain signals overlap.
6. **How do you handle missing metrics in risk scoring?**  
   Never impute zeros or invent numbers. Exclude missing factors, proportionally re-normalize active weights to sum to 1.0, and mark `is_provisional=True` with explicit factor disclosures.
7. **What happens if someone says "The database is fine, but the API is slow"?**  
   Negation regex flags database as healthy (`contradictory_evidence`), multiplies DB score by `0.15` minus `2.0`, so `Performance and Latency` wins transparently.
8. **How is vague input prevented from hallucinating causes?**  
   `is_vague_input` checks meaningful token count and generic complaint patterns, returning `is_insufficient_evidence=True` with 3 targeted follow-up questions.
9. **How does the FastAPI service authenticate users?**  
   PBKDF2-HMAC-SHA256 salted password hashes (120,000 iterations) verified via `hmac.compare_digest`, issuing HS256 JWT tokens with expiration.
10. **How is RBAC enforced?**  
    Permission matrix maps `viewer`, `operator`, and `approver` roles to granular capabilities (`incidents:read`, `incidents:write`, `recommendations:approve`, `remediation:simulate`). FastAPI dependencies return `401` unauthenticated and `403` unauthorized.
11. **Why SQLite default + SQLAlchemy PostgreSQL option?**  
    Recruiters can clone and run with zero external infrastructure while the ORM and `schema_migrations` ledger support PostgreSQL via `DATABASE_URL`.
12. **What breaks at 10,000 incidents/day?**  
    SQLite single-writer lock contention, Streamlit session state scaling, synchronous webhook processing, and in-process TF-IDF recomputation. Mitigate with PostgreSQL + PgBouncer, async queue workers (Redis/SQS), and cached search index.
13. **How do you prevent duplicate incidents from retried webhooks?**  
    `src/ingestion.py` persists `idempotency_key` (explicit header or canonical JSON SHA-256) as primary key in `ingested_webhooks`; duplicates return `duplicate: true` with the original `incident_id`.
14. **How does knowledge-base retrieval fall back safely?**  
    Primary path uses TF-IDF cosine similarity; if the top score drops below threshold (`0.06`) or `force_keyword=True`, it falls back to token-overlap keyword scoring and tags `retrieval_mode`.
15. **How does the correlation engine work and what is its limitation?**  
    Additive heuristic score across service match (0.30) / shared dependency (0.22), matching category (0.25), time proximity (≤0.25), and Jaccard symptom overlap (≤0.20). Limitation: temporal proximity does not prove a shared root cause.
16. **How is blast radius calculated?**  
    NetworkX `ancestors` finds upstream callers depending on the target service, weighted by simulated node criticality and severity multiplier. Labelled simulated everywhere.
17. **What prevents unsafe remediation?**  
    Only `approver` can approve or simulate actions; simulation fails if recommendation status isn't `Approved`; actions are strictly dry-run with rollback simulation recorded in `audit_events`.
18. **Why split `app.py` into `ui/`?**  
    `app.py` was 1,430 lines (64 KB). Splitting styles, auth sidebar, core views, intelligence views, HITL view, and analytics/eval views keeps the entrypoint ~130 lines and easier to test and maintain.
19. **How do you prevent SQL injection?**  
    Strict parameterized queries (`?` and `:named`) in `src/database.py` and bound ORM statements in `src/db_models.py` — zero string interpolation of user input into SQL values.
20. **How did you fix the historical test-count mismatch?**  
    Ran `pytest --cov=src --cov-report=term-missing -q` once and standardized README, CI, and interview guide to the exact verified output: **177 passed, 87% coverage** (baseline before upgrades was 138 passed).

## 5. Step-by-Step 3-Minute Demo Script
1. Open Streamlit → **Quick Incident Explanation** → enter *"The database seems fine and CPU is normal, but the API is slow."* → show contradictory evidence & non-persistence.
2. Enter *"Please check prod."* → show vague-input refusal with follow-up questions.
3. Open **Explainability Panel** → leave Error Rate blank → show provisional score & per-factor weight redistribution.
4. Open **Service Dependency Graph** → choose `orders-db` (`Critical`) → explain upstream blast radius.
5. Open **Incident Replay Simulator** → replay `db_connection_exhaustion` → inspect timeline & runbook attribution.
6. Sign in as `viewer` vs `approver` → show **HITL Remediation Workflow** gating approval, dry-run simulation, and simulated rollback.
7. Open **AI Reliability & Evaluation** → walk through baseline vs post-fix comparison and residual failures.
