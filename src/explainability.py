"""
explainability.py — Structured explainable incident intelligence builder.

Combines NLU output, risk-score breakdown, and root-cause hypotheses into a
single recruiter- and SRE-readable explanation object. Never presents heuristic
hypotheses as confirmed root causes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.models import NLUAnalysisResult, RiskScoreResult, RootCauseResult
from src.nlu import analyze_natural_language
from src.recommendations import generate_recommendations
from src.risk_scoring import SCORING_WEIGHTS, calculate_risk_score
from src.root_cause import analyze_root_cause, _RULES


@dataclass
class ExplanationReport:
    """Transparent explanation of how ExecutionOps reached an incident assessment."""

    primary_category: str
    classification_rationale: str
    confidence_score: float
    confidence_label: str
    uncertainty_notes: List[str]
    supporting_evidence: List[str]
    contradictory_evidence: List[str]
    missing_information: List[str]
    risk_score_total: float
    risk_level: str
    is_provisional_risk: bool
    risk_factor_contributions: List[Dict[str, object]]
    top_hypothesis: str
    hypothesis_disclaimer: str
    rejected_alternatives: List[Dict[str, str]]
    recommended_next_actions: List[str]
    follow_up_questions: List[str]
    is_insufficient_evidence: bool = False


def build_explanation_report(
    description: str,
    title: str = "",
    severity: str = "Medium",
    error_rate: Optional[float] = None,
    avg_latency_ms: Optional[float] = None,
    affected_users: Optional[int] = None,
    business_impact: Optional[float] = None,
    nlu_result: Optional[NLUAnalysisResult] = None,
    risk_result: Optional[RiskScoreResult] = None,
    rca_result: Optional[RootCauseResult] = None,
) -> ExplanationReport:
    """Generate a full explainability report for an incident."""
    combined_text = f"{title}. {description}".strip(" .") if title else description.strip()
    nlu = nlu_result or analyze_natural_language(combined_text)

    risk = risk_result or calculate_risk_score(
        severity=severity,
        error_rate=error_rate,
        avg_latency_ms=avg_latency_ms,
        affected_users=affected_users,
        business_impact=business_impact,
    )

    inc_dict = {
        "title": title or (description[:80] if description else "Incident"),
        "description": description,
        "severity": severity,
        "error_rate": error_rate if error_rate is not None else 0.0,
        "avg_latency_ms": avg_latency_ms if avg_latency_ms is not None else 0.0,
        "affected_users": affected_users if affected_users is not None else 0,
        "business_impact": business_impact if business_impact is not None else 0.0,
        "root_cause": "",
    }
    rca = rca_result or analyze_root_cause(inc_dict)

    # Exact weighted risk-factor contribution breakdown
    factor_raw = {
        "severity": risk.severity_score,
        "error_rate": risk.error_rate_score,
        "latency": risk.latency_score,
        "affected_users": risk.affected_users_score,
        "business_impact": risk.business_impact_score,
    }
    weights_used = risk.factor_weights_used or SCORING_WEIGHTS
    missing_label_map = {
        "severity": "Severity",
        "error_rate": "Error Rate",
        "latency": "Average Latency",
        "affected_users": "Affected Users",
        "business_impact": "Business Impact",
    }
    missing_set = {m.lower() for m in risk.missing_factors}
    contributions: List[Dict[str, object]] = []
    for key, base_weight in SCORING_WEIGHTS.items():
        label = missing_label_map[key]
        missing = (key in missing_set) or (label.lower() in missing_set)
        eff_weight = 0.0 if missing else float(weights_used.get(key, base_weight))
        raw_score = 0.0 if missing else float(factor_raw.get(key, 0.0))
        contributions.append(
            {
                "factor": label,
                "included": not missing,
                "base_weight": round(base_weight, 4),
                "effective_weight": round(eff_weight, 4),
                "raw_score": round(raw_score, 2) if not missing else None,
                "weighted_contribution": round(eff_weight * raw_score, 2) if not missing else 0.0,
            }
        )

    # Evaluate non-winning root-cause rules to explain why alternatives were rejected
    rejected: List[Dict[str, str]] = []
    winning_cause_lower = rca.suspected_cause.lower()
    for rule_name, rule_fn in _RULES:
        match = rule_fn(inc_dict)
        if match is None:
            rejected.append(
                {
                    "candidate": rule_name.replace("rule_", "").replace("_", " ").title(),
                    "reason": "Rule threshold not met — insufficient matching text keywords or telemetry signals.",
                }
            )
        else:
            cand_cause, _cand_signals, cand_conf = match
            if cand_cause.lower() != winning_cause_lower:
                rejected.append(
                    {
                        "candidate": rule_name.replace("rule_", "").replace("_", " ").title(),
                        "reason": (
                            f"Lower heuristic score ({cand_conf:.2f}) than top hypothesis "
                            f"({rca.confidence:.2f}); retained as secondary check only."
                        ),
                    }
                )

    # Build explicit classification rationale
    if nlu.is_insufficient_evidence:
        rationale = (
            "Input lacked concrete failure symptoms, metrics, or affected component details. "
            "ExecutionOps refused to guess a root cause and instead issued targeted follow-up questions."
        )
    else:
        matched_cnt = len(nlu.supporting_evidence)
        contra_cnt = len(nlu.contradictory_evidence)
        rationale = (
            f"Classified as '{nlu.primary_category}' using layered deterministic phrase, keyword-pair, "
            f"and negation rules ({matched_cnt} supporting signal(s), {contra_cnt} contradictory/ruled-out signal(s))."
        )

    uncertainty_notes: List[str] = []
    if nlu.is_insufficient_evidence:
        uncertainty_notes.append("High uncertainty: description is vague or underspecified.")
    if nlu.confidence_score < 0.65:
        uncertainty_notes.append(
            f"Moderate/low classification confidence ({nlu.confidence_score:.2f}); verify against raw logs and traces."
        )
    if risk.is_provisional:
        uncertainty_notes.append(
            f"Provisional risk score: missing {', '.join(risk.missing_factors)} (weights redistributed across present metrics)."
        )
    if nlu.contradictory_evidence:
        uncertainty_notes.append(
            "Contradictory/negated components were explicitly noted and down-weighted rather than ignored."
        )
    if not uncertainty_notes:
        uncertainty_notes.append("All telemetry metrics provided; hypotheses still require human confirmation.")

    # Next actions combining checks + remediation recommendations
    recs = generate_recommendations({"incident_id": "EXP-PREVIEW", **inc_dict}, rca.suspected_cause)
    next_actions = list(nlu.recommended_checks[:3])
    for rec in recs[:2]:
        if rec.action not in next_actions:
            next_actions.append(f"{rec.action} (Risk: {rec.risk_level}, Approval Required)")

    merged_missing = list(dict.fromkeys(list(nlu.missing_evidence) + list(risk.missing_factors)))

    return ExplanationReport(
        primary_category=nlu.primary_category,
        classification_rationale=rationale,
        confidence_score=round(float(nlu.confidence_score), 3),
        confidence_label=nlu.confidence_label,
        uncertainty_notes=uncertainty_notes,
        supporting_evidence=list(nlu.supporting_evidence),
        contradictory_evidence=list(nlu.contradictory_evidence),
        missing_information=merged_missing,
        risk_score_total=round(float(risk.total_score), 2),
        risk_level=risk.risk_level,
        is_provisional_risk=risk.is_provisional,
        risk_factor_contributions=contributions,
        top_hypothesis=rca.suspected_cause,
        hypothesis_disclaimer=(
            "Hypothesis only — deterministic rule-based signals do not prove causality. "
            "Human verification is required before remediation."
        ),
        rejected_alternatives=rejected[:5],
        recommended_next_actions=next_actions,
        follow_up_questions=list(nlu.follow_up_questions),
        is_insufficient_evidence=nlu.is_insufficient_evidence,
    )
