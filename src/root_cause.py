"""
root_cause.py — Rule-based root-cause analysis engine for ExecutionOps.

Each rule is a function that examines incident signals and returns
a confidence score if the pattern matches.

Disclaimer: These are heuristic hypotheses, not verified diagnoses.
"""

from __future__ import annotations

import logging
from typing import Callable, List, Optional, Tuple

from src.models import RootCauseResult
from src.nlu import analyze_natural_language

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Thresholds (configurable)
# ---------------------------------------------------------------------------

HIGH_ERROR_RATE      = 10.0    # %
HIGH_LATENCY_MS      = 1000.0  # ms
VERY_HIGH_LATENCY_MS = 3000.0  # ms
HIGH_MEMORY_KEYWORDS = ["memory", "oom", "heap", "leak", "out of memory"]
DB_KEYWORDS          = ["database", "db", "connection pool", "sql", "postgres", "mysql", "mongo"]
AUTH_KEYWORDS        = ["auth", "login", "token", "credential", "oauth", "sso", "identity"]
PIPELINE_KEYWORDS    = ["pipeline", "etl", "batch", "scheduled", "cron", "job", "workflow"]
CAPACITY_KEYWORDS    = ["traffic", "load", "requests", "throughput", "scale", "capacity"]
HTTP500_KEYWORDS     = ["500", "server error", "exception", "traceback", "error"]

# ---------------------------------------------------------------------------
# Signal extraction helpers
# ---------------------------------------------------------------------------

def _text_contains(text: str, keywords: List[str]) -> bool:
    text_lower = text.lower()
    return any(kw in text_lower for kw in keywords)


def _confidence_label(score: float) -> str:
    if score >= 0.70:
        return "High"
    if score >= 0.40:
        return "Medium"
    return "Low"


# ---------------------------------------------------------------------------
# Rule definitions
# ---------------------------------------------------------------------------

# Each rule: (name, rule_fn)
# rule_fn(incident_dict) -> Optional[Tuple[cause, signals, confidence]]

RuleFn = Callable[[dict], Optional[Tuple[str, List[str], float]]]
_RULES: List[Tuple[str, RuleFn]] = []


def _rule(fn: RuleFn) -> RuleFn:
    """Decorator to register a rule."""
    _RULES.append((fn.__name__, fn))
    return fn


@_rule
def rule_database_bottleneck(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """High latency + DB-related signals → database bottleneck hypothesis."""
    text = f"{inc.get('title','')} {inc.get('description','')} {inc.get('root_cause','')}".lower()
    signals: List[str] = []
    score = 0.0

    if inc.get("avg_latency_ms", 0) >= HIGH_LATENCY_MS:
        signals.append(f"Elevated latency: {inc['avg_latency_ms']:.0f} ms (threshold {HIGH_LATENCY_MS:.0f} ms)")
        score += 0.35
    if inc.get("avg_latency_ms", 0) >= VERY_HIGH_LATENCY_MS:
        score += 0.15
    if _text_contains(text, DB_KEYWORDS):
        signals.append("Incident text references database / connection pool")
        score += 0.40

    if score >= 0.35:
        return ("Database bottleneck — possible slow queries, connection pool exhaustion, or lock contention", signals, min(score, 0.95))
    return None


@_rule
def rule_http_500_spike(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """High error rate + HTTP 500 signals → application exception hypothesis."""
    text = f"{inc.get('title','')} {inc.get('description','')}".lower()
    signals: List[str] = []
    score = 0.0

    if inc.get("error_rate", 0) >= HIGH_ERROR_RATE:
        signals.append(f"High error rate: {inc['error_rate']:.1f}% (threshold {HIGH_ERROR_RATE}%)")
        score += 0.40
    if _text_contains(text, HTTP500_KEYWORDS):
        signals.append("Incident text references HTTP 500 / server errors / exceptions")
        score += 0.30

    if score >= 0.40:
        return ("Application exception or dependency failure — possible code bug, unhandled exception, or downstream service failure", signals, min(score, 0.95))
    return None


@_rule
def rule_memory_pressure(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """Memory-related keywords → memory pressure / leak hypothesis."""
    text = f"{inc.get('title','')} {inc.get('description','')} {inc.get('root_cause','')}".lower()
    signals: List[str] = []
    score = 0.0

    if _text_contains(text, HIGH_MEMORY_KEYWORDS):
        signals.append("Incident text references memory utilization, OOM, or heap pressure")
        score += 0.60

    if inc.get("avg_latency_ms", 0) >= HIGH_LATENCY_MS:
        signals.append(f"Elevated latency ({inc['avg_latency_ms']:.0f} ms) may indicate GC pressure")
        score += 0.15

    if score >= 0.50:
        return ("Memory pressure or memory leak — possible unbounded memory growth, missing release, or undersized heap", signals, min(score, 0.90))
    return None


@_rule
def rule_authentication_failure(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """Auth-related keywords + high error rate → identity/auth hypothesis."""
    text = f"{inc.get('title','')} {inc.get('description','')} {inc.get('root_cause','')}".lower()
    signals: List[str] = []
    score = 0.0

    if _text_contains(text, AUTH_KEYWORDS):
        signals.append("Incident text references authentication, tokens, or identity provider")
        score += 0.55
    if inc.get("error_rate", 0) >= 5.0:
        signals.append(f"Error rate {inc['error_rate']:.1f}% consistent with auth failure pattern")
        score += 0.25

    if score >= 0.55:
        return ("Authentication / identity provider failure — possible IdP outage, expired certificates, or misconfigured credentials", signals, min(score, 0.90))
    return None


@_rule
def rule_pipeline_failure(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """Pipeline-related keywords → job execution / upstream data hypothesis."""
    text = f"{inc.get('title','')} {inc.get('description','')} {inc.get('root_cause','')}".lower()
    signals: List[str] = []
    score = 0.0

    if _text_contains(text, PIPELINE_KEYWORDS):
        signals.append("Incident text references scheduled pipeline, batch job, or ETL workflow")
        score += 0.65

    if score >= 0.50:
        return ("Scheduled job / pipeline failure — possible upstream data unavailability, executor failure, or dependency timeout", signals, min(score, 0.90))
    return None


@_rule
def rule_capacity_constraint(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """High users + high latency + capacity keywords → scaling hypothesis."""
    text = f"{inc.get('title','')} {inc.get('description','')}".lower()
    signals: List[str] = []
    score = 0.0

    if inc.get("affected_users", 0) >= 5000:
        signals.append(f"Large user impact: {inc['affected_users']:,} affected users")
        score += 0.25
    if inc.get("avg_latency_ms", 0) >= HIGH_LATENCY_MS:
        signals.append(f"Elevated latency: {inc['avg_latency_ms']:.0f} ms")
        score += 0.25
    if _text_contains(text, CAPACITY_KEYWORDS):
        signals.append("Incident text references traffic load, throughput, or scaling")
        score += 0.30

    if score >= 0.50:
        return ("Capacity constraint — possible insufficient compute resources, missing auto-scaling, or traffic spike", signals, min(score, 0.90))
    return None


@_rule
def rule_generic_high_error(inc: dict) -> Optional[Tuple[str, List[str], float]]:
    """Fallback rule for any high error rate without a more specific match."""
    signals: List[str] = []
    score = 0.0

    if inc.get("error_rate", 0) >= HIGH_ERROR_RATE:
        signals.append(f"Error rate {inc['error_rate']:.1f}% above normal threshold")
        score += 0.30

    if score >= 0.30:
        return ("Elevated error rate — possible dependency failure, configuration change, or deployment issue", signals, score)
    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def analyze_root_cause(incident_dict: dict) -> RootCauseResult:
    """
    Run diagnostic rules against an incident and return the result.
    Synthesizes rule matches with natural language understanding to extract
    supporting, contradictory, and missing evidence.

    The disclaimer is always included to clarify the hypothetical nature
    of rule-based diagnosis.
    """
    best: Optional[Tuple[str, List[str], float]] = None

    for rule_name, rule_fn in _RULES:
        try:
            result = rule_fn(incident_dict)
            if result is not None:
                _, _, confidence = result
                if best is None or confidence > best[2]:
                    best = result
        except Exception as exc:
            logger.warning("Rule %s raised an exception: %s", rule_name, exc)

    # Run NLU layer for rich evidence extraction
    desc = incident_dict.get("description", "")
    title = incident_dict.get("title", "")
    nlu_result = analyze_natural_language(desc, title)

    if best is None:
        if not nlu_result.is_insufficient_evidence and nlu_result.plausible_causes:
            return RootCauseResult(
                suspected_cause=nlu_result.plausible_causes[0],
                signals=nlu_result.supporting_evidence or ["Identified via natural language pattern matching"],
                confidence=round(nlu_result.confidence_score, 2),
                confidence_label=nlu_result.confidence_label,
                supporting_evidence=nlu_result.supporting_evidence,
                contradictory_evidence=nlu_result.contradictory_evidence,
                missing_evidence=nlu_result.missing_evidence,
                follow_up_questions=nlu_result.follow_up_questions,
            )

        return RootCauseResult(
            suspected_cause="Insufficient signals for automatic diagnosis",
            signals=["No rules matched the available incident data"],
            confidence=0.0,
            confidence_label="Low",
            supporting_evidence=[],
            contradictory_evidence=[],
            missing_evidence=nlu_result.missing_evidence or ["Error logs, metrics, or detailed symptom description."],
            follow_up_questions=nlu_result.follow_up_questions,
        )

    cause, signals, confidence = best
    combined_signals = list(signals)
    for ev in nlu_result.supporting_evidence:
        if ev not in combined_signals:
            combined_signals.append(ev)

    return RootCauseResult(
        suspected_cause=cause,
        signals=combined_signals,
        confidence=round(confidence, 2),
        confidence_label=_confidence_label(confidence),
        supporting_evidence=nlu_result.supporting_evidence,
        contradictory_evidence=nlu_result.contradictory_evidence,
        missing_evidence=nlu_result.missing_evidence,
        follow_up_questions=nlu_result.follow_up_questions,
    )


def get_all_rule_names() -> List[str]:
    """Return the list of registered rule names."""
    return [name for name, _ in _RULES]
