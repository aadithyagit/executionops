"""
cli.py — ExecutionOps Command-Line Interface.
Provides fast incident intelligence directly from the developer or operator terminal.
"""

import argparse
import json
import sys
from typing import Optional

from src.database import initialize_database, get_all_incidents, get_incident_counts_by_severity, get_incident_counts_by_status
from src.nlu import analyze_natural_language
from src.risk_scoring import calculate_risk_score
from src.root_cause import analyze_root_cause
from src.recommendations import generate_recommendations


def run_analyze(description: str, severity: str = "Medium", error_rate: Optional[float] = None, latency: Optional[float] = None, as_json: bool = False):
    """Analyze an incident description end-to-end."""
    nlu_res = analyze_natural_language(description)
    rca_res = analyze_root_cause({"description": description, "error_rate": error_rate or 0.0, "avg_latency_ms": latency or 0.0})
    risk_res = calculate_risk_score(severity=severity, error_rate=error_rate, avg_latency_ms=latency)
    recs = generate_recommendations({"incident_id": "CLI-TMP"}, rca_res.suspected_cause)

    result = {
        "description": description,
        "nlu": {
            "primary_category": nlu_res.primary_category,
            "confidence": nlu_res.confidence_label,
            "insufficient_evidence": nlu_res.is_insufficient_evidence,
            "follow_up_questions": nlu_res.follow_up_questions,
        },
        "root_cause": {
            "suspected_cause": rca_res.suspected_cause,
            "confidence": rca_res.confidence_label,
            "signals": rca_res.signals,
            "disclaimer": rca_res.disclaimer,
        },
        "risk_scoring": {
            "total_score": round(risk_res.total_score, 1),
            "risk_level": risk_res.risk_level,
            "is_provisional": risk_res.is_provisional,
            "explanation": risk_res.explanation,
        },
        "recommendations": [
            {
                "rec_id": r.rec_id,
                "action": r.action,
                "reason": r.reason,
                "expected_benefit": r.expected_benefit,
                "risk_level": r.risk_level,
                "requires_approval": r.requires_approval,
            }
            for r in recs
        ],
    }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 60)
    print("ExecutionOps Incident Analysis")
    print("=" * 60)
    print(f"Incident: {description}")
    print(f"Category: {result['nlu']['primary_category']} ({result['nlu']['confidence']})")
    print(f"Root Cause: {result['root_cause']['suspected_cause']}")
    print(f"Risk Level: {result['risk_scoring']['risk_level']} (Score: {result['risk_scoring']['total_score']})")
    print("\nActionable Recommendations:")
    for i, r in enumerate(result['recommendations'], 1):
        approval = " [Approval Required]" if r['requires_approval'] else ""
        print(f"  {i}. {r['action']} (Risk: {r['risk_level']}){approval}")
    print("=" * 60)
    return result


def run_summary(as_json: bool = False):
    """Print database incident summary."""
    initialize_database()
    incidents = get_all_incidents()
    by_sev = get_incident_counts_by_severity()
    by_status = get_incident_counts_by_status()

    summary = {
        "total_incidents": len(incidents),
        "by_severity": by_sev,
        "by_status": by_status,
    }

    if as_json:
        print(json.dumps(summary, indent=2))
        return summary

    print("=" * 40)
    print("ExecutionOps Incident Summary")
    print("=" * 40)
    print(f"Total Incidents: {summary['total_incidents']}")
    print("\nBy Severity:")
    for sev, count in by_sev.items():
        print(f"  - {sev}: {count}")
    print("\nBy Status:")
    for st, count in by_status.items():
        print(f"  - {st}: {count}")
    print("=" * 40)
    return summary


def main():
    parser = argparse.ArgumentParser(description="ExecutionOps Incident Intelligence CLI")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # analyze command
    analyze_parser = subparsers.add_parser("analyze", help="Analyze an incident description")
    analyze_parser.add_argument("description", type=str, help="Incident description text")
    analyze_parser.add_argument("--severity", type=str, default="Medium", choices=["Low", "Medium", "High", "Critical"])
    analyze_parser.add_argument("--error-rate", type=float, default=None, help="Error rate percentage (0-100)")
    analyze_parser.add_argument("--latency", type=float, default=None, help="Average latency in milliseconds")
    analyze_parser.add_argument("--json", action="store_true", help="Output results as JSON")

    # summary command
    summary_parser = subparsers.add_parser("summary", help="Show incident summary from database")
    summary_parser.add_argument("--json", action="store_true", help="Output summary as JSON")

    args = parser.parse_args()

    if args.command == "analyze":
        run_analyze(args.description, args.severity, args.error_rate, args.latency, args.json)
    elif args.command == "summary":
        run_summary(args.json)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
