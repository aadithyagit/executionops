"""
test_root_cause.py — Unit tests for the root-cause analysis engine.
"""
import pytest
from src.root_cause import analyze_root_cause, get_all_rule_names


class TestGetRuleNames:
    def test_returns_list(self):
        rules = get_all_rule_names()
        assert isinstance(rules, list)
        assert len(rules) > 0

    def test_contains_expected_rules(self):
        rules = get_all_rule_names()
        assert "rule_database_bottleneck" in rules
        assert "rule_http_500_spike" in rules
        assert "rule_memory_pressure" in rules
        assert "rule_authentication_failure" in rules
        assert "rule_pipeline_failure" in rules
        assert "rule_capacity_constraint" in rules


class TestAnalyzeRootCause:
    def _make_incident(self, **kwargs):
        defaults = {
            "title": "Test Incident",
            "description": "Test description",
            "root_cause": "",
            "error_rate": 0.0,
            "avg_latency_ms": 100.0,
            "affected_users": 100,
            "business_impact": 1000.0,
        }
        defaults.update(kwargs)
        return defaults

    def test_returns_result(self):
        inc = self._make_incident()
        result = analyze_root_cause(inc)
        assert result is not None
        assert hasattr(result, "suspected_cause")
        assert hasattr(result, "signals")
        assert hasattr(result, "confidence")
        assert hasattr(result, "confidence_label")

    def test_disclaimer_present(self):
        inc = self._make_incident()
        result = analyze_root_cause(inc)
        assert len(result.disclaimer) > 0

    def test_database_bottleneck_detected(self):
        inc = self._make_incident(
            title="Database connection pool exhaustion",
            description="PostgreSQL database connection pool is full. Queries are queuing.",
            avg_latency_ms=5000.0,
        )
        result = analyze_root_cause(inc)
        assert "database" in result.suspected_cause.lower() or len(result.signals) > 0

    def test_http_500_detected(self):
        inc = self._make_incident(
            title="High HTTP 500 error rate",
            description="Checkout service returning 500 server errors",
            error_rate=25.0,
        )
        result = analyze_root_cause(inc)
        assert result.confidence > 0.0

    def test_memory_pressure_detected(self):
        inc = self._make_incident(
            title="Memory leak causing OOM errors",
            description="The service heap memory is growing unboundedly. Out of memory.",
        )
        result = analyze_root_cause(inc)
        assert "memory" in result.suspected_cause.lower()

    def test_auth_failure_detected(self):
        inc = self._make_incident(
            title="OAuth authentication failures",
            description="Identity provider returning 401 unauthorized for all login attempts",
            error_rate=40.0,
        )
        result = analyze_root_cause(inc)
        assert result.confidence > 0.0

    def test_pipeline_failure_detected(self):
        inc = self._make_incident(
            title="Nightly ETL pipeline failure",
            description="Scheduled batch pipeline failed at 02:00 UTC",
        )
        result = analyze_root_cause(inc)
        assert "pipeline" in result.suspected_cause.lower() or "job" in result.suspected_cause.lower()

    def test_no_match_returns_graceful_result(self):
        inc = self._make_incident(
            title="Miscellaneous issue",
            description="Something is slightly off with nothing clearly identifiable",
        )
        result = analyze_root_cause(inc)
        assert result is not None
        assert isinstance(result.suspected_cause, str)

    def test_confidence_in_range(self):
        inc = self._make_incident(
            title="Database query timeout",
            description="database connection pool is exhausted",
            avg_latency_ms=6000.0,
        )
        result = analyze_root_cause(inc)
        assert 0.0 <= result.confidence <= 1.0

    def test_confidence_label_valid(self):
        inc = self._make_incident()
        result = analyze_root_cause(inc)
        assert result.confidence_label in ("High", "Medium", "Low")

    def test_signals_is_list(self):
        inc = self._make_incident(error_rate=50.0)
        result = analyze_root_cause(inc)
        assert isinstance(result.signals, list)
