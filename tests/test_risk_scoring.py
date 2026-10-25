"""
test_risk_scoring.py — Unit tests for the risk scoring engine.
"""
import pytest
from src.risk_scoring import calculate_risk_score, score_incident, _normalize, _clamp, _classify_score


class TestNormalize:
    def test_min_value(self):
        assert _normalize(0, 0, 100) == 0.0

    def test_max_value(self):
        assert _normalize(100, 0, 100) == 100.0

    def test_mid_value(self):
        assert _normalize(50, 0, 100) == 50.0

    def test_above_max_clamps_to_100(self):
        assert _normalize(150, 0, 100) == 100.0

    def test_below_min_clamps_to_0(self):
        assert _normalize(-10, 0, 100) == 0.0

    def test_equal_range_returns_zero(self):
        assert _normalize(5, 5, 5) == 0.0


class TestClamp:
    def test_within_range(self):
        assert _clamp(50.0) == 50.0

    def test_below_zero(self):
        assert _clamp(-5.0) == 0.0

    def test_above_hundred(self):
        assert _clamp(105.0) == 100.0


class TestClassifyScore:
    def test_critical_boundary(self):
        assert _classify_score(80.0) == "Critical"
        assert _classify_score(100.0) == "Critical"

    def test_high_boundary(self):
        assert _classify_score(60.0) == "High"
        assert _classify_score(79.9) == "High"

    def test_medium_boundary(self):
        assert _classify_score(35.0) == "Medium"
        assert _classify_score(59.9) == "Medium"

    def test_low_boundary(self):
        assert _classify_score(0.0) == "Low"
        assert _classify_score(34.9) == "Low"


class TestCalculateRiskScore:
    def test_returns_risk_score_result(self):
        result = calculate_risk_score("Critical", 50.0, 2000.0, 10000, 100000.0)
        assert result is not None
        assert hasattr(result, "total_score")
        assert hasattr(result, "risk_level")

    def test_score_in_range(self):
        result = calculate_risk_score("High", 20.0, 800.0, 5000, 50000.0)
        assert 0.0 <= result.total_score <= 100.0

    def test_critical_severity_high_metrics_gives_high_score(self):
        result = calculate_risk_score("Critical", 90.0, 9000.0, 100000, 1000000.0)
        assert result.total_score >= 60.0
        assert result.risk_level in ("Critical", "High")

    def test_low_severity_low_metrics_gives_low_score(self):
        result = calculate_risk_score("Low", 0.0, 100.0, 0, 0.0)
        assert result.total_score < 35.0
        assert result.risk_level == "Low"

    def test_critical_severity_contributes_to_score(self):
        result_critical = calculate_risk_score("Critical", 0.0, 0.0, 0, 0.0)
        result_low = calculate_risk_score("Low", 0.0, 0.0, 0, 0.0)
        assert result_critical.total_score > result_low.total_score

    def test_explanation_not_empty(self):
        result = calculate_risk_score("High", 15.0, 500.0, 3000, 25000.0)
        assert len(result.explanation) > 0

    def test_component_scores_in_range(self):
        result = calculate_risk_score("Medium", 10.0, 300.0, 1000, 10000.0)
        assert 0.0 <= result.severity_score <= 100.0
        assert 0.0 <= result.error_rate_score <= 100.0
        assert 0.0 <= result.latency_score <= 100.0
        assert 0.0 <= result.affected_users_score <= 100.0
        assert 0.0 <= result.business_impact_score <= 100.0

    def test_zero_users_zero_impact(self):
        result = calculate_risk_score("Medium", 5.0, 250.0, 0, 0.0)
        assert result.affected_users_score == 0.0
        assert result.business_impact_score == 0.0


class TestScoreIncident:
    def test_dict_input(self):
        inc = {
            "severity": "High",
            "error_rate": 15.0,
            "avg_latency_ms": 800.0,
            "affected_users": 2000,
            "business_impact": 30000.0,
        }
        result = score_incident(inc)
        assert 0.0 <= result.total_score <= 100.0

    def test_missing_fields_default_gracefully(self):
        inc = {"severity": "Medium"}
        result = score_incident(inc)
        assert result is not None

    def test_boundary_80_critical(self):
        # Force critical: full severity + high error + high latency
        result = calculate_risk_score("Critical", 100.0, 10000.0, 100000, 1000000.0)
        assert result.total_score >= 80.0
        assert result.risk_level == "Critical"


class TestMissingMetricsAndProvisionalScoring:
    def test_missing_metrics_marked_provisional(self):
        result = calculate_risk_score(severity="High", error_rate=None, avg_latency_ms=None)
        assert result.is_provisional is True
        assert "Error Rate" in result.missing_factors
        assert "Average Latency" in result.missing_factors

    def test_complete_metrics_not_provisional(self):
        result = calculate_risk_score(
            severity="Medium",
            error_rate=5.0,
            avg_latency_ms=300.0,
            affected_users=100,
            business_impact=5000.0,
        )
        assert result.is_provisional is False
        assert len(result.missing_factors) == 0

    def test_weights_redistributed_correctly(self):
        result = calculate_risk_score(
            severity="High",
            affected_users=500,
            error_rate=None,
            avg_latency_ms=None,
            business_impact=None,
        )
        # Severity base weight (0.35) + Affected Users base weight (0.15) = 0.50
        # Normalized weights should sum to 1.0: 0.35/0.50 = 0.70, 0.15/0.50 = 0.30
        assert abs(sum(result.factor_weights_used.values()) - 1.0) < 1e-5
        assert result.factor_weights_used["severity"] == pytest.approx(0.70, abs=1e-3)
        assert result.factor_weights_used["affected_users"] == pytest.approx(0.30, abs=1e-3)

    def test_missing_factors_disclosed_in_explanation(self):
        result = calculate_risk_score(severity="Critical", error_rate=None)
        assert "PROVISIONAL SCORE" in result.explanation
        assert "Error Rate" in result.explanation
