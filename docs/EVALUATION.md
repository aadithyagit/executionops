# ExecutionOps — NLU & Retrieval Evaluation Report

- **Date:** 2026-12-26
- **Dataset:** `data/eval_incidents.json` — **168 labelled synthetic SRE incidents**
  - 156 categorized incidents across 8 categories (incl. 12 negation/contradiction cases)
  - 12 vague/ambiguous inputs expecting `is_insufficient_evidence=True`
- **Reproduce:** `python scripts/evaluate_nlu.py` (writes `data/eval_results.json`)

> **Methodology & Honesty Caveat:** Lexicon and vague-input fixes were motivated by inspecting the baseline failure log (`data/eval_results_baseline.json`). Post-refinement scores below therefore represent **post-fix evaluation on this synthetic SRE dataset**, NOT an untouched blind production holdout.

## 1. Model Comparison (156 Categorized Incidents)

| Approach | Accuracy | Macro-F1 | Mean Latency (ms) | p95 Latency (ms) | External Cost |
|---|---|---|---|---|---|
| Naive Keyword Baseline | 63.46% | 0.6870 | 0.011 | — | \$0 (Local) |
| Deterministic NLU *(before fixes)* | 50.64% | 0.6048 | 0.109 | 0.169 | \$0 (Local) |
| **Deterministic NLU *(after fixes)*** | **89.74%** | **0.9172** | **0.154** | — | **\$0 (Local)** |
| TF-IDF + LogisticRegression *(5-fold CV)* | 73.72% | 0.7348 | 0.385 | — | \$0 (Local) |

## 2. Vague-Input & Negation Handling

| Capability | Before Fixes | After Fixes |
|---|---|---|
| Vague-input refusal (`n=12`) | 25.0% (3/12) | **100.0% (12/12)** |
| Negation category accuracy (`n=12`) | 66.7% (8/12) | **100.0% (12/12)** |
| Contradiction flag rate (`n=12`) | 75.0% (9/12) | **100.0% (12/12)** |

## 3. Per-Category Metrics (Deterministic NLU — Post-Refinement)

| Category | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| Performance and Latency | 0.9091 | 1.0000 | 0.9524 | 20 |
| Database and Storage | 1.0000 | 0.8421 | 0.9143 | 19 |
| Authentication and Access Control | 0.9474 | 0.9474 | 0.9474 | 19 |
| Application Failure and Exceptions | 0.9474 | 0.9000 | 0.9231 | 20 |
| Infrastructure and Capacity Constraints | 0.8000 | 0.8421 | 0.8205 | 19 |
| Data Pipeline and Scheduled Jobs | 1.0000 | 0.9474 | 0.9730 | 19 |
| External Dependency and Integrations | 1.0000 | 0.7500 | 0.8571 | 20 |
| Network and Connectivity | 0.9500 | 0.9500 | 0.9500 | 20 |

## 4. Knowledge Base Retrieval Smoke Eval (`n=16` queries)

| Mode | Hit@1 | Hit@3 | MRR |
|---|---|---|---|
| `semantic_tfidf` (TF-IDF + cosine) | 1.0000 | 1.0000 | 1.0000 |
| `keyword_fallback` (token overlap) | 1.0000 | 1.0000 | 1.0000 |

*Note: 16 queries over 16 runbooks/incidents is a small smoke check, not a large-scale IR benchmark.*

## 5. Major Root-Cause Defects Fixed From Baseline (77 → 16 failures)
1. `NETWORK_CONNECTIVITY` had **no `KEYWORD_PAIRS` entry** at all (recall jumped from 0.15 → 0.95).
2. `is_vague_input` only matched prefix strings ≤ 5 words, missing 9/12 realistic vague tickets (25% → 100%).
3. SRE terminology gaps (`pgbouncer`, `airflow`, `dag`, `kafka`, `stripe`, `razorpay`, `saml`, `rbac`, `keyerror`, `cpu utilization`, `disk space`).
4. Missing negation patterns for `"latency is normal"`, `"not crashing"`, `"no HTTP 500"`, and `"no auth errors"`.

All 14 targeted regression cases + 6 vague-input cases are locked into `tests/test_evaluation.py`.

## 6. All 16 Residual Failure Cases (Documented Honestly)

| ID | Expected | Predicted | Snippet |
|---|---|---|---|
| EVAL-026 | Database and Storage | Infrastructure and Capacity Constraints | Storage volume IOPS throttling caused WAL flush stalls on primary node |
| EVAL-031 | Database and Storage | Infrastructure and Capacity Constraints | Object storage bucket returned 503 SlowDown uploading snapshot archives |
| EVAL-036 | Database and Storage | General Operational Issue | VACUUM autoworkers fell behind causing transaction ID wraparound warnings |
| EVAL-047 | Authentication and Access Control | Network and Connectivity | API keys issued this morning fail signature verification with HTTP 401 across edge nodes |
| EVAL-065 | Application Failure and Exceptions | General Operational Issue | Schema validation mismatch between v1 and v2 DTOs triggers 500 serialization faults |
| EVAL-072 | Application Failure and Exceptions | General Operational Issue | Corrupt JSON deserialization throws uncaught ValueError inside webhook processor |
| EVAL-083 | Infrastructure and Capacity Constraints | Application Failure and Exceptions | Linux file descriptor ulimit hit 1024 per worker causing too many open files errors |
| EVAL-088 | Infrastructure and Capacity Constraints | General Operational Issue | Excessive disk write amplification wore out temp NVMe queue depth on batch hosts |
| EVAL-090 | Infrastructure and Capacity Constraints | General Operational Issue | Cgroup memory cap misconfiguration starved sidecar collector during peak ingestion |
| EVAL-095 | Data Pipeline and Scheduled Jobs | General Operational Issue | Scheduled report generation cron job exited with code 1 and skipped customer email exports |
| EVAL-114 | External Dependency and Integrations | Performance and Latency | Partner ERP SOAP endpoint changed TLS requirements breaking order fulfillment callbacks |
| EVAL-116 | External Dependency and Integrations | Authentication and Access Control | CRM webhook sync failing because third-party SaaS vendor revoked integration token |
| EVAL-119 | External Dependency and Integrations | General Operational Issue | Map geocoding third-party service deprecated v1 endpoint returning HTTP 410 Gone |
| EVAL-123 | External Dependency and Integrations | Performance and Latency | Vendor KYC verification API latency spiked to 15s breaking onboarding integration |
| EVAL-124 | External Dependency and Integrations | Infrastructure and Capacity Constraints | Cloudflare Turnstile endpoint unreachable from egress worker causing blocked signups |
| EVAL-133 | Network and Connectivity | Infrastructure and Capacity Constraints | Security group update blocked outbound port 443 network connectivity for API pods |
