# ExecutionOps — Technical Interview Preparation Guide

> **⚠️ Disclaimer**: ExecutionOps is an independently developed portfolio project created by **Aadithya Sreekaant P**. It is not an official Myridius product, is not affiliated with or endorsed by Myridius, and does not reflect any proprietary Myridius systems or customer data. All incident data and metrics are simulated for demonstration purposes only.

---

## ⏱ 30-Second Elevator Pitch

> "ExecutionOps is an AI-powered incident intelligence platform I built to demonstrate enterprise software engineering and applied AI triage. It provides two operational modes: a Quick Explanation mode where engineers can describe any software problem in plain English without exact metrics and get instant evidence-based root-cause hypotheses, and a Detailed Analysis mode that dynamically scores risk, isolates missing metrics, and enforces human-in-the-loop approvals before sensitive remediation. It runs on Streamlit and SQLite, operates completely without external paid APIs using layered deterministic heuristics, and includes a 127-test pytest suite. I built it to show how AI-native systems can accelerate incident triage while keeping humans accountable for critical infrastructure decisions."

---

## 🕐 2-Minute Technical Breakdown

**The Problem:**
During production incidents, engineers face alert fatigue and spend the first 20 minutes triaging: What is affected? What probably broke? What runbook should I run? How much risk are we taking if we restart the service?

**The Solution:**
ExecutionOps introduces an interactive triage layer:
1. **Mode A (Quick Incident Explanation)**: Uses a layered Natural Language Understanding engine ([`src/nlu.py`](file:///f:/college%20placement/myridius/src/nlu.py)) that combines multiword phrases, keyword pairs, and negation detection. For example, if a user enters: *"The database seems fine, but the API is slow and taking forever to load"*, the engine detects that the database is healthy (contrary evidence against a database bottleneck), scores the issue under Performance & Latency, identifies plausible causes, provides initial checks, and generates follow-up questions. It doesn't save to SQLite until the user explicitly confirms creation.
2. **Mode B (Detailed Incident Analysis)**: Accepts operational metrics (error rate, latency, users, impact). If any metrics are unknown, it doesn't fabricate numbers; it discloses the missing factors, redistributes the active weights to 100%, flags the score as Provisional, and generates structured recommendations.
3. **Governed Remediation**: Sensitive remediation actions require human approval (`Approve`, `Reject` with mandatory reason, or `Request Changes`). All decisions are appended to an immutable audit trail.
4. **Data-Driven Architecture**: The dashboard calculates real KPIs, MTTR, and distribution charts directly from SQLite rows, clearly distinguishing between user-created incidents and simulated demo incidents.

---

## 🎯 Deep-Dive Architectural Concepts

### 1. Why Keyword Pairs Outperform Naive Single-Keyword Matching
Naive keyword matching often fails due to ambiguity:
- A text containing *"database"* could mean a database failure, or it could mean *"The database is healthy, but the API is slow"*.
- Single-word matching would misdiagnose that statement as a database issue simply because the token *"database"* is present.
- ExecutionOps uses **correlated keyword pairs** and **multiword phrases** (e.g. `(database) + (timeout/pool/lock)`) combined with **negation rules** that recognize patterns like `(database) + (seems fine / is healthy / is normal)`. This down-weights the negated category and records explicit contradictory evidence.

### 2. How the System Handles Vague Descriptions
If an engineer types *"Something is wrong with my application"* or *"It is not working"*, naive systems either crash or hallucinate a generic cause.
ExecutionOps uses `is_vague_input()`:
- It flags `is_insufficient_evidence = True`.
- It displays a prominent notification: *"The description is too broad to pinpoint an exact category or cause."*
- It presents 1–3 targeted follow-up questions (e.g. *"Does the application fail to open entirely, or does it open but respond slowly?"*).
- It provides high-level health check steps without pretending to know the exact root cause.

### 3. Handling Missing Operational Measurements
In production triage, exact error rates or latency values are often not yet available.
Many naive algorithms default missing fields to zero, which artificially deflates the calculated risk score.
ExecutionOps handles this with **proportional weight redistribution**:
$$\text{Active Weights Sum} = \sum_{k \in \text{Available}} w_k, \quad w_k^{\text{effective}} = \frac{w_k}{\text{Active Weights Sum}}$$
The system flags the score as **Provisional**, explicitly names the missing factors in the explanation, and informs the operator that the score reflects only available evidence.

### 4. Distinguishing Hypotheses from Verified Root Causes
ExecutionOps explicitly labels all diagnostic output as **hypotheses based on observable signals**.
Confidence is reported as a heuristic score ($0.0-1.0$) with qualitative labels (`High`, `Medium`, `Low`), and a mandatory disclaimer reminds the engineer that physical telemetry must confirm the diagnosis before destructive action is taken.

---

## ❓ 10 Technical Interview Questions & Model Answers

**Q1: How does your Natural Language Understanding engine work without external API dependencies?**
> "It uses a multi-layered deterministic NLP pipeline written in pure Python. Layer 1 normalizes text and strips noise. Layer 2 checks for high-affinity multiword expressions like 'taking forever to load' or 'connection pool exhausted'. Layer 3 matches correlated keyword pairs. Layer 4 scans for negation and component health patterns like 'database seems fine' or 'CPU is normal' to apply penalties and record contradictory evidence. Layer 5 checks for ambiguous input to avoid hallucinations, and Layer 6 ranks candidate categories and synthesizes evidence."

**Q2: How do you prevent SQL injection in the persistence layer?**
> "We exclusively use parameterized queries with SQLite placeholders (`:key` or `?`) passed as tuples or dictionaries to `cursor.execute()`. Even in dynamic update queries like `update_incident()`, the column names are generated from validated dictionary keys, while all values are bound through parameter placeholders. String formatting is never used to interpolate user input into SQL."

**Q3: How does your risk scoring formula handle missing or incomplete metrics?**
> "Unlike systems that substitute missing metrics with zero—which improperly suppresses the risk score—ExecutionOps excludes unmeasured factors and proportionally normalizes the remaining weights so they continue to sum to 1.0. It sets `is_provisional = True` and explicitly lists the omitted factors in the explanation, ensuring total mathematical transparency."

**Q4: How does the system enforce incident lifecycle integrity?**
> "We maintain an explicit finite state machine in `src/models.py` via `VALID_TRANSITIONS`. For example, an incident in `Open` can only move to `Investigating` or `Closed`; it cannot jump directly to `Resolved`. `Closed` is terminal. The UI dynamically populates selectboxes based on allowed transitions, and the database records each transition in `status_history` and `audit_events`."

**Q5: What was the rationale behind using SQLite instead of PostgreSQL for this portfolio project?**
> "For a standalone portfolio application demonstrated on Windows or Linux, SQLite provides zero-configuration setup, zero external services to install, file-based persistence, and native Python support. To ensure reliability, we enabled WAL mode (`PRAGMA journal_mode=WAL`) and foreign keys (`PRAGMA foreign_keys=ON`). In our architecture documentation, we explicitly document that an enterprise production deployment would migrate to PostgreSQL with connection pooling."

**Q6: How do you distinguish between user-created records and simulated demo data?**
> "We added an `is_demo` integer flag to the `incidents` table. Sample incidents seeded by `sample_data.py` have `is_demo = 1`, while incidents created through Mode A or Mode B have `is_demo = 0`. In the UI, users can filter the entire dashboard by 'All Incidents', 'User Created Only', or 'Simulated Demo Only', and each incident displays a distinct source badge."

**Q7: How does your anomaly detection module function?**
> "It uses statistical Z-score detection: $Z = \frac{x - \mu}{\sigma}$. Points exceeding $\pm 2.5\sigma$ from the baseline mean are flagged as anomalies. We chose Z-score because it is deterministic, explainable, and easily visualized on time-series charts. The UI explicitly labels the telemetry as synthetic to avoid misleading the user."

**Q8: What happens if an LLM API key is not configured?**
> "The platform is completely functional without any API key. In `src/llm_integration.py`, if neither `OPENAI_API_KEY` nor `GOOGLE_API_KEY` is set, or if an API call fails due to network issues, the system automatically falls back to an intelligent, rule-based summary generated from our local NLU and RCA engines. No exception is thrown, and no user workflow is blocked."

**Q9: How do you prevent duplicate demo data from being inserted on every Streamlit rerun?**
> "Streamlit reruns the script on user interactions. To make data loading idempotent, we maintain a `meta` table in SQLite with a `sample_data_loaded` key. `is_sample_data_loaded()` checks this flag on startup. If set, `load_sample_data()` immediately exits without touching the database."

**Q10: What is your testing strategy and coverage?**
> "We have 127 automated tests in pytest across six test modules: NLU (synonyms, keyword pairs, phrases, negation, ambiguous input), risk scoring (normalization, clamping, missing metrics, weight redistribution), RCA rules, recommendations, database CRUD and search, and domain models. Tests run in isolated temporary SQLite databases via pytest `tmp_path` fixtures to prevent state pollution."

---

## 🤝 5 HR & Behavioral Interview Questions

**Q1: What motivated you to build ExecutionOps?**
> "I wanted to build a portfolio project that demonstrates senior-level engineering thinking: end-to-end architecture, transparent algorithms, clean UI, and governed automation. Incident management is a high-stakes domain where AI should augment human judgment rather than replace it. I wanted to showcase that I can design practical, reliable software with accountability built into the design."

**Q2: What was the most technically challenging problem you solved?**
> "Handling negation and contradictory evidence in natural language. If a user says 'The database is fine, but the API is slow', a naive keyword search flags a database issue. Building a regex-backed negation layer that identifies component health statements, penalizes the negated category, and elevates alternative hypotheses required careful algorithmic design and testing."

**Q3: How do you ensure the system doesn't overpromise AI capabilities?**
> "Through radical transparency. We explicitly label rule-based outputs as rule-based, simulated data as simulated, and diagnostic findings as hypotheses rather than verified root causes. When metrics are missing, we disclose them instead of guessing numbers. Trust in engineering tools requires honesty about system limitations."

**Q4: If you had another month to work on this, what would you add?**
> "First, I'd connect live telemetry ingestion via OpenTelemetry or Prometheus API. Second, I'd implement SAML/OIDC authentication so decision-makers are verified cryptographically. Third, I'd implement a vector similarity store for historical post-mortems so past incident resolutions can be retrieved during live triage."

**Q5: What does this project demonstrate about your engineering standards?**
> "It demonstrates that I don't just write code that 'works on my machine'—I write maintainable, tested, documented, and user-friendly software. I value clean architecture, automated testing (127 passing tests), comprehensive documentation, and graceful error handling."

---

## 🎭 3-Minute Live Interview Demonstration Script

Follow this script when presenting ExecutionOps to an interviewer:

1. **Step 1: Open Mode A (Quick Incident Explanation)**
   - Navigate to `⚡ Quick Incident Explanation`.
   - Select the example: *"The database seems fine and CPU is normal, but the API is slow."*
   - Click **"Explain Problem"**.
   - **Point out to the interviewer**:
     - The system categorized this under **Performance and Latency**, *not* Database.
     - Show the **Contradictory Signals** panel: *"The user reported that the database appears healthy/normal..."*
     - Show the **Plausible Causes**, **Initial Checks checklist**, and **Targeted Follow-Up Questions**.

2. **Step 2: Test Ambiguous Input Protection**
   - Enter: *"Something is wrong with my application."*
   - Click **"Explain Problem"**.
   - **Point out to the interviewer**:
     - The system flags **Insufficient Operational Evidence**.
     - It avoids hallucinating causes and asks 3 specific clarifying questions.

3. **Step 3: Convert to an Incident**
   - Click **"Create Incident from This Analysis"**.
   - Confirm details and click **"Confirm & Save Incident to Database"**.
   - Show the success alert with the generated `INC-XXXXXXXX` ID and calculated provisional risk score.

4. **Step 4: Show Governed Remediation Center**
   - Navigate to `🛠 Remediation Center`.
   - Expand a pending recommendation.
   - Show the verification checklist.
   - Enter a decision maker name, select **Approve**, and submit.
   - Show that the decision is immediately recorded in the immutable **Decision History** and **Audit Trail**.

5. **Step 5: Show the Data-Driven Overview**
   - Navigate to `📊 Executive Overview`.
   - Filter by **"User Created Only"** to show the incident created in Step 3.
   - Filter by **"All Incidents"** to show real-time MTTR and distributions computed directly from SQLite.
