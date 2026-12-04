"""Entities and aliases (memory-agent plan step 3a, part 2).

Deterministic and stdlib only. The alias table is built from the conversations, with an optional
owner-written override file that wins over derived rows (plan §7.2; Zach, 2026-12-01 12:03 CT: "The
alias table, built from conversations, with optional override."). Like every index it is a cache
rebuilt from units (plan §4); the override file is the only hand-written input.

Reviewer guide:
- Evidence: `extract_alias_evidence` finds explicit renames ("renamed PlayWrite to Prospero",
  "Prospero (formerly PlayWrite)", "PlayWrite is now Prospero") and nicknames ("X, aka Y"). Each
  piece of evidence is stored with its unit, role and time in `ent_evidence`. Nothing is guessed from
  similar spelling or co-occurrence.
- Speaker attribution: an alias row lists the roles that stated it. By default (`trust="user"`) only
  links the user stated count, so a model's suggested rename never becomes the user's name for a
  thing unless the user said it too; `trust="any"` adds assistant-stated links, labelled as such (plan §8 dissent review; API Kate's step 3c invariant
  "an assistant's claim stays an assistant claim").
- Groups: the alias links form groups (union-find). The canonical name is the override's name if one
  is given, else the new name of the latest rename, else the name mentioned in the most units.
- Overrides (`load_overrides`, JSON, schema `anamnesis.alias-overrides.v1`): `entities` adds names and
  aliases and fixes the canonical name and kind; `suppress` cuts a derived link between two names;
  `not_entities` drops a name from every derived link. Override rows say `source: override`.
- Mentions: a phrase query on the FTS index for every name in the group, so a later-found alias also
  finds older units without re-indexing them. Units must be in the `MessageIndex` too. Every hit keeps
  unit id, conversation, title, role and branch status (API Kate's review of step 2), and `why` names
  the alias that matched. `_ROLES` mirrors `index.ROLES` (step 2) and `structure._ROLES` (step 3a
  part 1); fold them together once those are on main.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .index import MessageIndex, query_terms
from .units import ConversationMessageBundle

ENTITY_SCHEMA_VERSION = "anamnesis.entity-index.v1"
OVERRIDES_SCHEMA_VERSION = "anamnesis.alias-overrides.v1"
_ROLES = {"user": ("user",), "reply": ("assistant",)}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ent_units (
    message_unit_id TEXT PRIMARY KEY, author_role TEXT NOT NULL, ts REAL);
CREATE TABLE IF NOT EXISTS ent_evidence (
    message_unit_id TEXT NOT NULL, kind TEXT NOT NULL, old_name TEXT NOT NULL, new_name TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ent_evidence_unit ON ent_evidence(message_unit_id);
"""

# A name: a backticked or quoted term, or one to three capitalised words (CamelCase allowed).
_NAME = r"(`[^`\n]{1,40}`|\"[^\"\n]{1,40}\"|[A-Z][\w-]*(?:[ \t]+[A-Z][\w-]*){0,2})"
_NOT_NAMES = frozenset("""i it its this that these those the a an we you he she they my our your his her their
there here then so but and or if yes no ok okay now also please thanks""".split())
_RENAMES = [  # (pattern, index of old name group, index of new name group)
    (re.compile(r"\b(?i:renam)\w*[ \t]+(?:it[ \t]+|the[ \t]+\w+[ \t]+)?(?:from[ \t]+)?" + _NAME
                + r"[ \t]+(?:to|as|→|->)[ \t]+" + _NAME), 1, 2),
    (re.compile(_NAME + r"[ \t]*\((?:formerly|previously|renamed from|was)[ \t]+" + _NAME + r"\)"), 2, 1),
    (re.compile(_NAME + r",?[ \t]+(?:formerly|previously)(?:[ \t]+(?:known as|called|named))?[ \t]+" + _NAME), 2, 1),
    (re.compile(_NAME + r"[ \t]+is[ \t]+now[ \t]+(?:called[ \t]+|named[ \t]+)?" + _NAME), 1, 2),
]
_ARROW = re.compile(_NAME + r"[ \t]*(?:→|->)[ \t]*" + _NAME)  # only on a line that says "renam…"
_AKA = re.compile(_NAME + r",?[ \t]*\(?\b(?:aka|a\.k\.a\.|also known as|also called)[ \t]+(?:the[ \t]+)?" + _NAME)


def _clean(name: str) -> Optional[str]:
    name = name.strip().strip("`\"").strip()
    words = name.split()
    while words and (words[0].lower() in _NOT_NAMES or words[0].lower().startswith("renam")):
        # "The Garden" -> "Garden"; "It" -> nothing; "Renamed Alder" (before an arrow) -> "Alder"
        words = words[1:]
    name = " ".join(words)
    return name if name and name.lower() not in _NOT_NAMES else None


def norm(name: str) -> str:
    """The key a name is matched on: case-folded, inner whitespace collapsed."""
    return " ".join(name.casefold().split())


_NEGATED = re.compile(r"(?:\bnot|n't|\bnever|\bno longer|\bwon't|\bcan't)\b[^.!?\n,;]{0,40}$", re.I)


def _asserted(text: str, start: int, end: int) -> bool:
    """False when the sentence around text[start:end] denies it ("we have not renamed …") or asks it ("?")."""
    if _NEGATED.search(text[max(0, start - 60):start]):
        return False
    stop = re.search(r"[.!?\n]", text[end:])
    return not (stop and stop.group(0) == "?")


def extract_alias_evidence(text: str) -> List[Tuple[str, str, str]]:
    """[(kind, old, new)] for explicit renames ("rename") and nicknames ("aka"), in textual order.

    Denied or questioned statements ("we have not renamed X to Y", "is X now Y?") are not evidence."""
    found: List[Tuple[int, int, int, str, str, str]] = []  # (start, form, end, kind, a, b)
    text = text or ""
    for form, (pattern, old, new) in enumerate(_RENAMES):
        for m in pattern.finditer(text):
            if _asserted(text, m.start(), m.end()):
                found.append((m.start(), form, m.end(), "rename", m.group(old), m.group(new)))
    offset = 0
    for line in text.splitlines(keepends=True):
        if re.search(r"renam", line, re.I):
            for m in _ARROW.finditer(line):
                if _asserted(line, m.start(), m.end()):
                    found.append((offset + m.start(), len(_RENAMES), offset + m.end(), "rename", m.group(1), m.group(2)))
        offset += len(line)
    for m in _AKA.finditer(text):
        if _asserted(text, m.start(), m.end()):
            found.append((m.start(), len(_RENAMES) + 1, m.end(), "aka", m.group(1), m.group(2)))
    out: List[Tuple[str, str, str]] = []
    spans: List[Tuple[int, int, Tuple[str, str, str]]] = []
    for start, _form, end, kind, a, b in sorted(found, key=lambda f: (f[0], f[1])):
        a, b = _clean(a), _clean(b)
        if not (a and b and norm(a) != norm(b)):
            continue
        ev = (kind, a, b)
        # two forms matching the same words are one statement; the same rename said again later is not
        if any(e == ev and s0 < end and start < e0 for s0, e0, e in spans):
            continue
        spans.append((start, end, ev))
        out.append(ev)
    return out


# ---- overrides ---------------------------------------------------------------------------------
@dataclass(frozen=True)
class Overrides:
    entities: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = ()  # (name, kind, aliases)
    suppress: Tuple[Tuple[str, str], ...] = ()
    not_entities: Tuple[str, ...] = ()


def load_overrides(source) -> Overrides:
    """From a path or an already-parsed dict. Unknown keys are an error, so a typo can't pass silently."""
    data = json.loads(Path(source).read_text(encoding="utf-8")) if not isinstance(source, dict) else source
    if data.get("schema") != OVERRIDES_SCHEMA_VERSION:
        raise ValueError(f"alias overrides need \"schema\": {OVERRIDES_SCHEMA_VERSION!r}")
    unknown = set(data) - {"schema", "entities", "suppress", "not_entities"}
    if unknown:
        raise ValueError(f"unknown keys in alias overrides: {sorted(unknown)}")
    entities = []
    for e in data.get("entities", []):
        if not isinstance(e, dict) or not str(e.get("name", "")).strip():
            raise ValueError(f"override entity needs a name: {e!r}")
        if set(e) - {"name", "kind", "aliases"}:
            raise ValueError(f"unknown keys in override entity {e['name']!r}: {sorted(set(e) - {'name', 'kind', 'aliases'})}")
        if not isinstance(e.get("aliases", []), list):
            raise ValueError(f"override entity {e['name']!r}: aliases must be a list")
        entities.append((str(e["name"]).strip(), str(e.get("kind", "unknown")),
                         tuple(str(a).strip() for a in e.get("aliases", []) if str(a).strip())))
    suppress = []
    for s in data.get("suppress", []):
        if not isinstance(s, dict) or not s.get("name") or not s.get("alias") or set(s) - {"name", "alias"}:
            raise ValueError(f"suppress rows need name and alias, and nothing else: {s!r}")
        suppress.append((str(s["name"]), str(s["alias"])))
    return Overrides(tuple(entities), tuple(suppress), tuple(str(n) for n in data.get("not_entities", [])))


# ---- results -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Alias:
    name: str
    source: str  # "override", "derived" or "canonical"
    stated_by: Tuple[str, ...] = ()  # roles that stated a derived link to this name
    support: Tuple[str, ...] = ()  # unit ids of that evidence


@dataclass(frozen=True)
class Entity:
    canonical: str
    kind: str  # from the override, else "unknown"
    aliases: Tuple[Alias, ...] = field(default=())

    def names(self) -> List[str]:
        return [self.canonical] + [a.name for a in self.aliases]


@dataclass(frozen=True)
class EntityHit:
    message_unit_id: str
    conversation_id: str
    title: str
    author_role: str
    branch_status: str
    ts: Optional[float]
    why: str  # e.g. "entity: Prospero (alias PlayWrite, derived, stated by user)"


def _ts(value) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None


# ---- the index ---------------------------------------------------------------------------------
class EntityIndex:
    """Alias evidence beside a `MessageIndex`, sharing its SQLite connection."""

    def __init__(self, index: MessageIndex, overrides: Optional[Overrides] = None) -> None:
        self.con: sqlite3.Connection = index.con
        self.overrides = overrides or Overrides()
        with self.con:
            self.con.executescript(_SCHEMA)
            self.con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('entity_schema_version', ?)",
                             (ENTITY_SCHEMA_VERSION,))
        found = self.con.execute("SELECT value FROM meta WHERE key='entity_schema_version'").fetchone()[0]
        if found != ENTITY_SCHEMA_VERSION:
            raise ValueError(f"entity schema {found!r} is not {ENTITY_SCHEMA_VERSION!r}; rebuild it")

    def add(self, bundles: Iterable[ConversationMessageBundle]) -> int:
        """Write evidence rows for every unit (a unit without text clears its old rows). Last occurrence wins."""
        latest: Dict[str, object] = {}
        for bundle in bundles:
            for u in bundle.messages:
                latest.pop(u.message_unit_id, None)
                latest[u.message_unit_id] = u
        with self.con:
            for uid, u in latest.items():
                self.con.execute("DELETE FROM ent_units WHERE message_unit_id = ?", (uid,))
                self.con.execute("DELETE FROM ent_evidence WHERE message_unit_id = ?", (uid,))
                self.con.execute("INSERT INTO ent_units VALUES (?, ?, ?)", (uid, u.author_role, _ts(u.create_time)))
                self.con.executemany("INSERT INTO ent_evidence VALUES (?, ?, ?, ?)",
                                     [(uid, k, a, b) for k, a, b in extract_alias_evidence(u.text or "")])
        return len(latest)

    # -- grouping
    def _groups(self, trust: str) -> Tuple[Dict[str, str], Dict[str, Entity]]:
        """(name key -> group root, group root -> Entity). `trust` is "any" or "user"."""
        if trust not in ("any", "user"):
            raise ValueError(f"trust must be 'any' or 'user', not {trust!r}")
        ov = self.overrides
        dropped = {norm(n) for n in ov.not_entities}
        cut = {frozenset((norm(a), norm(b))) for a, b in ov.suppress}
        rows = self.con.execute(
            "SELECT e.kind, e.old_name, e.new_name, e.message_unit_id, u.author_role, u.ts"
            " FROM ent_evidence e JOIN ent_units u USING (message_unit_id)"
            " ORDER BY COALESCE(u.ts, 0), e.message_unit_id, e.rowid").fetchall()
        display: Dict[str, str] = {}
        parent: Dict[str, str] = {}

        def find(x: str) -> str:
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: str, b: str) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        support: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}  # (key, other key) -> [(uid, role)]
        latest_new: Dict[str, Tuple[float, str]] = {}  # name key -> (ts, key) of newest rename target
        order = 0.0
        for kind, old, new, uid, role, ts in rows:
            a, b = norm(old), norm(new)
            if a in dropped or b in dropped or frozenset((a, b)) in cut:
                continue
            if trust == "user" and role != "user":
                continue
            display.setdefault(a, old)
            display.setdefault(b, new)
            union(a, b)
            for x, y in ((a, b), (b, a)):
                support.setdefault((x, y), []).append((uid, role))
            if kind == "rename":
                order += 1
                latest_new[b] = (order, b)
        named: Dict[str, Tuple[str, str]] = {}  # name key -> (display, kind) for override entities
        for name, kind, aliases in ov.entities:
            k = norm(name)
            display[k] = name
            named[k] = (name, kind)
            find(k)
            for al in aliases:
                display.setdefault(norm(al), al)
                union(k, norm(al))
        members: Dict[str, List[str]] = {}
        for k in list(parent):
            members.setdefault(find(k), []).append(k)
        override_alias = {norm(al) for _, _, als in ov.entities for al in als}
        entities: Dict[str, Entity] = {}
        for root, keys in members.items():
            fixed = [k for k in keys if k in named]
            if fixed:
                canon = fixed[0]
            elif any(k in latest_new for k in keys):
                canon = max((latest_new[k] for k in keys if k in latest_new))[1]
            else:
                canon = max(keys, key=lambda k: (self._mention_count(display[k]), k))
            kind = named[canon][1] if canon in named else "unknown"
            aliases = []
            for k in sorted(keys, key=lambda k: display[k].casefold()):
                if k == canon:
                    continue
                ev = [e for (x, _y), lst in support.items() if x == k for e in lst]
                source = "override" if k in override_alias else "derived"
                aliases.append(Alias(display[k], source, tuple(sorted({r for _, r in ev})),
                                     tuple(sorted({u for u, _ in ev}))))
            entities[root] = Entity(display[canon], kind, tuple(aliases))
        return {k: find(k) for k in parent}, entities

    def _mention_count(self, name: str) -> int:
        return len(self._phrase_rows(name, "", []))

    def resolve(self, name: str, *, trust: str = "user") -> Optional[Entity]:
        """The entity a name belongs to, or None when no evidence or override links it to anything."""
        keymap, entities = self._groups(trust)
        root = keymap.get(norm(name))
        return entities.get(root) if root is not None else None

    def entities(self, *, trust: str = "user") -> List[Entity]:
        return sorted(self._groups(trust)[1].values(), key=lambda e: e.canonical.casefold())

    # -- mentions
    def _phrase_rows(self, name: str, clause: str, params: list):
        words = query_terms(name)  # split as FTS5's unicode61 splits, combining marks kept
        if not words:
            return []
        phrase = '"' + " ".join(words).replace('"', '""') + '"'
        return self.con.execute(
            "SELECT u.message_unit_id, u.conversation_id, u.title, u.author_role, u.branch_status, u.create_time"
            " FROM units_fts JOIN units u ON u.rowid = units_fts.rowid"
            f" WHERE units_fts MATCH ?{clause}", [phrase, *params]).fetchall()

    def mentions(self, name: str, *, role: Optional[str] = None, active_only: bool = False,
                 trust: str = "user") -> List[EntityHit]:
        """Units that mention the entity under any of its names, by time. An unknown name is searched as itself."""
        clause, params = "", []
        if role is not None:
            if role not in _ROLES:
                raise ValueError(f"role must be one of {sorted(_ROLES)} or None, not {role!r}")
            roles = _ROLES[role]
            clause, params = f" AND u.author_role IN ({','.join('?' * len(roles))})", list(roles)
        if active_only:
            clause += " AND u.branch_status = 'active'"
        ent = self.resolve(name, trust=trust)
        names = [(name, None)] if ent is None else [(ent.canonical, None)] + [(a.name, a) for a in ent.aliases]
        label = name if ent is None else ent.canonical
        found: Dict[str, Tuple[tuple, List[str]]] = {}
        for surface, alias in names:
            for r in self._phrase_rows(surface, clause, params):
                if alias is None:
                    note = "canonical"
                else:
                    note = f"alias {alias.name}, {alias.source}"
                    if alias.stated_by:
                        note += f", stated by {'/'.join(alias.stated_by)}"
                found.setdefault(r[0], (r, []))[1].append(note)
        hits = [EntityHit(r[0], r[1], r[2], r[3], r[4], _ts(r[5]), f"entity: {label} ({'; '.join(notes)})")
                for r, notes in found.values()]
        return sorted(hits, key=lambda h: (h.ts is None, h.ts or 0.0, h.message_unit_id))
