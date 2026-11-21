"""
tests/test_cli.py — Unit and integration tests for ExecutionOps CLI.
"""

import json
from unittest.mock import patch
import pytest

from cli import run_analyze, run_summary


def test_cli_analyze_returns_valid_structure():
    result = run_analyze(
        description="Database connection pool exhausted during peak checkout",
        severity="High",
        error_rate=15.0,
        latency=850.0,
        as_json=True
    )

    assert result["description"] == "Database connection pool exhausted during peak checkout"
    assert result["nlu"]["primary_category"] == "Database and Storage"
    assert "Database bottleneck" in result["root_cause"]["suspected_cause"]
    assert result["risk_scoring"]["risk_level"] in ["High", "Critical", "Medium"]
    assert len(result["recommendations"]) > 0


def test_cli_analyze_vague_input():
    result = run_analyze(
        description="Something is broken",
        severity="Low",
        as_json=True
    )

    assert result["nlu"]["insufficient_evidence"] is True
    assert len(result["nlu"]["follow_up_questions"]) > 0


def test_cli_summary_returns_dict():
    summary = run_summary(as_json=True)
    assert "total_incidents" in summary
    assert "by_severity" in summary
    assert "by_status" in summary
    assert isinstance(summary["total_incidents"], int)
