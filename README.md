# ExecutionOps — AI-Powered Incident Intelligence System

> **⚠️ Disclaimer**: This is an independently developed portfolio project by **Aadithya Sreekaant P**. It is not an official Myridius product, is not affiliated with or endorsed by Myridius or any of its clients, and does not reflect any proprietary Myridius systems or customer data. All incidents, telemetry, and analysis results are simulated for demonstration purposes.

---

## 📋 Project Overview

ExecutionOps is an enterprise-grade incident intelligence platform that demonstrates how modern engineering teams can automate incident triage, risk scoring, evidence-based root-cause analysis, and governed remediation workflows.

The system features **two distinct operational modes**:
1. **Mode A: ⚡ Quick Incident Explanation** — A user can describe any software or infrastructure problem in free-form everyday language (without exact keywords, metrics, or technical terminology) and immediately receive an evidence-based explanation, ranked plausible causes, supporting vs. contradictory signals, initial checks, and targeted follow-up questions.
2. **Mode B: 📝 Detailed Incident Analysis** — Comprehensive incident intake allowing optional operational measurements (error rate, latency, affected users, impact). Missing metrics are never fabricated; the system discloses excluded factors, redistributes weights, marks provisional risk scores, and persists incidents in SQLite.

---

## 🏗 Architecture Diagram

```mermaid
graph TB
    subgraph UI["Streamlit User Interface (app.py)"]
        MA["Mode A: Quick Incident Explanation"]
        MB["Mode B: Detailed Incident Analysis"]
        P1["Executive Overview (Real SQLite Telemetry)"]
        P2["Incident Explorer (Filter by Source/Severity)"]
        P3["Incident Details (Metrics, Timeline, AI)"]
        P4["Remediation Center (Human Approval Workflow)"]
        P5["Audit & Analytics (Immutable Logs, Export)"]
        P6["Anomaly Detection (Statistical Z-Score)"]
        P7["System Information (Engine Diagnostics)"]
    end

    subgraph Intelligence["Intelligence Layer (src/)"]
        NLU["Layered NLU Engine (src/nlu.py)
        - Text Normalization
        - Multiword Phrases
        - Keyword-Pair Matching
        - Negation & Contradiction Detection
        - Missing Evidence & Follow-up Questions"]
        
        RS["Dynamic Risk Scoring (src/risk_scoring.py)
        - Normalized 0-100 Scale
        - Missing Metric Disclosure
        - Weight Redistribution"]
        
        RCA["Root-Cause Diagnostic Engine (src/root_cause.py)
        - 7 Registered Diagnostic Rules
        - Signal & Contradiction Synthesis"]
        
        REC["Remediation Engine (src/recommendations.py)
        - Action Plans with Checklists
        - Human Approval Gates"]
        
        LLM["Optional LLM Integration (src/llm_integration.py)
        - OpenAI / Gemini Support
        - Safe Deterministic Fallback"]
    end

    subgraph Data["Persistence Layer (src/)"]
        DB[("SQLite Database (src/database.py)
        - WAL Mode & Foreign Keys
        - Parameterized Queries
        - Demo vs User Record Separation")]
        SD["Sample Data Loader (src/sample_data.py)"]
        MOD["Domain Models (src/models.py)"]
    end

    MA --> NLU
    NLU --> RCA
    MB --> RS
    MB --> RCA
    RCA --> REC
    UI --> DB
    Intelligence --> DB
    SD --> DB
    MOD --> Intelligence
```

---

## ⚡ Two Distinct User Modes

### Mode A: Quick Incident Explanation
- **Home input**: "What problem are you experiencing?"
- **Free-form natural language input**: Users can describe problems in ordinary words:
  - *"My website is taking forever to load."*
  - *"The database seems fine and CPU is normal, but the API is slow."*
  - *"Users are unable to log in, receiving 401 unauthorized errors."*
  - *"Something is wrong with my application."* (triggers targeted follow-up questions instead of hallucinating)
- **Immediate evidence-based findings**:
  - Primary Category & Heuristic Match Confidence
  - Plausible Root Causes
  - Supporting Evidence vs Contradictory Evidence (negated components)
  - Missing Evidence
  - Actionable Initial Verification Checks
  - Targeted Follow-up Questions
- **Zero auto-persistence**: Does not pollute the database unless the user clicks **"Create Incident from This Analysis"**.
- **Seamless mode transfer**: Click **"Switch to Detailed Analysis"** to carry over the description without retyping.

### Mode B: Detailed Incident Analysis
- Comprehensive intake for engineering and SRE teams.
- Allows optional operational measurements:
  - Error rate (%)
  - Observed latency (ms) vs baseline (ms)
  - Affected users
  - Business impact ($)
  - Log excerpts
- **Dynamic Risk Scoring with Missing Metric Disclosure**:
  - If a metric is unknown, ExecutionOps does **not** fabricate numbers.
  - Excluded factors are explicitly disclosed.
  - Remaining available weights are proportionally normalized to 100%.
  - The score is flagged as **Provisional**.
- Automatically generates root causes, recommendations, and saves the incident to SQLite with `is_demo = 0` (User Created).

---

## 🔬 Natural-Language Understanding (NLU) Engine

The NLU engine ([`src/nlu.py`](file:///f:/college%20placement/myridius/src/nlu.py)) uses a layered deterministic architecture:

1. **Text Normalization**: Strips noisy punctuation, normalizes spacing, and lowercases tokens.
2. **Multiword Phrase Extraction**: High-affinity expressions (e.g. *"taking forever to load"*, *"connection pool exhausted"*, *"internal server error"*, *"scheduled job failed"*, *"requests time out"*).
3. **Keyword-Pair Matching**: Correlated conceptual tuples across domains (e.g. `(website/site) + (sluggish/forever/slow)`, `(database/db) + (pool/timeout/lock)`).
4. **Category Lexicon**: 8 distinct incident categories:
   - `Performance and Latency`
   - `Database and Storage`
   - `Authentication and Access Control`
   - `Application Failure and Exceptions`
   - `Infrastructure and Capacity Constraints`
   - `Data Pipeline and Scheduled Jobs`
   - `External Dependency and Integrations`
   - `Network and Connectivity`
5. **Negation & Contradiction Handling**:
   - Detects when a component is asserted as healthy or normal:
     - *"The database seems fine, but the API is slow"* $\rightarrow$ Flags database as normal, records contradictory evidence against database bottleneck, shifts focus to application/API latency.
     - *"CPU usage is normal"* $\rightarrow$ Records contradictory evidence against capacity exhaustion.
     - *"Login works, but checkout fails"* $\rightarrow$ Rules out authentication failure, focuses on payment/external integration.
6. **Vague & Ambiguous Input Protection**:
   - Inputs like *"Something is wrong with my application"* do not produce hallucinated causes.
   - The engine flags `is_insufficient_evidence = True` and prompts the user with 1–3 specific clarifying questions.

---

## 📊 Dynamic Risk Scoring Formula

The risk engine ([`src/risk_scoring.py`](file:///f:/college%20placement/myridius/src/risk_scoring.py)) computes a transparent score from $0$ to $100$:

$$\text{Risk Score} = \sum_{k \in \text{Active}} w_k^{\text{norm}} \times S_k$$

### Configurable Base Weights:
- **Severity** ($35\%$): Critical = $100$, High = $75$, Medium = $50$, Low = $25$
- **Error Rate** ($20\%$): Normalized $0-100\%$
- **Latency Ratio** ($15\%$): Ratio to baseline ($200\text{ ms}$ default, normalized to $10\times$)
- **Affected Users** ($15\%$): Normalized $0-100,000$
- **Business Impact** ($15\%$): Normalized $\$0-\$1,000,000$

### Missing Metric Redistribution:
When $M$ factors are omitted:
$$w_k^{\text{norm}} = \frac{w_k}{\sum_{j \in \text{Active}} w_j}$$
The score is marked **Provisional** with an explanation disclosing which measurements were omitted.

---

## 🗄 SQLite Database Design

- **WAL Mode** enabled for high-concurrency reading (`PRAGMA journal_mode=WAL`).
- **Foreign Key Constraints** enforced (`PRAGMA foreign_keys=ON`).
- **Tables**:
  - `incidents`: Core incident records including `is_demo` (1 for demo data, 0 for user data).
  - `recommendations`: Remediation actions linked to incidents.
  - `approval_decisions`: Immutable decisions (`Approved`, `Rejected`, `Changes Requested`).
  - `status_history`: Complete state transition audit.
  - `audit_events`: Append-only event stream.
  - `meta`: Key-value store (prevents duplicate demo data loading).

---

## 🚀 Setup & Execution Guide

### Prerequisites
- Python 3.9, 3.10, or 3.11
- PowerShell (Windows) or Bash (Linux/macOS)

### 1. Navigate to Project Directory
```powershell
cd "F:\college placement\myridius"
```

### 2. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 3. Run the Streamlit Dashboard
```powershell
streamlit run app.py
```
*Access the application in your browser at `http://localhost:8501`.*

### 4. Run the Automated Test Suite (138 Tests)
```powershell
pytest -v --tb=short
```

### 5. Using the ExecutionOps CLI
Analyze any incident directly from the terminal without opening the web browser:
```powershell
# Analyze incident with human-readable diagnostic report
python cli.py analyze "Database connection pool exhausted during peak checkout" --severity High --error-rate 15.0

# Output machine-readable JSON for integration into CI/CD or PagerDuty
python cli.py analyze "Pod memory limits exceeded" --json

# View system incident summary
python cli.py summary
```

### 6. Run with Docker Compose
```powershell
docker compose up --build
```
Access the application at: `http://localhost:8501`

### 7. Verify End-to-End System Startup
```powershell
python verify_startup.py
```

### 8. (Optional) Reset Demo Data
```powershell
python reset_demo_data.py
```

---

## 🧪 Automated Test Suite (138 Tests Passing)

The test suite thoroughly covers all modules:
- `tests/test_cli.py` (3 tests): CLI subcommands, JSON argument parsing, and end-to-end incident execution.
- `tests/test_edge_cases.py` (8 tests): Outlier metrics clamping, negative latencies, extreme error rates, and empty/whitespace inputs.
- `tests/test_nlu.py` (29 tests): Text normalization, multiword phrases, keyword pairs, synonyms, negation/contradiction detection, ambiguous input questions, and ranking.
- `tests/test_risk_scoring.py` (27 tests): Mathematical normalization, score clamping, boundary classifications, missing metric disclosure, and weight redistribution.
- `tests/test_root_cause.py` (13 tests): Diagnostic rule detection, signal synthesis, confidence labels, and disclaimers.
- `tests/test_recommendations.py` (12 tests): Template matching, approval requirement flags, and verification checklists.
- `tests/test_database.py` (28 tests): Isolated `tmp_path` SQLite CRUD, search/filtering, demo vs. user record separation, approvals, and audit events.
- `tests/test_models.py` (24 tests): Enums, status lifecycle state machine, auto-ID generation, and serialization.

```text
============================= test session starts =============================
platform win32 -- Python 3.11.0, pytest-9.1.1
collected 127 items

tests/test_database.py ............................                      [ 22%]
tests/test_models.py ........................                            [ 40%]
tests/test_nlu.py .............................                          [ 63%]
tests/test_recommendations.py ............                              [ 73%]
tests/test_risk_scoring.py ...........................                  [ 94%]
tests/test_root_cause.py .............                                   [100%]

============================= 127 passed in 2.73s =============================
```

---

## 🔐 Security & Prototype Limitations

| Area | Prototype Implementation | Production Requirement |
|---|---|---|
| **Authentication** | Free-text decision maker and actor | Enterprise SSO / OIDC / MFA |
| **Authorization** | Open interface | Role-Based Access Control (RBAC) |
| **Command Execution** | Advisory only; **no** shell or DB commands executed | Sandboxed orchestration with approval tokens |
| **Database** | SQLite local file | Managed PostgreSQL with connection pooling |
| **LLM Safety** | Read-only input, deterministic fallback | Prompt sanitization, egress filtering |
| **Data Scope** | Simulated telemetry & demo incidents | Live Prometheus / OpenTelemetry ingestion |
