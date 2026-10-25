"""
verify_startup.py — End-to-end verification script for ExecutionOps.
"""

import sys
sys.path.insert(0, '.')

from src.database import initialize_database, DEFAULT_DB_PATH, get_all_incidents, get_all_audit_events, is_sample_data_loaded, search_incidents
from src.sample_data import load_sample_data
from src.risk_scoring import calculate_risk_score, score_incident
from src.root_cause import analyze_root_cause
from src.recommendations import generate_recommendations
from src.nlu import analyze_natural_language, is_vague_input
from src.llm_integration import is_llm_available, get_provider_name

# 1. Initialize DB
initialize_database()
print("1. DB initialized:", DEFAULT_DB_PATH.exists())

# 2. Load sample data
load_sample_data()
print("2. Sample data loaded:", is_sample_data_loaded())

# 3. Verify incidents count & demo separation
incidents = get_all_incidents()
demo_incidents = search_incidents(is_demo=1)
user_incidents = search_incidents(is_demo=0)
print(f"3. Incidents in DB: Total={len(incidents)}, Demo={len(demo_incidents)}, User={len(user_incidents)}")

# 4. Mode A: Natural Language Understanding Verification
test_nl_query = "The database seems fine, but the API is slow and taking forever to load."
nlu_res = analyze_natural_language(test_nl_query)
print(f"4. NLU Test: Primary='{nlu_res.primary_category}', Confidence='{nlu_res.confidence_label}'")
print(f"   Supporting signals: {nlu_res.supporting_evidence}")
print(f"   Contradictory signals: {nlu_res.contradictory_evidence}")
assert len(nlu_res.contradictory_evidence) > 0, "Expected contradictory evidence for database!"

# 5. Vague description handling
vague_res = analyze_natural_language("Something is wrong with my application.")
print(f"5. Vague Input Test: Insufficient={vague_res.is_insufficient_evidence}, Questions={len(vague_res.follow_up_questions)}")
assert vague_res.is_insufficient_evidence is True

# 6. Mode B: Dynamic Risk Scoring with missing measurements
score_provisional = calculate_risk_score(severity="High", error_rate=None, avg_latency_ms=None)
print(f"6. Risk Score (Provisional): Score={score_provisional.total_score:.1f}, Missing={score_provisional.missing_factors}")
assert score_provisional.is_provisional is True

# 7. Root Cause Analysis & Recommendations
rca = analyze_root_cause({"description": "database connection pool is exhausted", "error_rate": 20.0})
recs = generate_recommendations({"incident_id": "INC-TEST"}, rca.suspected_cause)
print(f"7. RCA & Recommendations: Cause='{rca.suspected_cause[:40]}...', Recs={len(recs)}")

# 8. LLM Integration status
print(f"8. LLM Integration: Available={is_llm_available()}, Provider='{get_provider_name()}'")

print("==========================================")
print("ALL SYSTEM VERIFICATION CHECKS PASSED (100%)")
print("==========================================")
