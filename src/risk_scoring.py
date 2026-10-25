"""
risk_scoring.py — Transparent, weighted risk-scoring engine for ExecutionOps.

Formula
-------
risk_score = (
    w_severity      * severity_score(severity)          +
    w_error_rate    * normalize(error_rate, 0, 100)     +
    w_latency       * normalize(latency_ratio, 0, 10)   +
    w_users         * normalize(affected_users, 0, MAX_USERS) +
    w_impact        * normalize(business_impact, 0, MAX_IMPACT)
)

All weights sum to 1.0.  The result is clipped to [0, 100].

Risk classification
-------------------
80–100  Critical
60–79   High
35–59   Medium
0–34    Low
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.models import RiskScoreResult, RiskLevel, Severity

# ---------------------------------------------------------------------------
# Configuration — all configurable, weights must sum to 1.0
# ---------------------------------------------------------------------------

SEVERITY_WEIGHTS: Dict[str, float] = {
    Severity.CRITICAL.value: 100.0,
    Severity.HIGH.value:      75.0,
    Severity.MEDIUM.value:    50.0,
    Severity.LOW.value:       25.0,
}

SCORING_WEIGHTS: Dict[str, float] = {
    "severity":        0.35,
    "error_rate":      0.20,
    "latency":         0.15,
    "affected_users":  0.15,
    "business_impact": 0.15,
}

# Expected baseline latency in ms (anything above this contributes to score)
BASELINE_LATENCY_MS: float = 200.0

# Normalization ceilings
MAX_USERS: int = 100_000
MAX_IMPACT: float = 1_000_000.0
MAX_ERROR_RATE: float = 100.0
MAX_LATENCY_RATIO: float = 10.0  # 10× baseline = full score


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def _normalize(value: float, lo: float, hi: float) -> float:
    """Map value to [0, 100], clamping outside range."""
    if hi == lo:
        return 0.0
    return _clamp((value - lo) / (hi - lo) * 100.0, 0.0, 100.0)


def _classify_score(score: float) -> str:
    if score >= 80:
        return RiskLevel.CRITICAL.value
    if score >= 60:
        return RiskLevel.HIGH.value
    if score >= 35:
        return RiskLevel.MEDIUM.value
    return RiskLevel.LOW.value


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def calculate_risk_score(
    severity: Optional[str] = "Medium",
    error_rate: Optional[float] = None,
    avg_latency_ms: Optional[float] = None,
    affected_users: Optional[int] = None,
    business_impact: Optional[float] = None,
    *,
    scoring_weights: Dict[str, float] = SCORING_WEIGHTS,
    severity_weights: Dict[str, float] = SEVERITY_WEIGHTS,
    baseline_latency_ms: float = BASELINE_LATENCY_MS,
) -> RiskScoreResult:
    """
    Calculate a transparent risk score from 0–100.

    Supports optional measurements. When operational metrics are missing,
    the engine does NOT invent numbers; it explicitly marks the score as
    provisional, excludes the missing metrics, and normalizes the weights of
    the remaining available metrics so they continue to sum to 1.0 (100%).

    Parameters
    ----------
    severity          : Incident severity string (Critical/High/Medium/Low)
    error_rate        : HTTP error rate as a percentage (0–100), or None if unknown
    avg_latency_ms    : Average response latency in milliseconds, or None if unknown
    affected_users    : Count of users affected, or None if unknown
    business_impact   : Estimated business impact in USD, or None if unknown
    scoring_weights   : Dict of component weights (must sum to 1.0)
    severity_weights  : Dict mapping severity label to 0–100 raw score
    baseline_latency_ms: Expected normal latency; ratio used for scoring

    Returns
    -------
    RiskScoreResult with total score, level, per-component scores, explanation,
    and transparency metadata (missing_factors, is_provisional, factor_weights_used).
    """
    assert abs(sum(scoring_weights.values()) - 1.0) < 1e-6, \
        "scoring_weights must sum to 1.0"

    # Identify available vs missing factors
    missing_factors: list[str] = []
    active_keys: list[str] = ["severity"]
    sev_val = severity if severity in severity_weights else "Medium"
    severity_score = severity_weights.get(sev_val, 50.0)

    # Error rate
    if error_rate is not None:
        error_rate_score = _normalize(float(error_rate), 0.0, MAX_ERROR_RATE)
        active_keys.append("error_rate")
    else:
        error_rate_score = 0.0
        missing_factors.append("Error Rate")

    # Latency
    if avg_latency_ms is not None:
        lat = float(avg_latency_ms)
        latency_ratio = lat / baseline_latency_ms if baseline_latency_ms > 0 else 0.0
        latency_score = _normalize(latency_ratio, 0.0, MAX_LATENCY_RATIO)
        active_keys.append("latency")
    else:
        latency_ratio = 0.0
        latency_score = 0.0
        missing_factors.append("Average Latency")

    # Affected users
    if affected_users is not None:
        users_score = _normalize(float(affected_users), 0.0, float(MAX_USERS))
        active_keys.append("affected_users")
    else:
        users_score = 0.0
        missing_factors.append("Affected Users")

    # Business impact
    if business_impact is not None:
        impact_score = _normalize(float(business_impact), 0.0, MAX_IMPACT)
        active_keys.append("business_impact")
    else:
        impact_score = 0.0
        missing_factors.append("Business Impact")

    # Weight redistribution across active factors
    base_active_weight = sum(scoring_weights[k] for k in active_keys)
    factor_weights_used: Dict[str, float] = {}
    for k in active_keys:
        factor_weights_used[k] = scoring_weights[k] / base_active_weight

    # Weighted calculation
    total = sum(
        factor_weights_used[k] * {
            "severity": severity_score,
            "error_rate": error_rate_score,
            "latency": latency_score,
            "affected_users": users_score,
            "business_impact": impact_score,
        }[k]
        for k in active_keys
    )
    total = _clamp(total)
    risk_level = _classify_score(total)
    is_provisional = len(missing_factors) > 0

    # Build human-readable breakdown
    explanation_parts = [
        f"Severity ({sev_val}): {severity_score:.0f}/100 "
        f"(active weight {factor_weights_used.get('severity', 0.0)*100:.1f}%)"
    ]
    if "error_rate" in active_keys:
        explanation_parts.append(
            f"Error rate ({error_rate:.1f}%): {error_rate_score:.1f}/100 "
            f"(active weight {factor_weights_used['error_rate']*100:.1f}%)"
        )
    if "latency" in active_keys:
        explanation_parts.append(
            f"Latency ({avg_latency_ms:.0f} ms, {latency_ratio:.1f}× baseline): "
            f"{latency_score:.1f}/100 (active weight {factor_weights_used['latency']*100:.1f}%)"
        )
    if "affected_users" in active_keys:
        explanation_parts.append(
            f"Affected users ({affected_users:,}): {users_score:.1f}/100 "
            f"(active weight {factor_weights_used['affected_users']*100:.1f}%)"
        )
    if "business_impact" in active_keys:
        explanation_parts.append(
            f"Business impact (${business_impact:,.0f}): {impact_score:.1f}/100 "
            f"(active weight {factor_weights_used['business_impact']*100:.1f}%)"
        )

    if is_provisional:
        explanation_parts.append(
            f"PROVISIONAL SCORE: Excluded {len(missing_factors)} unmeasured factor(s): {', '.join(missing_factors)}. "
            f"Available weights were normalized to 100% without fabricating missing values."
        )

    explanation = " | ".join(explanation_parts)

    return RiskScoreResult(
        total_score=round(total, 2),
        risk_level=risk_level,
        severity_score=round(severity_score, 2),
        error_rate_score=round(error_rate_score, 2),
        latency_score=round(latency_score, 2),
        affected_users_score=round(users_score, 2),
        business_impact_score=round(impact_score, 2),
        explanation=explanation,
        is_provisional=is_provisional,
        missing_factors=missing_factors,
        factor_weights_used={k: round(v, 4) for k, v in factor_weights_used.items()},
    )


def score_incident(incident_dict: dict) -> RiskScoreResult:
    """
    Convenience wrapper that accepts an incident dictionary.
    Handles None or missing keys gracefully without fabricating values.
    """
    err = incident_dict.get("error_rate")
    lat = incident_dict.get("avg_latency_ms")
    usr = incident_dict.get("affected_users")
    imp = incident_dict.get("business_impact")
    sev = incident_dict.get("severity", "Medium")

    return calculate_risk_score(
        severity=sev,
        error_rate=float(err) if err is not None else None,
        avg_latency_ms=float(lat) if lat is not None else None,
        affected_users=int(usr) if usr is not None else None,
        business_impact=float(imp) if imp is not None else None,
    )
