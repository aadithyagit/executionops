"""
correlation.py — Incident correlation and alert-grouping engine for ExecutionOps.

Scores incident pairs using:
  - Same service / application name
  - Shared infrastructure dependency (via simulated topology)
  - Matching NLU category
  - Time proximity (within configurable window)
  - Symptom token overlap (Jaccard similarity)

Clearly documents correlation rationale and heuristic limitations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

from src.dependencies import ServiceTopology
from src.nlu import analyze_natural_language

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
    "have", "has", "not", "but", "into", "after", "when", "users", "system", "issue",
}


@dataclass(frozen=True)
class CorrelationLink:
    incident_a: str
    incident_b: str
    score: float
    reasons: List[str]
    limitations: str = (
        "Heuristic correlation highlights temporal/symptom proximity; it does not confirm "
        "a single shared root cause."
    )


@dataclass(frozen=True)
class CorrelationCluster:
    cluster_id: str
    incident_ids: List[str]
    primary_service: str
    shared_signals: List[str]
    max_pair_score: float


def _tokens(text: str) -> Set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) > 2 and t not in STOPWORDS
    }


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _incident_category(inc: dict) -> str:
    if inc.get("category"):
        return str(inc["category"])
    text = f"{inc.get('title', '')} {inc.get('description', '')}".strip()
    if not text:
        return "Unknown"
    res = analyze_natural_language(text)
    return "Insufficient Evidence" if res.is_insufficient_evidence else res.primary_category


def score_incident_pair(
    inc_a: dict,
    inc_b: dict,
    topology: Optional[ServiceTopology] = None,
    cat_a: Optional[str] = None,
    cat_b: Optional[str] = None,
    window_minutes: int = 180,
) -> CorrelationLink:
    """Compute a transparent [0, 1] correlation score between two incidents."""
    score = 0.0
    reasons: List[str] = []

    app_a = str(inc_a.get("application", "")).strip().lower()
    app_b = str(inc_b.get("application", "")).strip().lower()
    if app_a and app_b and app_a == app_b:
        score += 0.30
        reasons.append(f"Same service/application ({inc_a.get('application')})")
    elif topology and app_a and app_b:
        if topology.are_connected_or_share_dependency(app_a, app_b):
            score += 0.22
            reasons.append(f"Shared/adjacent dependency between {app_a} and {app_b}")

    c_a = cat_a or _incident_category(inc_a)
    c_b = cat_b or _incident_category(inc_b)
    if c_a == c_b and c_a not in {"Unknown", "Insufficient Evidence"}:
        score += 0.25
        reasons.append(f"Matching category ({c_a})")

    t_a = _parse_iso(inc_a.get("created_at"))
    t_b = _parse_iso(inc_b.get("created_at"))
    if t_a and t_b:
        delta_min = abs((t_a - t_b).total_seconds()) / 60.0
        if delta_min <= window_minutes:
            proximity = max(0.0, 1.0 - (delta_min / window_minutes))
            contrib = round(0.25 * proximity, 3)
            if contrib >= 0.05:
                score += contrib
                reasons.append(f"Occurred within {delta_min:.0f} min (window {window_minutes} min)")

    tok_a = _tokens(f"{inc_a.get('title', '')} {inc_a.get('description', '')} {inc_a.get('root_cause', '')}")
    tok_b = _tokens(f"{inc_b.get('title', '')} {inc_b.get('description', '')} {inc_b.get('root_cause', '')}")
    if tok_a and tok_b:
        jaccard = len(tok_a & tok_b) / len(tok_a | tok_b)
        if jaccard >= 0.12:
            contrib = round(min(0.20, jaccard * 0.45), 3)
            score += contrib
            shared = sorted(tok_a & tok_b)[:5]
            reasons.append(f"Symptom overlap ({jaccard:.2f}): {', '.join(shared)}")

    return CorrelationLink(
        incident_a=str(inc_a.get("incident_id", "")),
        incident_b=str(inc_b.get("incident_id", "")),
        score=round(min(1.0, score), 3),
        reasons=reasons,
    )


def correlate_incidents(
    incidents: List[dict],
    threshold: float = 0.45,
    window_minutes: int = 180,
    topology: Optional[ServiceTopology] = None,
) -> Tuple[List[CorrelationLink], List[CorrelationCluster]]:
    """Find pairwise correlation links and connected alert groups above threshold."""
    topo = topology or ServiceTopology()
    categories = {str(inc.get("incident_id")): _incident_category(inc) for inc in incidents}
    by_id = {str(inc.get("incident_id")): inc for inc in incidents}

    links: List[CorrelationLink] = []
    adj: Dict[str, Set[str]] = {}
    pair_reasons: Dict[str, List[str]] = {}
    pair_max: Dict[str, float] = {}

    for i in range(len(incidents)):
        for j in range(i + 1, len(incidents)):
            a, b = incidents[i], incidents[j]
            id_a, id_b = str(a.get("incident_id")), str(b.get("incident_id"))
            link = score_incident_pair(
                a, b, topology=topo,
                cat_a=categories[id_a], cat_b=categories[id_b],
                window_minutes=window_minutes,
            )
            if link.score >= threshold:
                links.append(link)
                adj.setdefault(id_a, set()).add(id_b)
                adj.setdefault(id_b, set()).add(id_a)
                for node in (id_a, id_b):
                    pair_reasons.setdefault(node, []).extend(link.reasons)
                    pair_max[node] = max(pair_max.get(node, 0.0), link.score)

    links.sort(key=lambda lk: lk.score, reverse=True)

    # Build connected components as correlation clusters
    visited: Set[str] = set()
    clusters: List[CorrelationCluster] = []
    for node in sorted(adj.keys()):
        if node in visited:
            continue
        stack = [node]
        comp: List[str] = []
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            comp.append(cur)
            stack.extend(adj.get(cur, set()) - visited)
        comp.sort()
        services = [str(by_id[cid].get("application", "unknown")) for cid in comp]
        primary_service = max(set(services), key=services.count)
        shared_signals = list(dict.fromkeys(r for cid in comp for r in pair_reasons.get(cid, [])))[:4]
        clusters.append(
            CorrelationCluster(
                cluster_id=f"CORR-{len(clusters) + 1:03d}",
                incident_ids=comp,
                primary_service=primary_service,
                shared_signals=shared_signals,
                max_pair_score=round(max(pair_max.get(cid, 0.0) for cid in comp), 3),
            )
        )

    clusters.sort(key=lambda c: (len(c.incident_ids), c.max_pair_score), reverse=True)
    return links, clusters
