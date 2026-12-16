"""Structural indices: time, thread structure, and artifacts and links (memory-agent plan step 3a, part 1).

Deterministic and stdlib only: no model, no download. Like every index, these tables are a cache
rebuilt from units (plan §4) and are never hand-edited.

Reviewer guide:
- `StructureIndex` keeps two tables in the same SQLite file as the FTS index: `struct_units` (one row
  per unit, with or without text: time, parent unit, depth, branch status, role) and `struct_links`
  (one row per link found in a unit's text). Re-adding a unit replaces its rows; if a unit id appears
  twice in one call, the last occurrence wins, as in `MessageIndex.add`.
- Every result is a `StructHit` that keeps the unit id, conversation, title, role and branch status,
  so provenance survives into fusion (API Kate's review of step 2: a hit without those is blocking).
- Speaker partition (plan §2.1): every query takes `role="user"` or `role="reply"` and filters before
  ranking. `_ROLES` mirrors `index.ROLES` from the step 2 PR; fold them together once both are on main.
- Time: `parse_period` turns a phrase into a UTC window. A plain phrase ("in March 2026") is a filter;
  a hedged one ("around last spring") is fuzzy, widened by a margin and ranked by distance to the
  window (plan §2.5). Seasons are northern-hemisphere meteorological seasons.
- Thread structure: parent links walk through nodes that carry no message (`skipped_node_parents`), so
  a unit's parent is the nearest ancestor unit. `siblings` are the other children of the same parent,
  i.e. alternate branches.
- Links: URLs, GitHub pull requests, issues and repositories (from URLs and from `owner/repo#N`), and
  file paths with a known extension. Regexes only; a link is a mention, not proof the thing exists.
"""
from __future__ import annotations

import calendar
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from .index import MessageIndex
from .units import ConversationMessageBundle

STRUCTURE_SCHEMA_VERSION = "anamnesis.structure-index.v1"
_ROLES = {"user": ("user",), "reply": ("assistant",)}
DAY = 86400.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS struct_units (
    message_unit_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, title TEXT NOT NULL,
    author_role TEXT NOT NULL, branch_status TEXT NOT NULL, ts REAL, parent_unit_id TEXT,
    depth INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS struct_units_ts ON struct_units(ts);
CREATE INDEX IF NOT EXISTS struct_units_parent ON struct_units(parent_unit_id);
CREATE TABLE IF NOT EXISTS struct_links (message_unit_id TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS struct_links_kv ON struct_links(kind, value);
CREATE INDEX IF NOT EXISTS struct_links_unit ON struct_links(message_unit_id);
"""


@dataclass(frozen=True)
class StructHit:
    message_unit_id: str
    conversation_id: str
    title: str
    author_role: str
    branch_status: str
    ts: Optional[float]
    why: str  # e.g. "time: in window", "time: 12 days outside window", "link: pr eraevous/x#3"


@dataclass(frozen=True)
class Period:
    start: float  # UTC epoch seconds, inclusive
    end: float  # exclusive
    fuzzy: bool
    label: str

    def widened(self) -> Tuple[float, float]:
        """The window searched for a fuzzy period: half its length each side, at least 7 days."""
        margin = max((self.end - self.start) / 2, 7 * DAY) if self.fuzzy else 0.0
        return self.start - margin, self.end + margin


def _role_clause(role: Optional[str]) -> Tuple[str, list]:
    if role is None:
        return "", []
    if role not in _ROLES:
        raise ValueError(f"role must be one of {sorted(_ROLES)} or None, not {role!r}")
    roles = _ROLES[role]
    return f" AND u.author_role IN ({','.join('?' * len(roles))})", list(roles)


def _ts(value) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
        if when.tzinfo is None:  # a naive timestamp is UTC, never the host's zone, so rebuilds agree
            when = when.replace(tzinfo=timezone.utc)
        return when.timestamp()


# ---- links -------------------------------------------------------------------------------------
_URL = re.compile(r"https?://[^\s<>\"'`]+", re.I)
_GH = re.compile(r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)(?:/(pull|issues)/(\d+))?", re.I)
_REF = re.compile(r"(?<![\w/.-])([A-Za-z0-9][\w.-]*/[\w.-]+)#(\d+)\b")
_FILE = re.compile(r"(?<![\w/.@~-])((?:~?/)?(?:[\w.-]+/)*[\w.-]+\.(?:py|md|json|jsonl|toml|ya?ml|txt|csv|tsv|js|ts|sh|sql|html|ipynb))\b")


_CLOSERS = {")": "(", "]": "[", "}": "{"}


def _trim_url(url: str) -> str:
    """Drop trailing punctuation, but a closing bracket only when it has no partner inside the URL, so
    `.../Python_(programming_language)` and `http://[::1]` keep theirs and `(see https://x.org/a)` loses it."""
    while url:
        last = url[-1]
        if last in ".,;:!?'\"":
            url = url[:-1]
        elif last in _CLOSERS and url.count(last) > url.count(_CLOSERS[last]):
            url = url[:-1]
        else:
            break
    return url


def extract_links(text: str) -> List[Tuple[str, str]]:
    """[(kind, value)] in order of appearance, without duplicates. Kinds: url, repo, pr, issue, ref, file."""
    out: List[Tuple[str, str]] = []

    def put(kind: str, value: str) -> None:
        if (kind, value) not in out:
            out.append((kind, value))

    for m in _URL.finditer(text or ""):
        url = _trim_url(m.group(0))
        put("url", url)
        gh = _GH.match(url)
        if gh:
            owner, repo = gh.group(1), gh.group(2).removesuffix(".git")
            put("repo", f"{owner}/{repo}".lower())
            if gh.group(3):
                put("pr" if gh.group(3).lower() == "pull" else "issue", f"{owner}/{repo}#{gh.group(4)}".lower())
    rest = _URL.sub(" ", text or "")
    for m in _REF.finditer(rest):
        put("repo", m.group(1).lower())
        put("ref", f"{m.group(1)}#{m.group(2)}".lower())  # PR or issue: the text doesn't say which
    for m in _FILE.finditer(rest):
        put("file", m.group(1))
    return out


# ---- time phrases ------------------------------------------------------------------------------
_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_SEASONS = {"spring": 3, "summer": 6, "autumn": 9, "fall": 9, "winter": 12}  # first month; 3 months long
_HEDGES = re.compile(r"\b(around|about|roughly|sometime|some time|maybe|i think|probably|ish|or so)\b", re.I)


def _utc(y: int, m: int, d: int = 1) -> float:
    return datetime(y, m, d, tzinfo=timezone.utc).timestamp()


def _month_span(y: int, m: int, n: int = 1) -> Tuple[float, float]:
    ey, em = y + (m - 1 + n) // 12, (m - 1 + n) % 12 + 1
    return _utc(y, m), _utc(ey, em)


def parse_period(phrase: str, *, now: datetime) -> Optional[Period]:
    """A UTC window for a time phrase, or None if it names no time. `now` must be timezone-aware."""
    text = phrase.lower()
    fuzzy = bool(_HEDGES.search(text))
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)  # derive calendar fields from the UTC instant, not the local date
    today = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

    def made(span: Tuple[float, float], label: str) -> Period:
        return Period(span[0], span[1], fuzzy, label)

    # A date-shaped string that is no calendar date ("ticket 2026-13", "2026-02-30") is skipped, not fatal.
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        try:
            start = _utc(*map(int, m.groups()))
        except ValueError:
            continue
        return made((start, start + DAY), m.group(0))
    for m in re.finditer(r"\b(\d{4})-(\d{2})\b(?!-\d)", text):
        if 1 <= int(m.group(2)) <= 12 and int(m.group(1)) >= 1:
            return made(_month_span(int(m.group(1)), int(m.group(2))), m.group(0))
    # "fall" is also an ordinary verb ("fall back to lexical search"): alone it counts only after "in", "the",
    # "during" etc. or before a year. An ambiguous match is skipped and the scan goes on, as for months.
    for m in re.finditer(r"\b(this|last)\s+(spring|summer|autumn|fall|winter)\b|\b(spring|summer|autumn|fall|winter)(?:\s+(?:of\s+)?(\d{4}))?\b", text):
        which, season = (m.group(1), m.group(2)) if m.group(2) else (None, m.group(3))
        if season == "fall" and not which and not m.group(4) and not re.search(
                r"\b(in|during|of|the|early|late|mid|next)\s+$", text[: m.start()]):
            continue
        first = _SEASONS[season]
        if m.group(4):
            y = int(m.group(4))
        else:  # the most recent such season that has started; "last" goes one further back if we're in it
            y = now.year if now.month >= first else now.year - 1
            if which == "last" and now.timestamp() < _month_span(y, first, 3)[1]:
                y -= 1
        return made(_month_span(y, first, 3), m.group(0))
    # "may", "mar" and "march" are also ordinary words: alone they count only right after "in", "during"
    # etc. An ambiguous match is skipped and the scan goes on, so "I may have said it in June" finds June.
    for m in re.finditer(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b(?![-/])\.?(?:\s+(\d{4}))?", text):
        before = text[: m.start()]
        if m.group(1) in ("may", "mar", "march") and not m.group(2) and not re.search(
                r"\b(in|during|of|last|early|late|mid)\s+$", before):
            continue
        mo = _MONTHS[m.group(1)]
        y = int(m.group(2)) if m.group(2) else (now.year if mo <= now.month else now.year - 1)
        if not m.group(2) and mo == now.month and re.search(r"\blast\s+$", before):
            y -= 1  # "last December" in December is a year back, as "last winter" is
        return made(_month_span(y, mo), m.group(0))
    if "last month" in text:
        y, mo = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
        return made(_month_span(y, mo), "last month")
    if "last year" in text:
        return made((_utc(now.year - 1, 1), _utc(now.year, 1)), "last year")
    for key, (back, length) in {"yesterday": (1, 1), "last week": (7, 7)}.items():
        if key in text:
            start = (today - timedelta(days=back)).timestamp()
            return made((start, start + length * DAY), key)
    m = re.search(r"\b(\d+|a|an|a few|a couple of)\s+(day|week|month|year)s?\s+ago\b", text)
    if m:
        n = {"a": 1, "an": 1, "a few": 3, "a couple of": 2}.get(m.group(1)) or int(m.group(1))
        unit = {"day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)]
        centre = (today - timedelta(days=n * unit)).timestamp()
        half = max(unit * DAY / 2, DAY)
        return Period(centre - half, centre + half, True, m.group(0))  # "ago" is always approximate
    return None


# ---- the index ---------------------------------------------------------------------------------
class StructureIndex:
    """Time, thread and link tables beside a `MessageIndex`, sharing its SQLite connection."""

    def __init__(self, index: MessageIndex) -> None:
        self.con: sqlite3.Connection = index.con
        with self.con:
            self.con.executescript(_SCHEMA)
            self.con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('structure_schema_version', ?)",
                             (STRUCTURE_SCHEMA_VERSION,))
        found = self.con.execute("SELECT value FROM meta WHERE key='structure_schema_version'").fetchone()[0]
        if found != STRUCTURE_SCHEMA_VERSION:
            raise ValueError(f"structure schema {found!r} is not {STRUCTURE_SCHEMA_VERSION!r}; rebuild it")

    def add(self, bundles: Iterable[ConversationMessageBundle]) -> int:
        """Write rows for every unit (text or not). Returns units written."""
        latest: Dict[str, tuple] = {}
        for bundle in bundles:
            by_node = {u.node_id: u for u in bundle.messages}

            def parent_unit(node: Optional[str]) -> Optional[str]:
                seen = set()
                while node is not None and node not in seen:
                    seen.add(node)
                    if node in by_node:
                        return by_node[node].message_unit_id
                    node = bundle.skipped_node_parents.get(node)
                return None

            for u in bundle.messages:
                latest.pop(u.message_unit_id, None)  # last occurrence wins, and keeps its position
                latest[u.message_unit_id] = (bundle, u, parent_unit(u.parent_node_id))
        depth: Dict[str, int] = {}

        def depth_of(uid: str, parent: Optional[str]) -> int:
            """Ancestors above `uid`. Walks up only to the first ancestor with a known depth and caches the
            whole walked chain, so a linear thread is indexed in linear time."""
            if uid in depth:
                return depth[uid]
            chain, seen, p = [uid], {uid}, parent
            while p is not None and p not in depth and p in latest and p not in seen:
                chain.append(p)
                seen.add(p)
                p = latest[p][2]
            if p is None or p in seen:  # root reached (a cycle can't come from a tree; treat it as a root)
                base = 0
            elif p in depth:
                base = depth[p] + 1
            else:  # a parent unit outside this call still counts as one ancestor
                base = 1
            for i, node in enumerate(reversed(chain)):
                depth[node] = base + i
            return depth[uid]

        with self.con:
            for uid, (bundle, u, parent) in latest.items():
                self.con.execute("DELETE FROM struct_units WHERE message_unit_id = ?", (uid,))
                self.con.execute("DELETE FROM struct_links WHERE message_unit_id = ?", (uid,))
                self.con.execute(
                    "INSERT INTO struct_units VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (uid, u.conversation_id, bundle.title, u.author_role, u.branch_status.value,
                     _ts(u.create_time), parent, depth_of(uid, parent)))
                self.con.executemany("INSERT INTO struct_links VALUES (?, ?, ?)",
                                     [(uid, k, v) for k, v in extract_links(u.text or "")])
        return len(latest)

    _COLS = "u.message_unit_id, u.conversation_id, u.title, u.author_role, u.branch_status, u.ts"

    def _hits(self, rows, why) -> List[StructHit]:
        return [StructHit(*r[:6], why(r) if callable(why) else why) for r in rows]

    def in_period(self, period: Period, *, role: Optional[str] = None, active_only: bool = False,
                  limit: int = 50) -> List[StructHit]:
        """Units in the window, by time. A fuzzy period also returns units in the margin, nearest first."""
        lo, hi = period.widened()
        clause, params = _role_clause(role)
        if active_only:
            clause += " AND u.branch_status = 'active'"
        if period.fuzzy:
            dist = "MAX(0, ? - u.ts, u.ts - ?)"  # 0 inside the window
            rows = self.con.execute(
                f"SELECT {self._COLS}, {dist} AS d FROM struct_units u WHERE u.ts >= ? AND u.ts < ?{clause}"
                " ORDER BY d, u.ts, u.message_unit_id LIMIT ?",
                [period.start, period.end - 1e-6, lo, hi, *params, int(limit)]).fetchall()
            return self._hits(rows, lambda r: "time: in window" if r[6] == 0
                              else f"time: {r[6] / DAY:.0f} days outside window")
        rows = self.con.execute(
            f"SELECT {self._COLS} FROM struct_units u WHERE u.ts >= ? AND u.ts < ?{clause}"
            " ORDER BY u.ts, u.message_unit_id LIMIT ?", [lo, hi, *params, int(limit)]).fetchall()
        return self._hits(rows, f"time: {period.label}")

    def links(self, *, kind: Optional[str] = None, value: Optional[str] = None,
              role: Optional[str] = None) -> List[Tuple[StructHit, str, str]]:
        """[(hit, kind, value)] by time. `value` matches exactly (repo and PR values are lower-case)."""
        clause, params = _role_clause(role)
        if kind is not None:
            clause, params = clause + " AND l.kind = ?", params + [kind]
        if value is not None:
            clause, params = clause + " AND l.value = ?", params + [value.lower() if kind in ("repo", "pr", "issue", "ref") else value]
        rows = self.con.execute(
            f"SELECT {self._COLS}, l.kind, l.value FROM struct_links l JOIN struct_units u USING (message_unit_id)"
            f" WHERE 1 = 1{clause} ORDER BY u.ts, u.message_unit_id, l.rowid", params).fetchall()
        return [(StructHit(*r[:6], f"link: {r[6]} {r[7]}"), r[6], r[7]) for r in rows]

    def times(self, uids: Iterable[str]) -> Dict[str, Optional[float]]:
        """{unit id: UTC epoch seconds or None} for the ids that have a row; ids without a row are left out."""
        ids = list(dict.fromkeys(uids))
        out: Dict[str, Optional[float]] = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            rows = self.con.execute(f"SELECT message_unit_id, ts FROM struct_units WHERE message_unit_id IN"
                                    f" ({','.join('?' * len(chunk))})", chunk).fetchall()
            out.update({r[0]: r[1] for r in rows})
        return out

    def _one(self, uid: str):
        row = self.con.execute(f"SELECT {self._COLS}, u.parent_unit_id FROM struct_units u WHERE message_unit_id = ?",
                               (uid,)).fetchone()
        if row is None:
            raise KeyError(uid)
        return row

    def path(self, uid: str, *, role: Optional[str] = None) -> List[StructHit]:
        """The unit and its ancestors, root first. With `role`, the walk still passes through ancestors of
        either speaker and only the hits are filtered."""
        _role_clause(role)  # validate
        keep = None if role is None else _ROLES[role]
        out, row, seen = [], self._one(uid), set()
        while row is not None and row[0] not in seen:
            seen.add(row[0])
            if keep is None or row[3] in keep:
                out.append(StructHit(*row[:6], "thread: path"))
            row = self._one(row[6]) if row[6] else None
        return out[::-1]

    def children(self, uid: str, *, role: Optional[str] = None) -> List[StructHit]:
        clause, params = _role_clause(role)
        rows = self.con.execute(f"SELECT {self._COLS} FROM struct_units u WHERE u.parent_unit_id = ?{clause}"
                                " ORDER BY u.ts, u.message_unit_id", [self._one(uid)[0], *params]).fetchall()
        return self._hits(rows, "thread: child")

    def siblings(self, uid: str, *, role: Optional[str] = None) -> List[StructHit]:
        """Other children of the same parent unit (alternate branches); none for a root unit."""
        clause, params = _role_clause(role)
        parent = self._one(uid)[6]
        if parent is None:
            return []
        rows = self.con.execute(f"SELECT {self._COLS} FROM struct_units u WHERE u.parent_unit_id = ?"
                                f" AND u.message_unit_id != ?{clause} ORDER BY u.ts, u.message_unit_id",
                                [parent, uid, *params]).fetchall()
        return self._hits(rows, "thread: sibling")
