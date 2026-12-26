"""
evaluate_nlu.py — Reproducible evaluation benchmark for ExecutionOps NLU.

Compares three local approaches on the 168-item labelled incident dataset
(data/eval_incidents.json):
  1. Keyword Baseline     — naive single-keyword counting
  2. Deterministic NLU    — ExecutionOps layered engine (src/nlu.py)
  3. TF-IDF Classifier    — 5-fold stratified CV logistic regression (local ML baseline)

Publishes real measured metrics to data/eval_results.json and prints summary.
Never fabricates scores.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedKFold

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.knowledge_base import KnowledgeBase
from src.nlu import CATEGORIES, analyze_natural_language

EVAL_PATH = ROOT / "data" / "eval_incidents.json"
OUT_PATH = ROOT / "data" / "eval_results.json"

ALL_CATEGORIES = list(CATEGORIES.values())

NAIVE_KEYWORDS: Dict[str, List[str]] = {
    "Performance and Latency": ["slow", "latency", "timeout", "delay", "load", "sluggish"],
    "Database and Storage": ["database", "db", "sql", "postgres", "mysql", "deadlock", "query"],
    "Authentication and Access Control": ["login", "auth", "401", "403", "token", "sso", "credentials"],
    "Application Failure and Exceptions": ["500", "crash", "exception", "error", "traceback", "failed"],
    "Infrastructure and Capacity Constraints": ["cpu", "memory", "oom", "disk", "capacity", "heap"],
    "Data Pipeline and Scheduled Jobs": ["etl", "pipeline", "cron", "dag", "batch", "job"],
    "External Dependency and Integrations": ["third-party", "vendor", "webhook", "stripe", "razorpay", "api"],
    "Network and Connectivity": ["dns", "tls", "ssl", "network", "packet", "firewall", "vpc"],
}


def naive_keyword_predict(text: str) -> str:
    low = text.lower()
    scores = {cat: sum(1 for kw in kws if kw in low) for cat, kws in NAIVE_KEYWORDS.items()}
    best_cat, best_score = max(scores.items(), key=lambda x: x[1])
    return best_cat if best_score > 0 else "Insufficient Evidence"


def _summarize_metrics(y_true: List[str], y_pred: List[str], latencies_ms: List[float]) -> dict:
    acc = accuracy_score(y_true, y_pred)
    macro_f1 = f1_score(y_true, y_pred, labels=ALL_CATEGORIES, average="macro", zero_division=0)
    prec, rec, f1, sup = precision_recall_fscore_support(
        y_true, y_pred, labels=ALL_CATEGORIES, zero_division=0
    )
    per_cat = {}
    for idx, cat in enumerate(ALL_CATEGORIES):
        per_cat[cat] = {
            "precision": round(float(prec[idx]), 4),
            "recall": round(float(rec[idx]), 4),
            "f1": round(float(f1[idx]), 4),
            "support": int(sup[idx]),
        }

    confusion: Dict[str, Dict[str, int]] = defaultdict(lambda: Counter())
    for t, p in zip(y_true, y_pred):
        confusion[t][p] += 1

    return {
        "accuracy": round(float(acc), 4),
        "macro_f1": round(float(macro_f1), 4),
        "per_category": per_cat,
        "confusion_matrix": {k: dict(v) for k, v in confusion.items()},
        "latency_ms": {
            "mean": round(float(np.mean(latencies_ms)), 3),
            "p50": round(float(np.percentile(latencies_ms, 50)), 3),
            "p95": round(float(np.percentile(latencies_ms, 95)), 3),
        },
    }


def run_evaluation() -> dict:
    dataset = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    non_vague = [row for row in dataset if not row["is_vague"]]
    vague_items = [row for row in dataset if row["is_vague"]]
    neg_items = [row for row in dataset if row["has_negation"]]

    y_true = [r["category"] for r in non_vague]

    # 1. Naive keyword baseline
    kw_preds: List[str] = []
    kw_lat: List[float] = []
    for r in non_vague:
        t0 = time.perf_counter()
        kw_preds.append(naive_keyword_predict(r["text"]))
        kw_lat.append((time.perf_counter() - t0) * 1000)

    # 2. ExecutionOps Deterministic NLU
    nlu_preds: List[str] = []
    nlu_lat: List[float] = []
    failures: List[dict] = []
    for r in non_vague:
        t0 = time.perf_counter()
        res = analyze_natural_language(r["text"])
        elapsed = (time.perf_counter() - t0) * 1000
        nlu_lat.append(elapsed)
        pred = "Insufficient Evidence" if res.is_insufficient_evidence else res.primary_category
        nlu_preds.append(pred)
        if pred != r["category"]:
            failures.append(
                {
                    "id": r["id"],
                    "difficulty": r["difficulty"],
                    "expected": r["category"],
                    "predicted": pred,
                    "confidence": round(float(res.confidence_score), 3),
                    "text": r["text"],
                }
            )

    # Vague-input detection check
    vague_detected = 0
    vague_missed: List[dict] = []
    for r in vague_items:
        res = analyze_natural_language(r["text"])
        if res.is_insufficient_evidence:
            vague_detected += 1
        else:
            vague_missed.append(
                {
                    "id": r["id"],
                    "expected": "Insufficient Evidence",
                    "predicted": res.primary_category,
                    "confidence": round(float(res.confidence_score), 3),
                    "text": r["text"],
                }
            )

    # Negation/contradiction handling check
    neg_correct = 0
    neg_with_contra = 0
    for r in neg_items:
        res = analyze_natural_language(r["text"])
        if not res.is_insufficient_evidence and res.primary_category == r["category"]:
            neg_correct += 1
        if res.contradictory_evidence:
            neg_with_contra += 1

    # 3. 5-fold CV TF-IDF + LogisticRegression baseline (strictly non-vague)
    texts = [r["text"] for r in non_vague]
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    tfidf_preds = [""] * len(non_vague)
    tfidf_lat: List[float] = []
    for train_idx, test_idx in skf.split(texts, y_true):
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
        X_train = vec.fit_transform([texts[i] for i in train_idx])
        clf = LogisticRegression(max_iter=1000, C=2.0)
        clf.fit(X_train, [y_true[i] for i in train_idx])
        for i in test_idx:
            t0 = time.perf_counter()
            x_one = vec.transform([texts[i]])
            tfidf_preds[i] = str(clf.predict(x_one)[0])
            tfidf_lat.append((time.perf_counter() - t0) * 1000)

    # 4. Knowledge base retrieval evaluation
    kb_eval = KnowledgeBase().evaluate_retrieval(top_k=3)

    results = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_summary": {
            "total_samples": len(dataset),
            "categorized_samples": len(non_vague),
            "negation_samples": len(neg_items),
            "vague_samples": len(vague_items),
            "categories": len(ALL_CATEGORIES),
        },
        "models": {
            "naive_keyword_baseline": _summarize_metrics(y_true, kw_preds, kw_lat),
            "deterministic_nlu": _summarize_metrics(y_true, nlu_preds, nlu_lat),
            "tfidf_logreg_5fold_cv": _summarize_metrics(y_true, tfidf_preds, tfidf_lat),
        },
        "vague_input_detection": {
            "detected": vague_detected,
            "total": len(vague_items),
            "rate": round(vague_detected / len(vague_items), 4) if vague_items else 0.0,
            "missed_cases": vague_missed,
        },
        "negation_handling": {
            "category_correct": neg_correct,
            "contradiction_flagged": neg_with_contra,
            "total": len(neg_items),
            "accuracy": round(neg_correct / len(neg_items), 4) if neg_items else 0.0,
            "contradiction_rate": round(neg_with_contra / len(neg_items), 4) if neg_items else 0.0,
        },
        "knowledge_base_retrieval": kb_eval,
        "failure_count": len(failures),
        "failure_cases": failures,
    }

    OUT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    report = run_evaluation()
    print(json.dumps({
        "dataset": report["dataset_summary"],
        "keyword_baseline": {
            "accuracy": report["models"]["naive_keyword_baseline"]["accuracy"],
            "macro_f1": report["models"]["naive_keyword_baseline"]["macro_f1"],
            "mean_ms": report["models"]["naive_keyword_baseline"]["latency_ms"]["mean"],
        },
        "deterministic_nlu": {
            "accuracy": report["models"]["deterministic_nlu"]["accuracy"],
            "macro_f1": report["models"]["deterministic_nlu"]["macro_f1"],
            "mean_ms": report["models"]["deterministic_nlu"]["latency_ms"]["mean"],
        },
        "tfidf_logreg_5fold_cv": {
            "accuracy": report["models"]["tfidf_logreg_5fold_cv"]["accuracy"],
            "macro_f1": report["models"]["tfidf_logreg_5fold_cv"]["macro_f1"],
            "mean_ms": report["models"]["tfidf_logreg_5fold_cv"]["latency_ms"]["mean"],
        },
        "vague_detection": report["vague_input_detection"]["rate"],
        "negation": {
            "accuracy": report["negation_handling"]["accuracy"],
            "contradiction_rate": report["negation_handling"]["contradiction_rate"],
        },
        "kb_retrieval": report["knowledge_base_retrieval"],
        "failure_count": report["failure_count"],
    }, indent=2))
