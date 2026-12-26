"""Regression tests derived from the 168-item ExecutionOps NLU evaluation dataset."""

import json
from pathlib import Path

import pytest

from src.knowledge_base import KnowledgeBase
from src.nlu import CATEGORIES, analyze_natural_language

ROOT = Path(__file__).resolve().parent.parent
EVAL_PATH = ROOT / "data" / "eval_incidents.json"


def test_eval_dataset_size_and_balance():
    dataset = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    assert 100 <= len(dataset) <= 200
    categories = {row["category"] for row in dataset if not row["is_vague"]}
    assert categories == set(CATEGORIES.values())


# 14 regression tests covering real failures found in the baseline evaluation
REGRESSION_CASES = [
    ("EVAL-007", "Throughput remained flat while tail latency tripled across the GraphQL resolver layer.", "Performance and Latency"),
    ("EVAL-014", "Reverse proxy TTFB degraded from 90ms to 3100ms following a TLS cipher reconfiguration.", "Performance and Latency"),
    ("EVAL-025", "PgBouncer reached max client connection limit and rejects new transactions.", "Database and Storage"),
    ("EVAL-043", "SAML assertion clock skew of 7 minutes breaks federated Okta sign-in across EU tenants.", "Authentication and Access Control"),
    ("EVAL-044", "RBAC policy sync stalled leaving newly promoted approvers locked out of restricted endpoints.", "Authentication and Access Control"),
    ("EVAL-061", "KeyError traceback in the Python pricing handler breaks cart total calculation for discount codes.", "Application Failure and Exceptions"),
    ("EVAL-074", "CPU utilization pinned at 98% across all production worker nodes during flash sale traffic.", "Infrastructure and Capacity Constraints"),
    ("EVAL-075", "Disk space reached 97% on /var/log causing container runtime to evict pods.", "Infrastructure and Capacity Constraints"),
    ("EVAL-092", "Airflow DAG billing_reconcile missed its SLA because the cron trigger never fired.", "Data Pipeline and Scheduled Jobs"),
    ("EVAL-094", "Data ingestion workflow stopped processing Kafka consumer offsets four hours ago.", "Data Pipeline and Scheduled Jobs"),
    ("EVAL-110", "Stripe webhook delivery failed continuously due to upstream external API outage.", "External Dependency and Integrations"),
    ("EVAL-117", "Circuit breaker opened on the external fraud-scoring vendor after consecutive 503 responses.", "External Dependency and Integrations"),
    ("EVAL-128", "Heavy packet loss and network timeouts between US-East and EU-West availability zones.", "Network and Connectivity"),
    ("EVAL-130", "SSL/TLS certificate expired on api.example.com breaking HTTPS connectivity for clients.", "Network and Connectivity"),
]


@pytest.mark.parametrize("eval_id,text,expected", REGRESSION_CASES)
def test_nlu_regression_fixes(eval_id, text, expected):
    res = analyze_natural_language(text)
    assert not res.is_insufficient_evidence, f"{eval_id} unexpectedly marked ambiguous"
    assert res.primary_category == expected, f"{eval_id}: got {res.primary_category}, expected {expected}"


@pytest.mark.parametrize("text", [
    "System is acting weird today.",
    "Please check prod.",
    "Users complained about an issue.",
    "Help, urgent problem!",
    "Customer saw an error.",
    "Can someone look into this?",
])
def test_vague_input_regression(text):
    res = analyze_natural_language(text)
    assert res.is_insufficient_evidence is True
    assert len(res.follow_up_questions) >= 2


def test_knowledge_base_semantic_and_keyword_fallback():
    kb = KnowledgeBase()
    sem = kb.search("PgBouncer connection pool saturation", top_k=2)
    assert sem and sem[0].retrieval_mode == "semantic_tfidf"
    assert sem[0].doc_id in {"RB-001", "HIST-101"}

    kw = kb.search("PgBouncer connection pool saturation", top_k=2, force_keyword=True)
    assert kw and kw[0].retrieval_mode == "keyword_fallback"

    eval_metrics = kb.evaluate_retrieval(top_k=3)
    assert eval_metrics["semantic_tfidf"]["hit_at_3"] >= 0.8
    assert eval_metrics["keyword_fallback"]["hit_at_3"] >= 0.8
