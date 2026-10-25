"""
llm_integration.py — Optional LLM-powered incident explanation for ExecutionOps.

Requires OPENAI_API_KEY or GOOGLE_API_KEY environment variable.
The application remains fully functional without any API key.

Security notes:
- API keys are read from environment variables only; never hardcoded.
- Model output is treated as untrusted text and never executed as code or SQL.
- All model-generated suggestions remain subject to human review.
- Incident text is treated as untrusted input; minimal preprocessing applied.
"""

from __future__ import annotations

import logging
import os
import textwrap
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider detection
# ---------------------------------------------------------------------------

def _get_openai_key() -> Optional[str]:
    return os.environ.get("OPENAI_API_KEY", "").strip() or None


def _get_google_key() -> Optional[str]:
    return os.environ.get("GOOGLE_API_KEY", "").strip() or None


def is_llm_available() -> bool:
    """Return True if at least one LLM provider is configured."""
    return bool(_get_openai_key() or _get_google_key())


def get_provider_name() -> str:
    if _get_google_key():
        return "Google Gemini"
    if _get_openai_key():
        return "OpenAI GPT"
    return "None (fallback mode)"


# ---------------------------------------------------------------------------
# Prompt building
# ---------------------------------------------------------------------------

def _build_prompt(incident: dict) -> str:
    return textwrap.dedent(f"""
        You are an experienced site-reliability engineer performing incident triage.
        Analyze the following incident and provide a structured response.

        INCIDENT DETAILS
        ----------------
        ID:               {incident.get('incident_id', 'N/A')}
        Title:            {incident.get('title', 'N/A')}
        Application:      {incident.get('application', 'N/A')}
        Environment:      {incident.get('environment', 'N/A')}
        Severity:         {incident.get('severity', 'N/A')}
        Error Rate:       {incident.get('error_rate', 0):.1f}%
        Avg Latency:      {incident.get('avg_latency_ms', 0):.0f} ms
        Affected Users:   {incident.get('affected_users', 0):,}
        Business Impact:  ${incident.get('business_impact', 0):,.0f}
        Description:      {incident.get('description', 'N/A')}
        Suspected Cause:  {incident.get('root_cause', 'Unknown')}

        Please provide:
        1. A brief plain-language summary of what is likely happening (2-3 sentences).
        2. Three specific, actionable investigation steps an SRE should take immediately.
        3. The most important metric to monitor during recovery.
        4. An estimated time-to-resolution range (e.g., 1-4 hours) with brief justification.

        Format your response as plain text with clear section headers.
        Do not suggest executing shell commands, modifying databases directly,
        or taking any destructive actions without human review.
        Acknowledge uncertainty in your diagnosis.
    """).strip()


# ---------------------------------------------------------------------------
# LLM calls
# ---------------------------------------------------------------------------

def _call_google(prompt: str) -> str:
    """Call Google Gemini API."""
    import google.generativeai as genai  # type: ignore
    genai.configure(api_key=_get_google_key())
    model = genai.GenerativeModel("gemini-1.5-flash")
    response = model.generate_content(prompt)
    return response.text


def _call_openai(prompt: str) -> str:
    """Call OpenAI Chat Completion API."""
    import openai  # type: ignore
    client = openai.OpenAI(api_key=_get_openai_key())
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=600,
        temperature=0.3,
    )
    return response.choices[0].message.content or ""


# ---------------------------------------------------------------------------
# Fallback
# ---------------------------------------------------------------------------

def _fallback_explanation(incident: dict) -> str:
    severity = incident.get("severity", "Unknown")
    app = incident.get("application", "Unknown")
    error_rate = incident.get("error_rate", 0)
    latency = incident.get("avg_latency_ms", 0)
    root_cause = incident.get("root_cause", "not yet determined")

    return textwrap.dedent(f"""
        **LLM Integration Not Configured**

        No API key was found (OPENAI_API_KEY or GOOGLE_API_KEY).
        The rule-based engine has generated the following summary:

        **Incident Summary**
        A {severity.lower()} severity incident has been detected in {app}.
        The error rate is {error_rate:.1f}% with an average latency of {latency:.0f} ms.
        Suspected cause: {root_cause}.

        **Recommended Immediate Actions**
        1. Review application logs around the incident start time.
        2. Check the health status of all direct dependencies.
        3. Inspect recent deployments or configuration changes.

        **To enable AI-powered analysis**, set OPENAI_API_KEY or GOOGLE_API_KEY
        in your environment or .env file.
    """).strip()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_llm_explanation(incident: dict) -> dict:
    """
    Return an LLM-generated or fallback explanation for an incident.

    Returns
    -------
    dict with keys:
        - 'text'     : The explanation text (str)
        - 'provider' : Provider name used (str)
        - 'fallback' : True if fallback was used (bool)
        - 'error'    : Error message if LLM call failed (str or None)
    """
    if not is_llm_available():
        return {
            "text": _fallback_explanation(incident),
            "provider": "Fallback (no API key)",
            "fallback": True,
            "error": None,
        }

    prompt = _build_prompt(incident)

    try:
        if _get_google_key():
            text = _call_google(prompt)
            provider = "Google Gemini"
        else:
            text = _call_openai(prompt)
            provider = "OpenAI GPT"

        # Basic validation — ensure we got a non-empty text response
        if not text or len(text.strip()) < 20:
            raise ValueError("Model returned an unexpectedly short response.")

        return {
            "text": text.strip(),
            "provider": provider,
            "fallback": False,
            "error": None,
        }

    except Exception as exc:
        logger.error("LLM call failed: %s", exc)
        return {
            "text": _fallback_explanation(incident),
            "provider": f"Fallback (LLM error: {type(exc).__name__})",
            "fallback": True,
            "error": str(exc),
        }
