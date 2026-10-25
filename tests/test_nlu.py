"""
test_nlu.py — Comprehensive unit tests for the natural-language incident understanding engine.
"""

import pytest
from src.nlu import (
    CATEGORIES,
    analyze_natural_language,
    is_vague_input,
    normalize_text,
)


class TestTextNormalization:
    def test_lowercasing(self):
        assert normalize_text("WEBSITE IS SLOW") == "website is slow"

    def test_strip_punctuation(self):
        res = normalize_text("Help!! The server is down... right now?!")
        assert "!" not in res
        assert "?" not in res

    def test_empty_string(self):
        assert normalize_text("") == ""

    def test_whitespace_collapsing(self):
        assert normalize_text("  app   keeps    crashing  ") == "app keeps crashing"


class TestMultiwordPhraseMatching:
    def test_taking_forever_to_load(self):
        res = analyze_natural_language("My website is taking forever to load.")
        assert res.primary_category == CATEGORIES["PERFORMANCE_LATENCY"]
        assert any("taking forever to load" in phrase for r in res.ranked_categories for phrase in r["phrases"])

    def test_connection_pool_exhausted(self):
        res = analyze_natural_language("The database connection pool exhausted during high load.")
        assert res.primary_category == CATEGORIES["DATABASE_STORAGE"]

    def test_cannot_log_in(self):
        res = analyze_natural_language("Users cannot log in to their dashboard.")
        assert res.primary_category == CATEGORIES["AUTHENTICATION_ACCESS"]

    def test_keeps_crashing(self):
        res = analyze_natural_language("The checkout service keeps crashing after release.")
        assert res.primary_category == CATEGORIES["APPLICATION_FAILURE"]

    def test_scheduled_job_failed(self):
        res = analyze_natural_language("Our scheduled job failed last night at 2 AM.")
        assert res.primary_category == CATEGORIES["DATA_PIPELINE"]

    def test_payment_gateway_not_responding(self):
        res = analyze_natural_language("The payment gateway not responding to requests.")
        assert res.primary_category == CATEGORIES["EXTERNAL_DEPENDENCY"]


class TestKeywordPairMatching:
    def test_site_and_sluggish(self):
        res = analyze_natural_language("Our site has become extremely sluggish.")
        assert res.primary_category == CATEGORIES["PERFORMANCE_LATENCY"]

    def test_database_and_timeout(self):
        res = analyze_natural_language("Postgres database queries are seeing continuous timeout.")
        assert res.primary_category == CATEGORIES["DATABASE_STORAGE"]

    def test_login_and_failing(self):
        res = analyze_natural_language("User login is failing for multiple accounts.")
        assert res.primary_category == CATEGORIES["AUTHENTICATION_ACCESS"]

    def test_app_and_500(self):
        res = analyze_natural_language("The web app is returning 500 error.")
        assert res.primary_category == CATEGORIES["APPLICATION_FAILURE"]

    def test_traffic_and_peak(self):
        res = analyze_natural_language("Traffic surge during peak hours is causing delays.")
        assert res.primary_category in (
            CATEGORIES["INFRASTRUCTURE_CAPACITY"],
            CATEGORIES["PERFORMANCE_LATENCY"],
        )


class TestNegationAndContradictionHandling:
    def test_database_seems_fine_but_api_is_slow(self):
        res = analyze_natural_language("The database seems fine, but the API is slow.")
        # Database should have contradictory evidence and NOT be the primary category
        assert res.primary_category == CATEGORIES["PERFORMANCE_LATENCY"]
        assert len(res.contradictory_evidence) > 0
        assert any("database" in c.lower() for c in res.contradictory_evidence)

    def test_database_is_not_overloaded(self):
        res = analyze_natural_language("The database is not overloaded, but requests time out.")
        assert len(res.contradictory_evidence) > 0
        assert res.primary_category != CATEGORIES["DATABASE_STORAGE"]

    def test_cpu_usage_is_normal(self):
        res = analyze_natural_language("CPU usage is normal, but the application is sluggish.")
        assert len(res.contradictory_evidence) > 0
        assert any("cpu" in c.lower() for c in res.contradictory_evidence)
        assert res.primary_category == CATEGORIES["PERFORMANCE_LATENCY"]

    def test_login_works_but_checkout_fails(self):
        res = analyze_natural_language("Login works, but checkout fails.")
        assert any("authentication" in c.lower() or "login" in c.lower() for c in res.contradictory_evidence)
        assert res.primary_category == CATEGORIES["EXTERNAL_DEPENDENCY"]


class TestAmbiguousAndInsufficientDescriptions:
    def test_detects_vague_input(self):
        assert is_vague_input("Something is wrong with my application.")
        assert is_vague_input("app is broken")
        assert is_vague_input("help me")
        assert is_vague_input("not working")

    def test_vague_input_produces_targeted_questions(self):
        res = analyze_natural_language("Something is wrong with my application.")
        assert res.is_insufficient_evidence is True
        assert len(res.follow_up_questions) >= 2
        assert any("slow" in q.lower() or "open" in q.lower() for q in res.follow_up_questions)
        assert res.confidence_label == "Low"

    def test_insufficient_evidence_does_not_hallucinate(self):
        res = analyze_natural_language("Problem with my app")
        assert res.is_insufficient_evidence is True
        assert "insufficient evidence" in res.plausible_causes[0].lower()


class TestResultStructureAndCompleteness:
    def test_all_expected_fields_populated(self):
        res = analyze_natural_language("Payments are failing intermittently and customers cannot checkout.")
        assert res.summary is not None
        assert res.primary_category == CATEGORIES["EXTERNAL_DEPENDENCY"]
        assert res.confidence_label in ("High", "Medium", "Low")
        assert 0.0 <= res.confidence_score <= 1.0
        assert len(res.plausible_causes) >= 2
        assert len(res.recommended_checks) >= 2
        assert isinstance(res.supporting_evidence, list)
        assert isinstance(res.missing_evidence, list)

    def test_ranked_categories_ordering(self):
        res = analyze_natural_language("The database connection pool is full and queries are slow.")
        assert len(res.ranked_categories) >= 1
        scores = [r["score"] for r in res.ranked_categories]
        assert scores == sorted(scores, reverse=True)
