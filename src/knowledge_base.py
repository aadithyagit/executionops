"""
knowledge_base.py — Local semantic & keyword retrieval over runbooks and historical incidents.

Uses scikit-learn TF-IDF + cosine similarity (zero paid APIs, no large model download)
for local lexical-semantic retrieval, with an explicit token-overlap keyword fallback.
Includes reproducible retrieval evaluation (Hit@1, Hit@3, MRR).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DEFAULT_KB_PATH = Path(__file__).resolve().parent.parent / "data" / "runbooks.json"


@dataclass(frozen=True)
class RetrievalResult:
    doc_id: str
    doc_type: str
    title: str
    category: str
    service: str
    summary: str
    resolution_steps: List[str]
    tags: List[str]
    score: float
    retrieval_mode: str  # "semantic_tfidf" | "keyword_fallback"
    attribution: str


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 1}


class KnowledgeBase:
    """Searchable runbook and historical incident knowledge base."""

    def __init__(self, kb_path: Path = DEFAULT_KB_PATH, documents: Optional[List[dict]] = None):
        self.kb_path = kb_path
        if documents is not None:
            self.documents = list(documents)
            self.eval_queries: List[dict] = []
        else:
            raw = json.loads(kb_path.read_text(encoding="utf-8"))
            self.documents = list(raw.get("documents", []))
            self.eval_queries = list(raw.get("eval_queries", []))

        self._corpus = [self._doc_to_text(doc) for doc in self.documents]
        self._vectorizer: Optional[TfidfVectorizer] = None
        self._matrix = None
        if self._corpus:
            try:
                self._vectorizer = TfidfVectorizer(
                    ngram_range=(1, 2),
                    stop_words="english",
                    sublinear_tf=True,
                )
                self._matrix = self._vectorizer.fit_transform(self._corpus)
            except ValueError:
                self._vectorizer = None
                self._matrix = None

    @staticmethod
    def _doc_to_text(doc: dict) -> str:
        parts = [
            doc.get("title", ""),
            doc.get("category", ""),
            doc.get("service", ""),
            doc.get("summary", ""),
            doc.get("content", ""),
            " ".join(doc.get("tags", [])),
            " ".join(doc.get("resolution_steps", [])),
        ]
        return " ".join(parts)

    def _keyword_search(self, query: str, top_k: int, doc_type: Optional[str]) -> List[RetrievalResult]:
        q_tokens = _tokenize(query)
        scored: List[Tuple[float, dict]] = []
        for doc in self.documents:
            if doc_type and doc.get("type") != doc_type:
                continue
            d_tokens = _tokenize(self._doc_to_text(doc))
            if not q_tokens or not d_tokens:
                score = 0.0
            else:
                overlap = len(q_tokens & d_tokens)
                score = overlap / len(q_tokens)
            scored.append((score, doc))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [self._to_result(doc, score, "keyword_fallback") for score, doc in scored[:top_k] if score > 0]

    def search(
        self,
        query: str,
        top_k: int = 3,
        doc_type: Optional[str] = None,
        min_semantic_score: float = 0.06,
        force_keyword: bool = False,
    ) -> List[RetrievalResult]:
        """Retrieve relevant runbooks and similar historical incidents."""
        if not query or not query.strip() or not self.documents:
            return []

        if force_keyword or self._vectorizer is None or self._matrix is None:
            return self._keyword_search(query, top_k, doc_type)

        q_vec = self._vectorizer.transform([query])
        sims = cosine_similarity(q_vec, self._matrix).ravel()
        candidates: List[Tuple[float, dict]] = []
        for idx, score in enumerate(sims):
            doc = self.documents[idx]
            if doc_type and doc.get("type") != doc_type:
                continue
            candidates.append((float(score), doc))
        candidates.sort(key=lambda item: item[0], reverse=True)

        if not candidates or candidates[0][0] < min_semantic_score:
            return self._keyword_search(query, top_k, doc_type)

        results = [
            self._to_result(doc, score, "semantic_tfidf")
            for score, doc in candidates[:top_k]
            if score >= min_semantic_score
        ]
        return results

    @staticmethod
    def _to_result(doc: dict, score: float, mode: str) -> RetrievalResult:
        src_label = "Runbook" if doc.get("type") == "runbook" else "Historical Incident (Simulated)"
        return RetrievalResult(
            doc_id=doc["id"],
            doc_type=doc.get("type", "runbook"),
            title=doc.get("title", ""),
            category=doc.get("category", ""),
            service=doc.get("service", ""),
            summary=doc.get("summary", ""),
            resolution_steps=list(doc.get("resolution_steps", [])),
            tags=list(doc.get("tags", [])),
            score=round(float(np.clip(score, 0.0, 1.0)), 4),
            retrieval_mode=mode,
            attribution=f"{src_label} · {doc['id']} · {doc.get('service', 'general')}",
        )

    def evaluate_retrieval(self, top_k: int = 3) -> Dict[str, dict]:
        """Compare TF-IDF semantic retrieval vs keyword fallback on eval_queries."""
        if not self.eval_queries:
            return {}

        report: Dict[str, dict] = {}
        for mode_name, force_kw in (("semantic_tfidf", False), ("keyword_fallback", True)):
            hit1 = 0
            hitk = 0
            rr_sum = 0.0
            for item in self.eval_queries:
                expected = set(item["expected_ids"])
                res = self.search(item["query"], top_k=top_k, force_keyword=force_kw)
                ids = [r.doc_id for r in res]
                if ids and ids[0] in expected:
                    hit1 += 1
                if any(doc_id in expected for doc_id in ids):
                    hitk += 1
                for rank, doc_id in enumerate(ids, start=1):
                    if doc_id in expected:
                        rr_sum += 1.0 / rank
                        break
            total = len(self.eval_queries)
            report[mode_name] = {
                "queries": total,
                "hit_at_1": round(hit1 / total, 4),
                "hit_at_3": round(hitk / total, 4),
                "mrr": round(rr_sum / total, 4),
            }
        return report
