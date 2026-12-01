"""Reciprocal rank fusion of several indices; each hit says which indices found it (plan §2.5).

Reviewer guide:
- `rrf` takes named rankings (lists of message_unit_ids, best first) and scores each id
  sum(1 / (k + rank)) with k = 60 and ranks from 1. Ties break on the id, so output is deterministic.
- `found_by` maps each index name to the id's rank in it, so a caller can say "lexical #2, semantic #1".
- `hybrid_search` fuses lexical (FTS5 bm25) with semantic (cosine) when an embedder is given, and is
  lexical only otherwise: the engine stays usable with nothing installed.
- The role partition applies to every index before ranking, never after fusion, so a user-only search
  can't let model text in through one of the indices.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence

from .embedder import Embedder
from .index import MessageIndex
from .vectors import VectorIndex, role_filter

RRF_K = 60


@dataclass(frozen=True)
class FusedHit:
    message_unit_id: str
    score: float
    found_by: Dict[str, int]  # index name -> rank (1 = best) in that index
    conversation_id: str = ""
    title: str = ""
    branch_status: str = ""
    author_role: str = ""
    text: str = ""


def rrf(rankings: Mapping[str, Sequence[str]], *, k: int = RRF_K) -> List[tuple]:
    """[(id, score, {index: rank})] best first."""
    scores: Dict[str, float] = {}
    found: Dict[str, Dict[str, int]] = {}
    for name, ids in rankings.items():
        seen = set()
        rank = 0
        for uid in ids:
            if uid in seen:
                continue
            seen.add(uid)
            rank += 1
            scores[uid] = scores.get(uid, 0.0) + 1.0 / (k + rank)
            found.setdefault(uid, {})[name] = rank
    return [(uid, scores[uid], found[uid]) for uid in sorted(scores, key=lambda u: (-scores[u], u))]


def hybrid_search(index: MessageIndex, query: str, *, embedder: Optional[Embedder] = None,
                  vectors: Optional[VectorIndex] = None, limit: int = 10, role: Optional[str] = None,
                  active_only: bool = False, depth: int = 50) -> List[FusedHit]:
    """Lexical, plus semantic when `embedder` is given, fused by RRF. `depth` hits are taken from each index."""
    role_filter(role)  # validate early
    rankings: Dict[str, List[str]] = {}
    meta: Dict[str, tuple] = {}
    lexical = index.search(query, limit=depth, active_only=active_only, highlight=False, role=role)
    rankings["lexical"] = [h.message_unit_id for h in lexical]
    for h in lexical:
        meta.setdefault(h.message_unit_id, (h.conversation_id, h.title, h.branch_status, h.author_role, None))
    if embedder is not None:
        vix = vectors or VectorIndex(index)
        semantic = vix.search(query, embedder, limit=depth, role=role, active_only=active_only)
        rankings["semantic"] = [h.message_unit_id for h in semantic]
        for h in semantic:
            meta[h.message_unit_id] = (h.conversation_id, h.title, h.branch_status, h.author_role, h.text)
    out = []
    for uid, score, found in rrf(rankings)[: int(limit)]:
        conv, title, status, role_, text = meta[uid]
        if text is None:
            text = index.text(uid)
        out.append(FusedHit(uid, score, found, conv, title, status, role_, text or ""))
    return out
