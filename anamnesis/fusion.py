"""Reciprocal rank fusion of several indices; each hit says which indices found it (plan §2.5).

Reviewer guide:
- `rrf` takes named rankings (lists of message_unit_ids, best first) and scores each id
  sum(1 / (k + rank)) with k = 60 and ranks from 1. Ties break on the id, so output is deterministic.
- `found_by` maps each index name to the id's rank in it, so a caller can say "lexical #2, semantic #1".
- `hybrid_search` fuses lexical (FTS5 bm25) with semantic (cosine) when an embedder is given, and is
  lexical only otherwise: the engine stays usable with nothing installed.
- The role partition applies to every index before ranking, never after fusion, so a user-only search
  can't let model text in through one of the indices.
- Structural indices (step 3a part 1, `StructureIndex`) join through `structure=` (plan §2.5):
  - `period=` a specific `Period` ("in March 2026") is a **filter** on every index, applied before its
    `depth` cap (an index is read deeper until `depth` hits pass or it runs out): a unit is kept only if
    its time is in the window; a unit with no known time is dropped, since unknown is not "in March".
  - a fuzzy `Period` ("around last spring") is a **rank signal**: a `time` ranking (in the window first,
    then by distance into the margin) joins the fusion, but only over units a content index (lexical,
    semantic, link) already found, so a time cue can boost a hit and never adds an unrelated one.
  - `link=(kind, value)` adds a `link` ranking of units mentioning that link (by time). It can find
    units by itself: a mention of the PR is a reason to show the unit. A `pr`, `issue` or `ref` link
    matches all three kinds for the same `owner/repo#N`.
  - Each hit's `why` says, per structural index, why it matched ("time: in window", "link: pr x/y#3").
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .embedder import Embedder
from .index import MessageIndex
from .structure import DAY, Period, StructureIndex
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
    why: Dict[str, str] = field(default_factory=dict)  # structural index name -> reason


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


_NUMBERED = ("pr", "issue", "ref")


def hybrid_search(index: MessageIndex, query: str, *, embedder: Optional[Embedder] = None,
                  vectors: Optional[VectorIndex] = None, limit: int = 10, role: Optional[str] = None,
                  active_only: bool = False, depth: int = 50, structure: Optional[StructureIndex] = None,
                  period: Optional[Period] = None, link: Optional[Tuple[str, str]] = None) -> List[FusedHit]:
    """Lexical, plus semantic when `embedder` is given, plus the structural cues, fused by RRF.
    Each index contributes up to `depth` hits; a specific period is applied before that cap."""
    role_filter(role)  # validate early
    if (period is not None or link is not None) and structure is None:
        raise ValueError("period= and link= need structure= (a StructureIndex over the same index)")
    depth = int(depth)
    specific = period is not None and not period.fuzzy

    def in_window(hits, uid_of):
        if not specific:
            return list(hits)
        times = structure.times(uid_of(h) for h in hits)
        return [h for h in hits if times.get(uid_of(h)) is not None
                and period.start <= times[uid_of(h)] < period.end]

    def take(fetch, uid_of):
        """Up to `depth` hits that pass the period filter. Fetches deeper until enough pass or the index
        runs out, so out-of-window matches can't crowd out the in-window ones."""
        n = depth
        while True:
            hits = fetch(n)
            kept = in_window(hits, uid_of)
            if len(kept) >= depth or len(hits) < n or not specific:
                return kept[:depth]
            n *= 4

    rankings: Dict[str, List[str]] = {}
    meta: Dict[str, tuple] = {}
    why: Dict[str, Dict[str, str]] = {}
    lexical = take(lambda n: index.search(query, limit=n, active_only=active_only, highlight=False, role=role),
                   lambda h: h.message_unit_id)
    rankings["lexical"] = [h.message_unit_id for h in lexical]
    for h in lexical:
        meta.setdefault(h.message_unit_id, (h.conversation_id, h.title, h.branch_status, h.author_role, None))
    if embedder is not None:
        vix = vectors or VectorIndex(index)
        semantic = take(lambda n: vix.search(query, embedder, limit=n, role=role, active_only=active_only),
                        lambda h: h.message_unit_id)
        rankings["semantic"] = [h.message_unit_id for h in semantic]
        for h in semantic:
            meta[h.message_unit_id] = (h.conversation_id, h.title, h.branch_status, h.author_role, h.text)
    if link is not None:
        kind, value = link
        # `owner/repo#N` is one number whether a URL said pull or issues or the text left it bare (`ref`),
        # so a numbered link matches all three kinds; otherwise a bare mention would be lost.
        kinds = _NUMBERED if kind in _NUMBERED else (kind,)
        seen: set = set()
        every = []
        for k in kinds:
            for h, _k, _v in structure.links(kind=k, value=value, role=role):
                if h.message_unit_id not in seen and (not active_only or h.branch_status == "active"):
                    seen.add(h.message_unit_id)
                    every.append(h)
        every.sort(key=lambda h: (h.ts is None, h.ts or 0.0, h.message_unit_id))
        found = in_window(every, lambda h: h.message_unit_id)[:depth]
        rankings["link"] = [h.message_unit_id for h in found]
        for h in found:
            meta.setdefault(h.message_unit_id, (h.conversation_id, h.title, h.branch_status, h.author_role, None))
            why.setdefault(h.message_unit_id, {})["link"] = h.why
    if specific:
        for u in meta:  # every hit kept so far is in the window
            why.setdefault(u, {})["time"] = f"time: {period.label}"
    elif period is not None:
        lo, hi = period.widened()
        times = structure.times(meta)
        def distance(ts: float) -> float:
            return max(0.0, period.start - ts, ts - (period.end - 1e-6))  # as in_period
        near = sorted(((distance(ts), ts, u) for u, ts in times.items() if ts is not None and lo <= ts < hi))
        rankings["time"] = [u for _d, _ts, u in near]
        for d, _ts, u in near:
            why.setdefault(u, {})["time"] = ("time: in window" if d == 0
                                             else f"time: {d / DAY:.0f} days outside window")
    out = []
    for uid, score, found in rrf(rankings)[: int(limit)]:
        conv, title, status, role_, text = meta[uid]
        if text is None:
            text = index.text(uid)
        out.append(FusedHit(uid, score, found, conv, title, status, role_, text or "", dict(why.get(uid, {}))))
    return out
