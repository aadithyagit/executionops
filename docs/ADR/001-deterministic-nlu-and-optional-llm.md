# ADR 001: Deterministic NLU + Optional LLM Boundary

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
Unrestricted LLM calls for incident triage introduce API costs, latency variance, hallucination risks on vague inputs, and hard failures when external keys are unavailable.

## Decision
Use a **layered deterministic NLU engine** (`src/nlu.py`) as the primary triage classifier and evidence extractor, paired with an **optional LLM layer** (`src/llm_integration.py`) strictly for narrative summarization with safe deterministic fallback.

## Consequences
- **Pros:** Zero mandatory API cost, sub-millisecond mean latency (`~0.15 ms`), full rule explainability, deterministic negation handling, and safe refusal on vague inputs.
- **Cons:** Novel slang or unseen vendor terminology requires lexicon maintenance. Evaluation on a 168-item synthetic suite exposed 77 baseline failures (reduced to 16 post-refinement), demonstrating why continuous evaluation and an eventual hybrid ML/embedding tier matter at production scale.
