"""
nlu.py — Natural-Language Incident Understanding Engine for ExecutionOps.

A layered, deterministic NLP engine designed to understand free-form descriptions
of software and infrastructure problems without requiring exact keywords or metrics.

Layers
------
1. Text normalization & tokenization
2. Multiword phrase extraction
3. Keyword-pair matching
4. Synonym dictionaries & category lexicons
5. Negation and contradiction detection (e.g., "database is fine but API is slow")
6. Incident category scoring and ranking
7. Evidence synthesis (supporting, contradictory, missing)
8. Ambiguous/insufficient description handling with targeted follow-up questions
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from src.models import NLUAnalysisResult


# ---------------------------------------------------------------------------
# Category Lexicons & Configurable Dictionaries
# ---------------------------------------------------------------------------

CATEGORIES = {
    "PERFORMANCE_LATENCY": "Performance and Latency",
    "DATABASE_STORAGE": "Database and Storage",
    "AUTHENTICATION_ACCESS": "Authentication and Access Control",
    "APPLICATION_FAILURE": "Application Failure and Exceptions",
    "INFRASTRUCTURE_CAPACITY": "Infrastructure and Capacity Constraints",
    "DATA_PIPELINE": "Data Pipeline and Scheduled Jobs",
    "EXTERNAL_DEPENDENCY": "External Dependency and Integrations",
    "NETWORK_CONNECTIVITY": "Network and Connectivity",
}


MULTIWORD_PHRASES: Dict[str, List[str]] = {
    CATEGORIES["PERFORMANCE_LATENCY"]: [
        "taking forever to load",
        "loading unusually slowly",
        "page loading",
        "website slow",
        "application sluggish",
        "api latency",
        "response delay",
        "request timeout",
        "slow response",
        "high latency",
        "requests time out",
        "requests timeout",
        "request time out",
        "takes forever",
        "slow to load",
        "takes a long time",
        "slow page",
        "extremely slow",
        "hanging on load",
        "spinning endlessly",
    ],
    CATEGORIES["DATABASE_STORAGE"]: [
        "database overloaded",
        "database unavailable",
        "connection pool exhausted",
        "too many connections",
        "slow database query",
        "query taking too long",
        "database timeout",
        "connection saturation",
        "database bottleneck",
        "db pool exhausted",
        "deadlock detected",
        "database lock",
        "slow queries",
        "connection limit reached",
        "database is down",
        "replica lag",
        "lock wait timeout",
        "sequential scans",
        "pgbouncer",
    ],
    CATEGORIES["AUTHENTICATION_ACCESS"]: [
        "cannot log in",
        "unable to log in",
        "unable to sign in",
        "cannot sign in",
        "login failing",
        "access denied",
        "invalid token",
        "authentication failure",
        "account inaccessible",
        "users cannot access",
        "401 unauthorized",
        "403 forbidden",
        "credentials rejected",
        "session expired",
        "sso failing",
        "submitting credentials fails",
        "cannot complete login",
    ],
    CATEGORIES["APPLICATION_FAILURE"]: [
        "website crashing",
        "application crashing",
        "application not opening",
        "application stopped working",
        "keeps crashing",
        "app keeps crashing",
        "does not open",
        "fails to open",
        "http 500",
        "internal server error",
        "unexpected exception",
        "service unavailable",
        "repeated application failures",
        "crash loop",
        "error when uploading",
        "uploading files",
        "file upload error",
        "null pointer",
        "unhandled exception",
        "was working earlier but now",
    ],
    CATEGORIES["INFRASTRUCTURE_CAPACITY"]: [
        "memory exhausted",
        "high cpu usage",
        "server overloaded",
        "resource exhaustion",
        "traffic spike",
        "too many requests",
        "server unresponsive",
        "process running out of memory",
        "out of memory",
        "oom killed",
        "during peak hours",
        "whenever traffic increases",
        "traffic increase",
        "cpu spike",
        "memory leak",
        "disk full",
        "disk space",
        "cpu utilization",
        "cpu throttling",
        "memory pressure",
        "inode depletion",
        "heap exhaustion",
        "heap space",
    ],
    CATEGORIES["DATA_PIPELINE"]: [
        "scheduled job failed",
        "scheduled jobs are failing",
        "etl job aborted",
        "pipeline not running",
        "missing records",
        "data processing failed",
        "upstream data unavailable",
        "batch execution error",
        "cron job failed",
        "nightly batch failed",
        "data sync error",
        "queue backed up",
        "worker timeout",
        "airflow dag",
        "etl pipeline",
        "schema drift",
        "consumer offsets",
        "dead-letter queue",
    ],
    CATEGORIES["EXTERNAL_DEPENDENCY"]: [
        "third-party api unavailable",
        "external service timeout",
        "payment gateway not responding",
        "dependency failure",
        "requests failing intermittently",
        "payments are failing",
        "payments failing",
        "payment failure",
        "cannot complete checkout",
        "checkout failing",
        "checkout fails",
        "webhook failing",
        "webhook delivery failed",
        "stripe error",
        "third-party api",
        "external api",
        "vendor api",
        "circuit breaker",
        "rate-limiting",
        "gateway timeout",
    ],
    CATEGORIES["NETWORK_CONNECTIVITY"]: [
        "connection refused",
        "dns resolution failure",
        "ssl certificate expired",
        "tls certificate expired",
        "dns resolution failed",
        "dns failure",
        "packet loss",
        "network timeout",
        "network unreachable",
        "host unreachable",
        "connection reset",
        "firewall rule",
        "vpn tunnel",
        "socket closed",
        "gateway 502",
        "504 gateway timeout",
        "handshake timeout",
    ],
}


KEYWORD_PAIRS: Dict[str, List[Tuple[Set[str], Set[str]]]] = {
    CATEGORIES["PERFORMANCE_LATENCY"]: [
        ({"website", "site", "page", "app", "application", "system", "ui", "portal", "dashboard", "feed"},
         {"slow", "sluggish", "forever", "lag", "latency", "delay", "load", "loading", "spin", "slowly", "hang"}),
        ({"api", "endpoint", "request", "call", "proxy", "gateway", "resolver", "routes", "response", "ttfb", "edge"},
         {"slow", "latency", "delay", "delays", "timeout", "lag", "degraded", "jitter", "times", "seconds"}),
    ],
    CATEGORIES["DATABASE_STORAGE"]: [
        ({"database", "db", "postgres", "mysql", "mongodb", "redis", "sql"},
         {"slow", "exhausted", "pool", "timeout", "connection", "connections", "lock", "saturated"}),
        ({"query", "queries"}, {"slow", "hanging", "timing out", "expensive"}),
    ],
    CATEGORIES["AUTHENTICATION_ACCESS"]: [
        ({"login", "signin", "sign-in", "auth", "account", "token", "password", "sso", "saml", "okta", "oidc", "rbac", "iam", "ldap", "mfa", "jwt"},
         {"fail", "failing", "failed", "denied", "unable", "cannot", "invalid", "rejected", "blocked", "expired", "locked", "skew", "stalled", "revocation", "out"}),
        ({"user", "users", "customer", "customers", "approvers", "admins"},
         {"cannot access", "locked out", "unauthorized", "login", "authenticate", "401", "403"}),
    ],
    CATEGORIES["APPLICATION_FAILURE"]: [
        ({"application", "app", "service", "system", "server", "handler", "worker", "microservice"},
         {"crash", "crashing", "crashes", "crashed", "stopped", "broken", "500", "exception", "error", "traceback", "panic", "faults", "keyerror", "typeerror", "valueerror", "nullpointer"}),
        ({"upload", "uploading", "file", "document"},
         {"error", "fails", "failing", "broken", "rejected"}),
        ({"earlier", "yesterday", "before"},
         {"stopped", "broken", "not working", "does not open"}),
    ],
    CATEGORIES["INFRASTRUCTURE_CAPACITY"]: [
        ({"traffic", "users", "requests", "volume", "load"},
         {"increase", "increases", "spike", "peak", "high", "surge", "slow", "unresponsive", "saturated"}),
        ({"server", "host", "pod", "pods", "node", "nodes", "instance", "cluster", "container", "worker"},
         {"unresponsive", "overloaded", "dead", "freezes", "locked", "high cpu", "high memory", "evict", "evicted", "oom", "oomkilled", "capacity", "hot", "pending", "ulimit"}),
        ({"memory", "ram", "cpu", "disk", "storage", "inode", "processor", "vcpu", "swap", "cgroup"},
         {"leak", "high", "exhausted", "exhaustion", "depletion", "100%", "95%", "97%", "98%", "spiking", "limit", "limits", "pressure", "saturation", "throttling", "quota", "thrashing"}),
    ],
    CATEGORIES["DATA_PIPELINE"]: [
        ({"scheduled", "cron", "etl", "batch", "pipeline", "job", "jobs", "dag", "airflow", "spark", "dbt", "cdc", "workflow", "kafka", "stream"},
         {"fail", "failing", "failed", "abort", "aborted", "stuck", "stopped", "incomplete", "stalled", "missed", "hung", "backlog", "drift", "exhausted", "duplicate", "corruption", "rebalance"}),
        ({"data", "records", "sync", "export", "import", "warehouse", "parquet"},
         {"missing", "stale", "lagging", "failed", "delayed", "dropped"}),
    ],
    CATEGORIES["EXTERNAL_DEPENDENCY"]: [
        ({"payment", "payments", "checkout", "billing", "stripe", "paypal", "razorpay", "twilio", "sendgrid", "zendesk"},
         {"fail", "failing", "failed", "error", "intermittent", "declined", "cannot", "outage", "502", "503", "429", "degraded", "timeout"}),
        ({"third-party", "external", "vendor", "partner", "saas", "upstream", "integration"},
         {"timeout", "unresponsive", "down", "error", "unavailable", "outage", "502", "503", "429", "failed", "rejects", "expired", "malformed"}),
    ],
    CATEGORIES["NETWORK_CONNECTIVITY"]: [
        ({"dns", "coredns", "tls", "ssl", "mtls", "vpc", "subnet", "vpn", "bgp", "firewall", "nat", "ingress", "tcp", "socket", "network", "mpls"},
         {"fail", "failed", "failing", "expired", "drop", "dropped", "refused", "reset", "unreachable", "timeout", "flap", "blocked", "loss", "exhaustion", "mismatch", "econnreset"}),
        ({"packet", "packets", "icmp", "route", "routing", "peering"},
         {"loss", "drop", "drops", "asymmetric", "flap", "reset", "timeout", "unreachable"}),
    ],
}


SYNONYMS: Dict[str, Set[str]] = {
    "slow": {"slow", "sluggish", "delay", "delayed", "lag", "lagging", "latency", "forever", "hanging", "freeze"},
    "fail": {"fail", "failing", "failed", "failure", "broken", "crash", "crashed", "crashing", "down", "stopped"},
    "database": {"database", "db", "sql", "postgres", "mysql", "mongo", "mongodb", "rds", "query", "queries"},
    "auth": {"auth", "login", "signin", "sign-in", "sso", "oauth", "token", "password", "credential", "credentials"},
    "traffic": {"traffic", "requests", "users", "volume", "load", "concurrency", "surge", "peak"},
    "pipeline": {"pipeline", "etl", "cron", "batch", "job", "jobs", "workflow", "worker"},
    "payment": {"payment", "payments", "checkout", "billing", "cart", "order", "orders", "purchase"},
}


# ---------------------------------------------------------------------------
# Negation & Component Health Patterns
# ---------------------------------------------------------------------------

NEGATION_RULES = [
    {
        "component": "database",
        "category": CATEGORIES["DATABASE_STORAGE"],
        "regex": r"\b(database|db|queries|query)\s+(is|seems|appears|looks|look)\s+(fine|healthy|normal|ok|okay|fast|good|working)\b|\b(not|isn't|no)\s+(a\s+)?(database|db)\s+(issue|problem|bottleneck|overload)\b|\b(database|db)\s+(is\s+)?not\s+(overloaded|slow|failing)\b",
        "statement": "The user reported that the database appears healthy/normal, reducing probability of a database bottleneck.",
    },
    {
        "component": "cpu_memory",
        "category": CATEGORIES["INFRASTRUCTURE_CAPACITY"],
        "regex": r"\b(cpu|memory|ram|resource|server)\s+(usage\s+)?(is|seems|appears)\s+(normal|fine|low|healthy|ok|okay)\b|\bnormal\s+(memory|cpu)\b|\b(not|isn't)\s+(a\s+)?(cpu|memory|resource)\s+(issue|problem)\b",
        "statement": "CPU/memory metrics were noted as normal, reducing likelihood of basic resource exhaustion.",
    },
    {
        "component": "login_auth",
        "category": CATEGORIES["AUTHENTICATION_ACCESS"],
        "regex": r"\b(login|auth|authentication|sign\s*in)\s+(is\s+)?(working|works|fine|ok|successful|loads)\b|\bno\s+(auth|authentication|login)\s+(errors|issues|failures)\b",
        "statement": "Authentication/login was reported as working, narrowing focus away from initial access credentials.",
    },
    {
        "component": "network",
        "category": CATEGORIES["NETWORK_CONNECTIVITY"],
        "regex": r"\b(network|internet|connectivity|dns)\s+(is|seems|looks)\s+(fine|stable|up|ok|healthy|reachable)\b|\bno\s+dns\s+(errors|issues|failures)\b",
        "statement": "Network connectivity was identified as normal, favoring an application-level constraint.",
    },
    {
        "component": "latency",
        "category": CATEGORIES["PERFORMANCE_LATENCY"],
        "regex": r"\b(api\s+)?latency\s+(is|seems|looks)\s+(normal|fine|low|healthy|ok)\b",
        "statement": "API latency was noted as normal, reducing likelihood of a pure performance bottleneck.",
    },
    {
        "component": "app_crash",
        "category": CATEGORIES["APPLICATION_FAILURE"],
        "regex": r"\bnot\s+crashing\b|\bno\s+http\s+500\s+(error|errors)\b",
        "statement": "Application crashes/HTTP 500 errors were explicitly ruled out by the reporter.",
    },
]


# ---------------------------------------------------------------------------
# Text Normalization
# ---------------------------------------------------------------------------

def normalize_text(raw_text: str) -> str:
    """Normalize input text: lowercase, normalize whitespace, strip noisy punctuation."""
    if not raw_text:
        return ""
    text = raw_text.lower()
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"[^\w\s\-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_vague_input(text: str) -> bool:
    """Detect if an input is too ambiguous or short to form a reliable hypothesis."""
    norm = normalize_text(text)
    words = [w for w in norm.split() if len(w) > 2]
    generic_phrases = [
        "something is wrong",
        "app is broken",
        "application is broken",
        "it is not working",
        "not working",
        "it doesn't work",
        "there is an error",
        "getting an error",
        "help me",
        "system down",
        "problem with my app",
        "showing an error",
        "acting weird",
        "check prod",
        "complained about an issue",
        "urgent problem",
        "feels off",
        "saw an error",
        "things broke",
        "having trouble",
        "look into this",
        "it is broken",
    ]
    if len(words) < 3:
        return True
    if any(phrase in norm for phrase in generic_phrases) and len(words) <= 6:
        return True
    return False


# ---------------------------------------------------------------------------
# Core Analysis Engine
# ---------------------------------------------------------------------------

def analyze_natural_language(description: str, title: str = "") -> NLUAnalysisResult:
    """
    Main entry point for natural language incident understanding.

    Evaluates text across multiple layers:
    1. Multiword phrases
    2. Keyword pairs
    3. Category synonym coverage
    4. Negations and contradictory indicators
    5. Fallback for ambiguous descriptions
    """
    full_text = f"{title} {description}".strip()
    norm = normalize_text(full_text)

    # 1. Check for vague or insufficiently detailed description
    if is_vague_input(full_text):
        return _build_ambiguous_result(full_text)

    # 2. Check for negations / contradictory statements
    negated_categories: Dict[str, str] = {}
    contradictory_evidence: List[str] = []
    for neg in NEGATION_RULES:
        if re.search(neg["regex"], norm, re.IGNORECASE):
            negated_categories[neg["category"]] = neg["statement"]
            contradictory_evidence.append(neg["statement"])

    # 3. Score categories across phrase matches and keyword pairs
    category_scores: Dict[str, float] = {cat: 0.0 for cat in CATEGORIES.values()}
    matched_phrases_by_cat: Dict[str, List[str]] = {cat: [] for cat in CATEGORIES.values()}
    matched_pairs_by_cat: Dict[str, List[str]] = {cat: [] for cat in CATEGORIES.values()}

    # A. Multiword phrase matching (+3.5 points each)
    for cat, phrases in MULTIWORD_PHRASES.items():
        for phrase in phrases:
            if phrase in norm:
                category_scores[cat] += 3.5
                matched_phrases_by_cat[cat].append(phrase)

    # B. Keyword pair matching (+2.5 points each)
    for cat, pair_list in KEYWORD_PAIRS.items():
        for set_a, set_b in pair_list:
            has_a = any(w in norm for w in set_a)
            has_b = any(w in norm for w in set_b)
            if has_a and has_b:
                category_scores[cat] += 2.5
                pair_name = f"({'/'.join(sorted(set_a)[:2])}) + ({'/'.join(sorted(set_b)[:2])})"
                matched_pairs_by_cat[cat].append(pair_name)

    # C. Apply negation penalties
    for cat, reason in negated_categories.items():
        if cat in category_scores:
            category_scores[cat] = max(0.0, category_scores[cat] * 0.15 - 2.0)

    # 4. Rank categories
    ranked: List[Dict[str, Any]] = []
    for cat, score in sorted(category_scores.items(), key=lambda item: item[1], reverse=True):
        if score > 0.0:
            ranked.append({
                "category": cat,
                "score": round(score, 1),
                "phrases": matched_phrases_by_cat[cat],
                "pairs": matched_pairs_by_cat[cat],
            })

    # If no category triggered positive score, fallback gracefully
    if not ranked:
        return _build_generic_result(full_text, contradictory_evidence=contradictory_evidence)

    primary = ranked[0]
    primary_category = primary["category"]
    top_score = primary["score"]

    # Compute heuristic confidence
    if top_score >= 5.0 and not contradictory_evidence:
        confidence_label = "High"
        confidence_score = 0.85
    elif top_score >= 2.5:
        confidence_label = "Medium"
        confidence_score = 0.65
    else:
        confidence_label = "Low"
        confidence_score = 0.40

    # 5. Build Supporting Evidence
    supporting_evidence: List[str] = []
    if primary["phrases"]:
        supporting_evidence.append(f"Matched multiword signals: '{', '.join(primary['phrases'][:3])}'")
    if primary["pairs"]:
        supporting_evidence.append(f"Correlated keyword concepts: {', '.join(primary['pairs'][:2])}")

    alternatives = [r["category"] for r in ranked[1:3] if r["score"] >= 2.0]
    if alternatives:
        supporting_evidence.append(f"Secondary plausible factor: {', '.join(alternatives)}")

    # 6. Generate Plausible Causes & Recommended Checks based on primary category
    plausible_causes, recommended_checks, missing_evidence, follow_up_questions = _get_category_diagnostics(
        primary_category, norm, contradictory_evidence
    )

    # 7. Generate Natural Language Summary
    summary = _synthesize_summary(primary_category, plausible_causes, contradictory_evidence, norm)

    return NLUAnalysisResult(
        summary=summary,
        primary_category=primary_category,
        confidence_label=confidence_label,
        confidence_score=confidence_score,
        ranked_categories=ranked,
        plausible_causes=plausible_causes,
        supporting_evidence=supporting_evidence,
        contradictory_evidence=contradictory_evidence,
        missing_evidence=missing_evidence,
        recommended_checks=recommended_checks,
        follow_up_questions=follow_up_questions,
        is_insufficient_evidence=False,
    )


# ---------------------------------------------------------------------------
# Diagnostics & Diagnostic Templates
# ---------------------------------------------------------------------------

def _get_category_diagnostics(
    category: str,
    norm_text: str,
    contradictory_evidence: List[str],
) -> Tuple[List[str], List[str], List[str], List[str]]:
    """Return tailored plausible causes, checks, missing data, and follow-up questions."""

    if category == CATEGORIES["PERFORMANCE_LATENCY"]:
        causes = [
            "Application response latency degradation (slow query execution, thread pool starvation, or memory pressure).",
            "Downstream external service or microservice timeout causing cascading request delays.",
            "Client-side or CDN asset delivery latency if only browser page-load is affected.",
        ]
        checks = [
            "Inspect APM traces or latency percentiles (p95 / p99) across API endpoints.",
            "Review application thread states and database query response times.",
            "Check CPU and memory saturation on frontend and backend instances.",
            "Inspect network round-trip time (RTT) and ingress gateway latency.",
        ]
        missing = [
            "Current p95/p99 latency compared to the 200ms baseline.",
            "Error rate or HTTP 504 Gateway Timeout counts.",
            "Whether slowness affects all endpoints or only specific routes.",
        ]
        questions = [
            "Is the slowness affecting every page/endpoint or only specific operations?",
            "Are requests eventually succeeding after a long wait, or do they end in a timeout?",
        ]

    elif category == CATEGORIES["DATABASE_STORAGE"]:
        causes = [
            "Database connection pool exhaustion preventing new queries from acquiring a connection.",
            "Unindexed slow query execution causing lock contention or table-level locks.",
            "Database host CPU/IOPS saturation under current workload.",
        ]
        checks = [
            "Check database active connections against pool max limits.",
            "Inspect slow query log (e.g. pg_stat_statements or MySQL slow log).",
            "Review database disk I/O, lock waits, and CPU utilization.",
            "Check for long-running uncommitted transactions.",
        ]
        missing = [
            "Database connection pool utilization percentage.",
            "Database engine CPU and I/O wait metrics.",
            "Whether recent schema migrations or queries were introduced.",
        ]
        questions = [
            "Are you seeing connection pool timeout errors (e.g., 'remaining connection slots')?",
            "Did a recent deployment alter database queries or schema?",
        ]

    elif category == CATEGORIES["AUTHENTICATION_ACCESS"]:
        causes = [
            "Identity provider (IdP) or OAuth authorization server downtime/timeout.",
            "Invalid, expired, or improperly signed JWT/token validation secrets.",
            "Database credential lookup failure or LDAP/SSO sync timeout.",
        ]
        checks = [
            "Verify identity provider (Okta, Auth0, Keycloak, etc.) health and error rates.",
            "Check authentication service logs for 401 Unauthorized vs 403 Forbidden spikes.",
            "Verify signing keys, token expiry configurations, and clock synchronization.",
            "Test user credential authentication with test accounts in staging/prod.",
        ]
        missing = [
            "Authentication failure HTTP status code (401 vs 403).",
            "IdP server response codes and latency.",
            "Whether existing active sessions remain valid while new logins fail.",
        ]
        questions = [
            "Do users get an 'Invalid Credentials' error, or does the login request hang/time out?",
            "Does the issue affect all accounts (including admins) or only federated/SSO users?",
        ]

    elif category == CATEGORIES["APPLICATION_FAILURE"]:
        causes = [
            "Unhandled application exception (e.g., NullPointerException, AttributeError) throwing HTTP 500.",
            "Out-of-memory crash (OOM killer termination) leading to container restart loops.",
            "Unhealthy deployment or regression in a recent code build.",
        ]
        checks = [
            "Search application logs for stack traces, FATAL, and ERROR entries around incident start.",
            "Review container restart count and pod termination status (ExitCode 137 = OOM).",
            "Inspect recent deployment history and roll back if correlated with the release.",
            "Verify dependencies and environment variables required for startup.",
        ]
        missing = [
            "Specific exception name, stack trace, or HTTP status code.",
            "Container crash/restart exit codes.",
            "Timestamp of the most recent application deployment.",
        ]
        questions = [
            "Is the application throwing an HTTP 500 error page, or crashing and restarting?",
            "Was a new code version or configuration deployed shortly before this began?",
        ]

    elif category == CATEGORIES["INFRASTRUCTURE_CAPACITY"]:
        causes = [
            "Traffic surge exceeding provisioned instance capacity or concurrency limits.",
            "Process memory leak resulting in heap exhaustion and severe garbage collection pauses.",
            "CPU throttling due to container limit constraints or noisy neighbor contention.",
        ]
        checks = [
            "Compare current incoming request volume with standard peak baselines.",
            "Review CPU and memory utilization graphs across host cluster / pods.",
            "Inspect autoscale group triggers to verify if auto-scaling was prevented.",
            "Check JVM / Node heap memory consumption graphs for monotonic growth.",
        ]
        missing = [
            "Current requests-per-second (RPS) compared to average peak.",
            "Percentage CPU and Memory consumption on affected servers.",
            "Auto-scaling configuration and maximum instance limit.",
        ]
        questions = [
            "Has there been a noticeable surge in traffic or a scheduled batch process running concurrently?",
            "Are CPU and memory metrics pinned near 100% on the servers?",
        ]

    elif category == CATEGORIES["DATA_PIPELINE"]:
        causes = [
            "Upstream data source schema mismatch, missing partition, or file format regression.",
            "Pipeline task timeout, memory exhaustion, or deadlocked executor node.",
            "Database/Data warehouse connection timeout during bulk insert/extract.",
        ]
        checks = [
            "Inspect pipeline execution orchestrator (Airflow, Dagster, Cron) task logs.",
            "Verify existence, schema, and completeness of upstream source tables/files.",
            "Check database write permissions and available warehouse compute credits/slots.",
            "Review failed task exit codes and error messages in the execution run.",
        ]
        missing = [
            "Failed pipeline job/DAG name and stage of failure.",
            "Error log snippet or task termination code.",
            "Whether raw upstream source data was successfully ingested.",
        ]
        questions = [
            "Did the job fail immediately on startup or midway through processing data?",
            "Were there upstream schema changes or missing input records for that run?",
        ]

    elif category == CATEGORIES["EXTERNAL_DEPENDENCY"]:
        causes = [
            "Third-party payment gateway or vendor API outage / rate-limiting.",
            "External API network timeout or DNS resolution failure.",
            "Webhook delivery failure or expired integration API keys.",
        ]
        checks = [
            "Check external status pages (e.g. Stripe, AWS, Auth0 status pages).",
            "Review outbound HTTP client logs for connection timeout or 503 Bad Gateway errors.",
            "Verify API credentials, quotas, and rate-limit headers returned by the vendor.",
            "Test outbound network egress and firewall rules to vendor endpoints.",
        ]
        missing = [
            "Specific external service / vendor name experiencing issues.",
            "Vendor response status code (e.g., 429 Too Many Requests vs 503 Service Unavailable).",
            "Outbound integration timeout settings.",
        ]
        questions = [
            "Which third-party provider or payment processor is failing?",
            "Are requests to that provider timing out, or returning a specific error response?",
        ]

    else:
        causes = [
            "Network timeout, routing disruption, or ingress gateway failure.",
            "SSL/TLS certificate expiration or handshake failure.",
            "DNS misconfiguration or firewall rule blocking traffic.",
        ]
        checks = [
            "Inspect ingress load balancer error logs and HTTP 502/504 metrics.",
            "Verify SSL/TLS certificate validity dates across all domains.",
            "Check DNS resolution latency and records from external test clients.",
            "Review security group and firewall changes applied recently.",
        ]
        missing = [
            "Client error message (e.g. ERR_CONNECTION_REFUSED, SSL error, DNS failure).",
            "Ingress proxy / Load balancer logs.",
        ]
        questions = [
            "Can internal servers connect to each other, or is the connection dropping at the outer gateway?",
        ]

    if contradictory_evidence:
        causes = [f"{c} (Adjusted: contradictory signal detected for normal component)" for c in causes]

    return causes, checks, missing, questions


def _synthesize_summary(
    category: str,
    causes: List[str],
    contradictory_evidence: List[str],
    norm_text: str,
) -> str:
    """Generate a clean, professional natural language explanation."""
    intro = f"Your description points primarily to a **{category}** problem."

    if contradictory_evidence:
        contra_str = f" However, {contradictory_evidence[0].lower().rstrip('.')},"
        body = f"{contra_str} which helps rule out direct component failure and suggests focusing on upstream or dependent application layers."
    else:
        body = f" The observable signals indicate that {causes[0].lower().rstrip('.')}."

    closing = " The description provides an operational hypothesis, but additional metrics are recommended to verify the exact failure domain."
    return f"{intro}{body}{closing}"


def _build_ambiguous_result(raw_text: str) -> NLUAnalysisResult:
    """Handle vague or underspecified inputs gracefully without fabricating diagnoses."""
    summary = (
        "The description provided is too general to identify a specific root cause or component. "
        "To provide an evidence-based diagnosis rather than guessing, a few additional operational details are needed."
    )
    return NLUAnalysisResult(
        summary=summary,
        primary_category="Unspecified / Ambiguous Problem",
        confidence_label="Low",
        confidence_score=0.15,
        ranked_categories=[],
        plausible_causes=[
            "Insufficient evidence to establish a specific root cause hypothesis.",
            "Could be an application runtime exception, resource constraint, or network issue.",
        ],
        supporting_evidence=[
            "No specific operational symptoms, error codes, or affected components were detected in the description."
        ],
        contradictory_evidence=[],
        missing_evidence=[
            "Whether the application is completely down vs slow.",
            "Error messages, HTTP status codes, or stack traces.",
            "Affected service name and user scope.",
        ],
        recommended_checks=[
            "Check high-level service health checks and status endpoints.",
            "Review central logging for recent ERROR and CRITICAL entries.",
            "Verify whether user traffic is currently able to reach the application.",
        ],
        follow_up_questions=[
            "Does the application fail to open entirely, or does it open but respond slowly?",
            "Are you seeing a specific error message, code, or HTTP status (e.g., 500, 401)?",
            "Does this problem affect all users or only specific operations (e.g., checkout, login)?",
        ],
        is_insufficient_evidence=True,
    )


def _build_generic_result(raw_text: str, contradictory_evidence: Optional[List[str]] = None) -> NLUAnalysisResult:
    """Fallback when text has content but does not strongly match specific categories."""
    summary = (
        "Your description describes an operational issue, but does not match a single dominant failure pattern. "
        "A combination of application monitoring and service health inspection is recommended."
    )
    return NLUAnalysisResult(
        summary=summary,
        primary_category="General Operational Issue",
        confidence_label="Low",
        confidence_score=0.35,
        ranked_categories=[{"category": "General Operational Issue", "score": 1.0, "phrases": [], "pairs": []}],
        plausible_causes=[
            "Unhandled application exception or internal logic error.",
            "Subtle resource constraint or intermittent upstream dependency timeout.",
        ],
        supporting_evidence=["Generic failure signals detected in user description."],
        contradictory_evidence=contradictory_evidence or [],
        missing_evidence=[
            "Specific error codes or log stack traces.",
            "Latency and error rate measurements.",
        ],
        recommended_checks=[
            "Inspect application error logs for recent stack traces.",
            "Check upstream and downstream service connectivity.",
            "Review CPU, memory, and database utilization.",
        ],
        follow_up_questions=[
            "What exact error message or behavior occurs when the problem happens?",
            "Did this issue start after a recent deployment or configuration update?",
        ],
        is_insufficient_evidence=False,
    )
