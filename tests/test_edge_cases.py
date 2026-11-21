"""
tests/test_edge_cases.py — Unit tests for boundary conditions, extreme inputs, and edge cases.
"""

import pytest
from src.risk_scoring import calculate_risk_score, _clamp, _normalize
from src.nlu import analyze_natural_language, is_vague_input
from src.root_cause import analyze_root_cause
from src.models import Incident, IncidentStatus, Severity, VALID_TRANSITIONS


class TestRiskScoringEdgeCases:
    def test_extreme_negative_latency_clamps_to_zero(self):
        score = calculate_risk_score(severity="Low", avg_latency_ms=-500.0)
        assert score.total_score >= 0.0

    def test_excessive_error_rate_clamps_to_hundred(self):
        score = calculate_risk_score(severity="Critical", error_rate=999.0)
        assert score.total_score <= 100.0

    def test_all_none_measurements_yields_provisional_score(self):
        score = calculate_risk_score(
            severity="Medium",
            error_rate=None,
            avg_latency_ms=None,
            affected_users=None,
            business_impact=None
        )
        assert score.is_provisional is True
        assert len(score.missing_factors) == 4
        assert score.total_score == 50.0  # Medium severity default is 50.0


class TestNLUEquivalenceAndEdgeCases:
    def test_empty_string_input(self):
        res = analyze_natural_language("")
        assert res.is_insufficient_evidence is True

    def test_whitespace_string_input(self):
        res = analyze_natural_language("     \n\t  ")
        assert res.is_insufficient_evidence is True

    def test_unrelated_random_gibberish(self):
        res = analyze_natural_language("qwertyuiop asdfghjkl zxcvbnm 123456")
        assert res.confidence_score == 0.0 or res.confidence_label == "Low"


class TestRootCauseEdgeCases:
    def test_empty_dict_input(self):
        rca = analyze_root_cause({})
        assert rca.confidence_label == "Low"
        assert rca.disclaimer != ""

    def test_conflicting_signals(self):
        # Both database and auth signals
        rca = analyze_root_cause({
            "description": "database timeout and 401 unauthorized jwt authentication failure"
        })
        assert rca.suspected_cause != ""
        assert len(rca.signals) > 0
