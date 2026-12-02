"""Recurrence index: text that comes back across messages and conversations (memory-agent plan step 3b, part 1).

Deterministic and stdlib only: no model, no download. Like every index, these tables are a cache that is
rebuilt from units (plan §4) and are never hand-edited.

What it finds: repeated *wording* — a block pasted from one conversation into another, a phrase Zach keeps
using, a passage a reply repeats. It does not find the same idea said in different words; that needs the
semantic index (step 2, PR #30) and comes with segments in step 3b part 2. The embedding probe showed the
split: neither embedding method found the copy/paste query, and a near-duplicate pass is what finds it
(experiments/embedding-probe/README.md).

Reviewer guide:
- Text is normalised (NFKC, case-folded, `\\w+` words) and cut into word n-grams ("shingles", n = 5 by
  default). Each shingle is hashed (BLAKE2b, 63 bits). To keep the table small, only shingles whose hash is
  0 modulo `sample` are stored (default 4). The rule is the same for every unit, so two units sharing a
  passage share the same sampled shingles. A passage shorter than about `n + 2 * sample` words may keep
  none and is not found; that is the price of sampling, and `sample=1` keeps every shingle.
- `n` and `sample` are fixed per store and recorded in `meta`; opening a store with other values raises,
  because hashes from different settings never match.
- Re-adding a unit replaces its rows; if a unit id appears twice in one call, the last occurrence wins, as
  in `MessageIndex.add`.
- Every result keeps unit id, conversation, title, role, branch status and time (`RecHit`), so provenance
  survives into fusion (API Kate's review of step 2: a hit without those is blocking).
- Speaker partition (plan §2.1): queries take `role="user"` or `role="reply"` and filter before ranking.
  `_ROLES` mirrors `index.ROLES` from the step 2 PR; fold them together once both are on main.
- Attribution: a user message can contain words an assistant wrote earlier (a paste). `origin()` names the
  earliest unit holding the shared wording and its role, and `why` says "repeats earlier assistant text",
  so a pasted suggestion is never read as the user's own wording (plan §8, P0).
- Shared wording is evidence of repetition, not of agreement or adoption.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from .index import MessageIndex
from .units import ConversationMessageBundle

RECURRENCE_SCHEMA_VERSION = "anamnesis.recurrence-index.v1"
_ROLES = {"user": ("user",), "reply": ("assistant",)}
_WORD = re.compile(r"\w+")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS rec_units (
    message_unit_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, title TEXT NOT NULL,
    author_role TEXT NOT NULL, branch_status TEXT NOT NULL, ts REAL, n_kept INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rec_shingles (message_unit_id TEXT NOT NULL, h INTEGER NOT NULL, gram TEXT NOT NULL,
    pos INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS rec_shingles_h ON rec_shingles(h);
CREATE INDEX IF NOT EXISTS rec_shingles_unit ON rec_shingles(message_unit_id);
"""


@dataclass(frozen=True)
class RecHit:
    message_unit_id: str
    conversation_id: str
    title: str
    author_role: str
    branch_status: str
    ts: Optional[float]
    why: str  # e.g. "recurrence: 9 shared shingles, containment 0.82, other conversation"


@dataclass(frozen=True)
class Phrase:
    gram: str  # the normalised words of one shingle
    conversations: int
    units: int
    first: RecHit  # earliest occurrence; its role says who used the wording first
    hits: Tuple[RecHit, ...]  # every occurrence, by time


def normalise(text: str) -> List[str]:
    return _WORD.findall(unicodedata.normalize("NFKC", text or "").casefold())


def _hash(gram: str) -> int:
    return int.from_bytes(hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest(), "big") >> 1


def shingles(text: str, n: int = 5, sample: int = 4) -> List[Tuple[int, str, int]]:
    """[(hash, gram, word position)] for the kept shingles, first occurrence of each hash only."""
    words = normalise(text)
    out, seen = [], set()
    for i in range(len(words) - n + 1):
        gram = " ".join(words[i:i + n])
        h = _hash(gram)
        if h % sample == 0 and h not in seen:
            seen.add(h)
            out.append((h, gram, i))
    return out


def _ts(value) -> Optional[float]:
    """Epoch seconds from a number or ISO string. Same rule as `structure._ts` in PR #31; fold together once
    both are on main (this PR is based on main, not stacked)."""
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None


class RecurrenceIndex:
    """Shingle tables beside a `MessageIndex`, sharing its SQLite connection."""

    def __init__(self, index: MessageIndex, *, n: int = 5, sample: int = 4) -> None:
        if n < 2 or sample < 1:
            raise ValueError("n must be at least 2 and sample at least 1")
        self.con: sqlite3.Connection = index.con
        self.n, self.sample = n, sample
        settings = f"{RECURRENCE_SCHEMA_VERSION};n={n};sample={sample}"
        with self.con:
            self.con.executescript(_SCHEMA)
            self.con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('recurrence_settings', ?)", (settings,))
        found = self.con.execute("SELECT value FROM meta WHERE key='recurrence_settings'").fetchone()[0]
        if found != settings:
            raise ValueError(f"recurrence store has {found!r}, not {settings!r}; rebuild it")

    def add(self, bundles: Iterable[ConversationMessageBundle]) -> int:
        """Write rows for every unit (a unit without text keeps no shingles). Returns units written."""
        latest: Dict[str, tuple] = {}
        for bundle in bundles:
            for u in bundle.messages:
                latest.pop(u.message_unit_id, None)
                latest[u.message_unit_id] = (bundle, u)
        with self.con:
            for uid, (bundle, u) in latest.items():
                kept = shingles(u.text or "", self.n, self.sample)
                self.con.execute("DELETE FROM rec_units WHERE message_unit_id = ?", (uid,))
                self.con.execute("DELETE FROM rec_shingles WHERE message_unit_id = ?", (uid,))
                self.con.execute("INSERT INTO rec_units VALUES (?, ?, ?, ?, ?, ?, ?)",
                                 (uid, u.conversation_id, bundle.title, u.author_role, u.branch_status.value,
                                  _ts(u.create_time), len(kept)))
                self.con.executemany("INSERT INTO rec_shingles VALUES (?, ?, ?, ?)",
                                     [(uid, h, gram, pos) for h, gram, pos in kept])
        return len(latest)

    _COLS = "u.message_unit_id, u.conversation_id, u.title, u.author_role, u.branch_status, u.ts"

    def _unit(self, uid: str):
        row = self.con.execute(f"SELECT {self._COLS}, u.n_kept FROM rec_units u WHERE u.message_unit_id = ?",
                               (uid,)).fetchone()
        if row is None:
            raise KeyError(uid)
        return row

    @staticmethod
    def _role_clause(role: Optional[str]) -> Tuple[str, list]:
        if role is None:
            return "", []
        if role not in _ROLES:
            raise ValueError(f"role must be one of {sorted(_ROLES)} or None, not {role!r}")
        roles = _ROLES[role]
        return f" AND u.author_role IN ({','.join('?' * len(roles))})", list(roles)

    def near_duplicates(self, uid: str, *, role: Optional[str] = None, min_shared: int = 2,
                        min_containment: float = 0.3, other_conversations: bool = False,
                        limit: int = 20) -> List[RecHit]:
        """Units sharing wording with `uid`, most contained first.

        Containment is shared kept shingles over the smaller unit's kept shingles, so a short paste inside a
        long message still scores high. `other_conversations=True` drops same-conversation matches (edits and
        regenerated branches repeat their sibling's text).
        """
        me = self._unit(uid)
        if me[6] == 0:
            return []
        clause, params = self._role_clause(role)
        if other_conversations:
            clause, params = clause + " AND u.conversation_id != ?", params + [me[1]]
        rows = self.con.execute(
            f"SELECT {self._COLS}, u.n_kept, COUNT(DISTINCT o.h) AS shared"
            " FROM rec_shingles m JOIN rec_shingles o ON o.h = m.h AND o.message_unit_id != m.message_unit_id"
            " JOIN rec_units u ON u.message_unit_id = o.message_unit_id"
            f" WHERE m.message_unit_id = ?{clause} GROUP BY u.message_unit_id",
            [uid, *params]).fetchall()
        scored = []
        for r in rows:
            shared = r[7]
            containment = shared / max(1, min(me[6], r[6]))
            if shared >= min_shared and containment >= min_containment:
                scored.append((containment, shared, r))
        scored.sort(key=lambda s: (-s[0], -s[1], s[2][5] if s[2][5] is not None else float("inf"), s[2][0]))
        out = []
        for containment, shared, r in scored[:limit]:
            where = "same conversation" if r[1] == me[1] else "other conversation"
            out.append(RecHit(*r[:6], f"recurrence: {shared} shared shingles, containment {containment:.2f}, {where}"))
        return out

    def origin(self, uid: str, **kwargs) -> Optional[RecHit]:
        """The earliest unit (strictly before `uid`) that shares its wording, or None.

        `why` names the origin's role, e.g. "recurrence: repeats earlier assistant text (…)", so a user message
        that pastes an assistant's words is attributed to the assistant, not to the user.
        """
        me = self._unit(uid)
        if me[5] is None:
            return None
        earlier = [h for h in self.near_duplicates(uid, limit=10 ** 6, **kwargs) if h.ts is not None and h.ts < me[5]]
        if not earlier:
            return None
        first = min(earlier, key=lambda h: (h.ts, h.message_unit_id))
        return RecHit(*[getattr(first, f) for f in ("message_unit_id", "conversation_id", "title", "author_role",
                                                       "branch_status", "ts")],
                      f"recurrence: repeats earlier {first.author_role} text ({first.why.removeprefix('recurrence: ')})")

    def phrases(self, *, min_conversations: int = 3, role: Optional[str] = None, active_only: bool = False,
                limit: int = 50) -> List[Phrase]:
        """Wordings (kept shingles) that recur across at least `min_conversations` conversations.

        Most widespread first. Overlapping shingles of one longer passage are reported separately; callers
        that want passages group them by the units they share.
        """
        clause, params = self._role_clause(role)
        if active_only:
            clause += " AND u.branch_status = 'active'"
        heads = self.con.execute(
            "SELECT s.h, MIN(s.gram), COUNT(DISTINCT u.conversation_id) AS nc, COUNT(DISTINCT u.message_unit_id)"
            " FROM rec_shingles s JOIN rec_units u USING (message_unit_id)"
            f" WHERE 1 = 1{clause} GROUP BY s.h HAVING nc >= ? ORDER BY nc DESC, MIN(u.ts), s.h LIMIT ?",
            [*params, int(min_conversations), int(limit)]).fetchall()
        out = []
        for h, gram, nc, nu in heads:
            rows = self.con.execute(
                f"SELECT DISTINCT {self._COLS} FROM rec_shingles s JOIN rec_units u USING (message_unit_id)"
                f" WHERE s.h = ?{clause} ORDER BY u.ts IS NULL, u.ts, u.message_unit_id", [h, *params]).fetchall()
            hits = tuple(RecHit(*r, f"recurrence: phrase \"{gram}\" in {nc} conversations") for r in rows)
            out.append(Phrase(gram, nc, nu, hits[0], hits))
        return out
