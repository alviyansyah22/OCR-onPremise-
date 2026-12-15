"""100% Offline Lightweight TF-IDF + Cosine ML Document Classifier & Few-Shot RAG Retriever.

- Zero external ML packages required (pure Python stdlib math + collections, <5ms CPU).
- Automatically trains from verified / human-edited Golden Documents stored in PostgreSQL
  (ocr_documents), weighting human-edited documents 2.0x higher.
- Powers BOTH:
  1. Point 2: Hybrid Offline ML Classification (combined with word-boundary keywords in enterprise.py)
  2. Point 3: Local Few-Shot RAG retrieval (finds the 1 most similar verified document of the same
     class to guide Ollama qwen2.5:1.5b on unstructured/complex documents).
"""

from __future__ import annotations

import math
import re
import threading
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.db import get_golden_training_documents

_LOCK = threading.Lock()

_STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "untuk", "ini", "itu", "pada", "dengan",
    "atau", "adalah", "sebagai", "oleh", "dalam", "atas", "tersebut", "akan",
    "telah", "sudah", "tidak", "bukan", "the", "and", "for", "with", "from",
    "this", "that", "are", "was", "were", "rp", "idr", "usd", "pt", "cv", "tbk",
    "jl", "jalan", "no", "rt", "rw", "kel", "kec", "kota", "kab", "jakarta",
    "indonesia", "barat", "timur", "utara", "selatan", "pusat", "bekasi",
}


def _tokenize(text: str) -> List[str]:
    """Extract clean lowercase alphabetic unigrams + bigrams (skipping pure numbers & stopwords)."""
    raw_words = re.findall(r"[a-z]{2,24}", (text or "").lower())
    words = [w for w in raw_words if w not in _STOPWORDS]
    if not words:
        return []
    tokens = list(words)
    for i in range(len(words) - 1):
        tokens.append(f"{words[i]}_{words[i + 1]}")
    return tokens


def _l2_normalize(vec: Dict[str, float]) -> Dict[str, float]:
    norm = math.sqrt(sum(v * v for v in vec.values()))
    if norm <= 1e-12:
        return {}
    return {k: v / norm for k, v in vec.items()}


def _cosine(a: Dict[str, float], b: Dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b[k] for k, v in a.items() if k in b)


class _OfflineTFIDFModel:
    def __init__(self) -> None:
        self.idf: Dict[str, float] = {}
        self.class_centroids: Dict[str, Dict[str, float]] = {}
        self.class_counts: Dict[str, int] = {}
        self.total_docs: int = 0
        self.trained_at: Optional[str] = None
        self.is_ready: bool = False

    def fit(self, docs: List[Dict[str, Any]]) -> Dict[str, Any]:
        self.idf = {}
        self.class_centroids = {}
        self.class_counts = {}
        self.total_docs = 0

        tokenized_docs: List[Tuple[str, List[str], float]] = []
        df: Counter = Counter()

        for d in docs:
            dtype = str(d.get("doc_type") or "").strip().lower()
            txt = str(d.get("full_text") or "")
            if not dtype or dtype in ("general", "table", "handwriting"):
                continue
            toks = _tokenize(txt)
            if len(toks) < 3:
                continue
            weight = 2.0 if d.get("is_edited") else 1.0
            tokenized_docs.append((dtype, toks, weight))
            for uniq_tok in set(toks):
                df[uniq_tok] += 1

        n_docs = len(tokenized_docs)
        self.total_docs = n_docs
        self.trained_at = datetime.now(timezone.utc).isoformat()
        if n_docs < 2:
            self.is_ready = False
            return self.status()

        # Smooth IDF
        self.idf = {
            tok: math.log((n_docs + 1.0) / (cnt + 1.0)) + 1.0
            for tok, cnt in df.items()
        }

        sums: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
        counts: Counter = Counter()

        for dtype, toks, weight in tokenized_docs:
            tf = Counter(toks)
            doc_vec = _l2_normalize({t: (1.0 + math.log(c)) * self.idf.get(t, 1.0) for t, c in tf.items()})
            for t, val in doc_vec.items():
                sums[dtype][t] += val * weight
            counts[dtype] += 1

        self.class_counts = dict(counts)
        self.class_centroids = {
            dtype: _l2_normalize(dict(vec))
            for dtype, vec in sums.items()
        }
        self.is_ready = len(self.class_centroids) >= 1
        return self.status()

    def vectorize(self, text: str) -> Dict[str, float]:
        toks = _tokenize(text)
        if not toks:
            return {}
        tf = Counter(toks)
        return _l2_normalize({t: (1.0 + math.log(c)) * self.idf.get(t, 1.0) for t, c in tf.items()})

    def predict(self, text: str) -> Tuple[Optional[str], float, Dict[str, float]]:
        if not self.is_ready:
            return None, 0.0, {}
        vec = self.vectorize(text)
        if not vec:
            return None, 0.0, {}
        scores = {
            dtype: round(_cosine(vec, centroid), 4)
            for dtype, centroid in self.class_centroids.items()
        }
        if not scores:
            return None, 0.0, {}
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best_cls, best_score = ranked[0]
        top3 = dict(ranked[:3])
        return best_cls, best_score, top3

    def status(self) -> Dict[str, Any]:
        return {
            "ready": self.is_ready,
            "total_golden_docs": self.total_docs,
            "class_counts": self.class_counts,
            "vocab_size": len(self.idf),
            "trained_at": self.trained_at,
        }


_MODEL = _OfflineTFIDFModel()
_DIRTY = True


def invalidate_ml_classifier_cache() -> None:
    global _DIRTY
    with _LOCK:
        _DIRTY = True


import time as _time
from datetime import datetime as _dt, timezone as _tz

_AUTO_RETRAIN_STATE: Dict[str, Any] = {
    "auto_retrain_enabled": True,
    "auto_retrain_count": 0,
    "last_auto_retrain_at": None,
    "last_trigger_reason": None,
    "_last_ts": 0.0,
}


def retrain_ml_classifier(reason: str = "manual") -> Dict[str, Any]:
    global _DIRTY
    with _LOCK:
        try:
            docs = get_golden_training_documents(doc_type=None, limit=300)
        except Exception:
            docs = []
        info = _MODEL.fit(docs)
        _DIRTY = False
        if reason != "manual":
            _AUTO_RETRAIN_STATE["auto_retrain_count"] += 1
            _AUTO_RETRAIN_STATE["last_auto_retrain_at"] = _dt.now(_tz.utc).isoformat()
            _AUTO_RETRAIN_STATE["last_trigger_reason"] = reason
            _AUTO_RETRAIN_STATE["_last_ts"] = _time.time()
        return info


def trigger_auto_retrain_async(reason: str = "correction", min_cooldown_sec: float = 15.0) -> bool:
    """Self-Improving Active Learning: retrain local TF-IDF ML model in background thread."""
    invalidate_ml_classifier_cache()
    now = _time.time()
    if (now - float(_AUTO_RETRAIN_STATE.get("_last_ts") or 0.0)) < min_cooldown_sec:
        return False
    _AUTO_RETRAIN_STATE["_last_ts"] = now

    def _worker() -> None:
        try:
            retrain_ml_classifier(reason=reason)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True, name="ml-auto-retrain").start()
    return True


def get_ml_classifier_status() -> Dict[str, Any]:
    with _LOCK:
        if _DIRTY:
            try:
                docs = get_golden_training_documents(doc_type=None, limit=300)
                _MODEL.fit(docs)
            except Exception:
                pass
        st = _MODEL.status()
        st.update(
            {
                "auto_retrain_enabled": _AUTO_RETRAIN_STATE["auto_retrain_enabled"],
                "auto_retrain_count": _AUTO_RETRAIN_STATE["auto_retrain_count"],
                "last_auto_retrain_at": _AUTO_RETRAIN_STATE["last_auto_retrain_at"],
                "last_trigger_reason": _AUTO_RETRAIN_STATE["last_trigger_reason"],
            }
        )
        return st


def predict_doc_class_ml(full_text: str) -> Tuple[Optional[str], float, Dict[str, float]]:
    """Predict document class using the local offline TF-IDF centroid model (<5ms CPU)."""
    global _DIRTY
    with _LOCK:
        if _DIRTY:
            try:
                docs = get_golden_training_documents(doc_type=None, limit=300)
                _MODEL.fit(docs)
            except Exception:
                pass
            _DIRTY = False
        return _MODEL.predict(full_text)


def find_best_few_shot_example(
    doc_type: str,
    full_text: str,
    exclude_doc_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Point 3 (Local Few-Shot RAG):
    Find the 1 most similar verified/edited Golden Document of the same doc_type in PostgreSQL
    using fast TF-IDF cosine similarity so Ollama qwen2.5:1.5b gets a real in-domain example!
    """
    try:
        candidates = get_golden_training_documents(doc_type=doc_type, limit=60)
    except Exception:
        return None
    if not candidates:
        return None

    q_toks = _tokenize(full_text)
    if not q_toks:
        return None
    q_vec = _l2_normalize({t: 1.0 + math.log(c) for t, c in Counter(q_toks).items()})

    best_doc = None
    best_sim = -1.0

    for cand in candidates:
        if exclude_doc_id and str(cand.get("id")) == str(exclude_doc_id):
            continue
        struct = cand.get("structured_data") or {}
        fields = struct.get("fields") if isinstance(struct, dict) else None
        if not isinstance(fields, dict):
            continue
        filled = {k: str(v).strip() for k, v in fields.items() if v is not None and str(v).strip()}
        if len(filled) < 2:
            continue

        c_toks = _tokenize(str(cand.get("full_text") or ""))
        if not c_toks:
            continue
        c_vec = _l2_normalize({t: 1.0 + math.log(c) for t, c in Counter(c_toks).items()})
        sim = _cosine(q_vec, c_vec)
        # Prefer human-edited Golden examples
        if cand.get("is_edited"):
            sim += 0.12
        if sim > best_sim:
            best_sim = sim
            best_doc = {
                "document_id": cand.get("id"),
                "full_text": str(cand.get("full_text") or ""),
                "fields": filled,
                "similarity": round(min(1.0, sim), 3),
                "is_edited": bool(cand.get("is_edited")),
            }

    return best_doc if best_doc and best_sim >= 0.08 else None
