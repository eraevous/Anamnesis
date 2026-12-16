"""Semantic index: one vector per message unit, stored beside the FTS index (memory-agent plan step 2).

Reviewer guide:
- Vectors live in the same SQLite file as `MessageIndex` (tables `vectors` and a `meta` row), so the
  index stays one rebuildable cache built from units, never hand-edited.
- Every row carries `model_id` and `dim` (R-MEM-6). A search uses only the rows of the embedder it is
  given; a model that indexed nothing finds nothing rather than comparing across models.
- Speaker and role is a partition, not a separate index (plan §2.1): `role="user"` searches only the
  user's turns, `role="reply"` only assistant turns, `None` all of them. Model text is never mixed into
  a user-only search.
- `add` skips a unit whose `content_hash` already has a vector for this model, so re-adding is cheap;
  when one unit id occurs twice in the input, the last occurrence wins (as in `MessageIndex.add`).
- A search uses a vector only when its `content_hash` matches the unit's current text; a stale vector
  (the unit's text changed and this model wasn't re-run) is ignored, not scored against new text.
- Search is exact cosine over float32 blobs: NumPy when it is installed (the embedders need it anyway),
  pure Python otherwise. Both give the same ranking (tests check). No FAISS or sqlite-vec.
"""
from __future__ import annotations

import hashlib
import importlib
import math
from array import array
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence

from .embedder import Embedder
from .index import ROLES, MessageIndex
from .units import BranchStatus, ConversationMessageBundle

VECTOR_SCHEMA_VERSION = "anamnesis.vectors.v1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS vectors (
    message_unit_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    content_hash TEXT,
    vec BLOB NOT NULL,
    PRIMARY KEY (message_unit_id, model_id)
);
"""


@dataclass(frozen=True)
class VectorHit:
    message_unit_id: str
    conversation_id: str
    title: str
    branch_status: str
    author_role: str
    text: str
    score: float  # cosine similarity
    model_id: str


def _pack(vec: Sequence[float]) -> bytes:
    return array("f", vec).tobytes()


def _unpack(blob: bytes) -> array:
    out = array("f")
    out.frombytes(blob)
    return out


def _numpy():
    try:
        return importlib.import_module("numpy")
    except ImportError:
        return None


def role_filter(role: Optional[str]) -> Optional[tuple]:
    if role is None:
        return None
    if role not in ROLES:
        raise ValueError(f"role must be one of {sorted(ROLES)} or None, not {role!r}")
    return ROLES[role]


def text_fingerprint(content_hash: Optional[str], text: str) -> str:
    """What a vector was made from: the unit's `content_hash` when it has one, else a digest of the text.
    Never NULL, so a unit without a hash whose text changes can't match its old vector."""
    if content_hash:
        return content_hash
    return "text-sha256:" + hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


class VectorIndex:
    """Vectors for the units of one `MessageIndex`, in the same database."""

    def __init__(self, index: MessageIndex) -> None:
        self.index = index
        self.con = index.con
        with self.con:
            self.con.executescript(_SCHEMA)
            self.con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('vector_schema_version', ?)",
                             (VECTOR_SCHEMA_VERSION,))
        found = self.con.execute("SELECT value FROM meta WHERE key='vector_schema_version'").fetchone()[0]
        if found != VECTOR_SCHEMA_VERSION:
            raise ValueError(f"vector schema {found!r} is not {VECTOR_SCHEMA_VERSION!r}; rebuild the index")

    def add(self, bundles: Iterable[ConversationMessageBundle], embedder: Embedder, *, batch: int = 256) -> int:
        """Embed every unit with text that has no vector for this model and content. Returns vectors written.

        Units must already be in the `MessageIndex` (search joins on it for text and metadata)."""
        # The last occurrence of a unit id wins, as in MessageIndex.add, before the cached-hash check.
        latest = {}
        for bundle in bundles:
            for unit in bundle.messages:
                latest.pop(unit.message_unit_id, None)
                latest[unit.message_unit_id] = unit
        todo = []
        for unit in latest.values():
            if not unit.text:
                continue
            row = self.con.execute(
                "SELECT content_hash FROM vectors WHERE message_unit_id = ? AND model_id = ?",
                (unit.message_unit_id, embedder.model_id),
            ).fetchone()
            if row and row[0] == text_fingerprint(unit.content_hash, unit.text):
                continue
            todo.append(unit)
        written = 0
        for start in range(0, len(todo), batch):
            chunk = todo[start:start + batch]
            vecs = embedder.embed([u.text for u in chunk])
            if len(vecs) != len(chunk):
                raise ValueError(f"{embedder.model_id} returned {len(vecs)} vectors for {len(chunk)} texts")
            with self.con:
                for unit, vec in zip(chunk, vecs):
                    if len(vec) != embedder.dim:
                        raise ValueError(f"{embedder.model_id} returned dim {len(vec)}, expected {embedder.dim}")
                    self.con.execute(
                        "INSERT OR REPLACE INTO vectors(message_unit_id, model_id, dim, content_hash, vec)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (unit.message_unit_id, embedder.model_id, embedder.dim,
                         text_fingerprint(unit.content_hash, unit.text), _pack(vec)),
                    )
                    written += 1
        return written

    def count(self, model_id: Optional[str] = None) -> int:
        if model_id is None:
            return self.con.execute("SELECT count(*) FROM vectors").fetchone()[0]
        return self.con.execute("SELECT count(*) FROM vectors WHERE model_id = ?", (model_id,)).fetchone()[0]

    def models(self) -> List[str]:
        return [r[0] for r in self.con.execute("SELECT DISTINCT model_id FROM vectors ORDER BY model_id")]

    def search(self, query: str, embedder: Embedder, *, limit: int = 10, role: Optional[str] = None,
               active_only: bool = False) -> List[VectorHit]:
        """Units ranked by cosine similarity to `query`, using only this embedder's vectors."""
        roles = role_filter(role)
        if not query.strip():
            return []
        sql = ("SELECT v.message_unit_id, u.conversation_id, u.title, u.branch_status, u.author_role,"
               " f.text, v.vec, v.content_hash, u.content_hash FROM vectors v"
               " JOIN units u ON u.message_unit_id = v.message_unit_id"
               " JOIN units_fts f ON f.rowid = u.rowid WHERE v.model_id = ? AND v.dim = ?")
        params: list = [embedder.model_id, embedder.dim]
        if roles:
            sql += f" AND u.author_role IN ({','.join('?' * len(roles))})"
            params.extend(roles)
        if active_only:
            sql += " AND u.branch_status = ?"
            params.append(BranchStatus.ACTIVE.value)
        # a vector made from an older version of the unit's text is stale: never use it
        rows = [r for r in self.con.execute(sql, params).fetchall() if r[7] == text_fingerprint(r[8], r[5])]
        if not rows:
            return []
        q = embedder.embed([query])[0]
        scores = _cosines(q, [r[6] for r in rows])
        ranked = sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i][0]))[: int(limit)]
        return [VectorHit(rows[i][0], rows[i][1], rows[i][2], rows[i][3], rows[i][4], rows[i][5],
                          float(scores[i]), embedder.model_id) for i in ranked]


def _cosines(query: Sequence[float], blobs: List[bytes]) -> List[float]:
    np = _numpy()
    if np is not None:
        mat = np.frombuffer(b"".join(blobs), dtype=np.float32).reshape(len(blobs), -1)
        q = np.asarray(query, dtype=np.float32)
        denom = np.linalg.norm(mat, axis=1) * (np.linalg.norm(q) or 1.0)
        denom[denom == 0] = 1.0
        return (mat @ q / denom).tolist()
    return _cosines_pure(query, blobs)


def _cosines_pure(query: Sequence[float], blobs: List[bytes]) -> List[float]:
    qn = math.sqrt(sum(x * x for x in query)) or 1.0
    out = []
    for blob in blobs:
        v = _unpack(blob)
        vn = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append(sum(a * b for a, b in zip(query, v)) / (qn * vn))
    return out
