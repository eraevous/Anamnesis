"""Decision and status index: who proposed what, and what the user explicitly did about it (plan step 3c).

Deterministic and stdlib only: no model, no download. Like every index, these tables are a cache that is
rebuilt from units (plan §4) and are never hand-edited.

The rule this index exists to keep (plan §2.4, with API Kate's invariants from her review of the plan):
**an assistant's proposal, or an assistant's claim that something was decided, never surfaces as the user's
decision.** Concretely:

1. *Proposer attribution is kept.* A proposal is stored with the role that made it:
   `proposed-by-assistant` or `proposed-by-user`.
2. *Acceptance needs a cited act by the decision-maker on that particular proposal.* Only a `user` message
   can accept or reject, and only the proposal it replies to (its parent message in the conversation tree).
   A user's own "I've decided …" is an act on itself. Every act cites its unit, and `target_unit_id` names the
   proposal it acts on.
3. *An assistant's claim about a decision stays an assistant claim* (`claimed-by-assistant`), never `accepted`.
4. *Ambiguous evidence stays unresolved.* A hedge anywhere in the message ("maybe", "not sure", "let me
   think"), a question, "yes, but …", a questioned or tentative "I've decided" or "X supersedes Y", mixed
   yes and no, a bare "yes" to a proposal with several options, approval words that appear only
   inside a quotation, or a "yes" to an assistant message that proposed nothing: all `unresolved`.
5. *Supersession keeps history.* "DEC-B supersedes DEC-A" adds a supersession event; nothing earlier is
   changed or removed, and `dec_history` returns every event in time order.
6. *A `DEC-…` mention is a reference, not proof of adoption.* It is stored as `referenced`, and
   `dec_history` says "referenced only" until a user act names it *in the act's own sentence* (relation
   `adopted`) or a user statement supersedes it. Another id elsewhere in the same message stays a mention.
7. *Attribution and status survive fusion and context packs:* every `DecEvent` carries unit id, conversation,
   title, role, branch status and time, plus `kind`, `status`, `stated_by` and the evidence sentence.

Reviewer guide:
- Matching is on the message with quotations removed (fenced blocks, `>` lines, "double" or “curly” quotes,
  `inline code`), so a user quoting someone else's approval is not the user approving. `DEC-…` ids are read from the whole
  text, quoted or not: a quoted id is still a reference.
- Cues are English-only and deliberately narrow; a message that matches nothing makes no event. Missing an
  act is the safe failure here; inventing one is the failure the index must not have.
- Only acts on the active branch decide `proposal_status`. An act that exists only on an alternate branch
  (an edited-away reply) leaves the proposal `unresolved`, and `why` says so.
- Linking an id to the private decisions ledger happens only in Zach's private instance (plan §2.4); this
  module only records the ids the text names.
- Re-adding a unit replaces its events; if a unit id appears twice in one call, the last occurrence wins, as
  in `MessageIndex.add`. `_ts` and `_ROLES` mirror the helpers in PRs #31 and #33; fold them together once
  all three are on main (this PR is based on main, not stacked).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from .index import MessageIndex
from .units import ConversationMessageBundle, MessageUnit

DECISION_SCHEMA_VERSION = "anamnesis.decision-index.v1"
_ROLES = {"user": ("user",), "reply": ("assistant",)}

# Kinds and the one status each carries.
PROPOSAL, ACCEPT, REJECT, UNRESOLVED, SELF, CLAIM, SUPERSEDE, REFERENCE = (
    "proposal", "acceptance", "rejection", "unresolved", "self-decision", "assistant-claim", "supersession",
    "reference")

_DEC_ID = re.compile(r"\bDEC-(?:\d{8}-[0-9A-HJKMNP-TV-Z]{4}|\d{1,4})\b")
_LIST_PREFIX = r"\s*(?:(?:[-*+]|\d+[.)])\s+)?"
_FENCE_OPEN = re.compile(rf"^{_LIST_PREFIX}(`{{3,}}|~{{3,}})")
_QUOTED = re.compile(r"(?m)^\s*>.*$|\"[^\"\n]*\"|“[^”\n]*”|`[^`\n]*`")
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
_OPTION_LINE = re.compile(r"(?im)^\s*(?:[-*]\s*)?option\s+([a-z0-9]+)\b")
_OPTION_NAMED = re.compile(r"(?i)\boption\s+([a-z0-9]+)\b")

_I = re.IGNORECASE
_ASSISTANT_PROPOSAL = re.compile(
    r"\b(i propose|i suggest|i recommend|my recommendation|proposal:|shall i|should i|would you like me to|"
    r"do you want me to)\b|^\s*(?:[-*]\s*)?option\s+[a-z0-9]+\s*[:.)-]", _I | re.M)
_USER_PROPOSAL = re.compile(r"\b(i propose|proposal:|what if we|i suggest)\b", _I)
_CLAIM = re.compile(
    r"\b(you(?:'ve| have)? (?:decided|approved|agreed|accepted|chose|signed off)|"
    r"(?:zach|the user|the owner) (?:has )?(?:decided|approved|agreed|accepted|chose)|as (?:you )?decided|"
    r"it was decided|the decision (?:was|is)|(?:already|was) (?:approved|decided))\b", _I)
_SELF = re.compile(r"\b(i(?:'ve| have)? decided|my decision is|decision:|i'?m going with|we(?:'ll| will) go with)",
                   _I)
_SUPERSEDE = re.compile(
    rf"(?:({_DEC_ID.pattern})\s+)?(?:supersedes|replaces|overrides|reverses)\s+({_DEC_ID.pattern})|"
    rf"(?:instead of|superseding|replacing)\s+({_DEC_ID.pattern})")
_ACCEPT_START = re.compile(r"^\s*(yes|yep|yeah|ok|okay|sure|agreed|sounds good)\b", _I)
_ACCEPT_ANY = re.compile(r"\b(i approve|(?<!not )approved|i accept|go ahead|let'?s go with|go with option|"
                         r"(?<!n't )(?<!not )do it|ship it|"
                         r"let'?s do (?:that|it|this))\b", _I)
_REJECT_START = re.compile(r"^\s*(no|nope|nah)\b", _I)
_REJECT_ANY = re.compile(r"\b(i reject|rejected|not approved|let'?s not|not that one|i decline|"
                         r"(?:do not|don'?t|never|not) (?:go ahead|ship it|do (?:that|it|this)|approve|accept))\b", _I)
_NEG_BEFORE = re.compile(r"(?:\bnot|n'?t|\bnever)\s+$", _I)
_HEDGE = re.compile(r"\b(maybe|perhaps|not sure|unsure|let me think|i'?ll think|possibly|might|probably|"
                    r"not yet)\b|\bbut\b", _I)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS dec_events (
    event_id TEXT PRIMARY KEY, message_unit_id TEXT NOT NULL, conversation_id TEXT NOT NULL, title TEXT NOT NULL,
    author_role TEXT NOT NULL, branch_status TEXT NOT NULL, ts REAL, kind TEXT NOT NULL, status TEXT NOT NULL,
    target_unit_id TEXT, evidence TEXT NOT NULL, why TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS dec_events_unit ON dec_events(message_unit_id);
CREATE INDEX IF NOT EXISTS dec_events_target ON dec_events(target_unit_id);
CREATE TABLE IF NOT EXISTS dec_ids (event_id TEXT NOT NULL, dec_id TEXT NOT NULL, rel TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS dec_ids_id ON dec_ids(dec_id);
CREATE INDEX IF NOT EXISTS dec_ids_event ON dec_ids(event_id);
"""


@dataclass(frozen=True)
class DecEvent:
    event_id: str
    message_unit_id: str
    conversation_id: str
    title: str
    author_role: str  # also `stated_by`: the role whose words this event is
    branch_status: str
    ts: Optional[float]
    kind: str
    status: str  # proposed-by-assistant | proposed-by-user | accepted | rejected | unresolved |
    #              claimed-by-assistant | superseded | referenced
    target_unit_id: Optional[str]  # the proposal an act is on (itself for a self-decision)
    evidence: str  # the sentence the cue was found in
    why: str
    dec_ids: Tuple[str, ...] = ()

    @property
    def stated_by(self) -> str:
        return self.author_role


@dataclass(frozen=True)
class ProposalStatus:
    proposal: DecEvent
    status: str  # accepted | rejected | unresolved | proposed-by-assistant | proposed-by-user
    deciding: Optional[DecEvent]  # the user act that set `status`, if any
    history: Tuple[DecEvent, ...]  # every act on the proposal, any branch, by time
    why: str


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


def unquoted(text: str) -> str:
    """The text with quotations removed: fenced blocks, `>` lines, "…", “…” and `…` spans."""
    return _QUOTED.sub(" ", _strip_fences(text or ""))


def _strip_fences(text: str) -> str:
    """Drop fenced blocks. A fence closes only on a line holding the same character at least as many times
    as the opening fence (CommonMark), so a ```` fence can quote a ``` example; an unclosed fence runs to the end.
    A fence may open inside a list item (any indentation, after "- ", "* ", "+ " or "1. "); its closing line is
    the delimiter alone, indented or not, so a "- ```" line inside a fence is content and does not close it.
    Stripping too much only loses a cue, which is the safe failure."""
    out, fence = [], None
    for line in text.split("\n"):
        if fence is None:
            m = _FENCE_OPEN.match(line)
            if m:
                fence = m.group(1)
                continue
            out.append(line)
        elif re.fullmatch(rf"\s*{re.escape(fence[0])}{{{len(fence)},}}\s*", line):  # "- ```" is content
            fence = None
    return "\n".join(out)


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENTENCE.findall(text) if s.strip()]


def _first(pattern: re.Pattern, sentences: List[str]) -> Optional[str]:
    return next((s for s in sentences if pattern.search(s)), None)


def _ambiguous(sentence: str, plain: str) -> bool:
    """A cue sentence that is a question, or a message that hedges anywhere ("Yes. But let me think.")."""
    return sentence.rstrip().endswith("?") or bool(_HEDGE.search(plain))


def _adopted(sentence: str, mentions: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Mentions, with ids named in the act's own sentence marked `adopted`; other ids stay mentions."""
    named = set(_DEC_ID.findall(sentence))
    return mentions + [(d, "adopted") for d, _ in mentions if d in named]


def _accept_cue(sentence: str) -> bool:
    """An approval phrase that is not negated ("do not go ahead", "don't ship it" are refusals)."""
    return any(not _NEG_BEFORE.search(sentence[:m.start()]) for m in _ACCEPT_ANY.finditer(sentence))


def _proposal_sentence(plain: str) -> Optional[str]:
    """The sentence where an assistant message (quotations already removed) proposes something, or None."""
    sents = _sentences(plain)
    found = _first(_ASSISTANT_PROPOSAL, sents)
    if found is None and _OPTION_LINE.search(plain):
        found = plain.strip()[:200]
    return found


def _options(text: str) -> set:
    return {m.casefold() for m in _OPTION_LINE.findall(text or "")}


def classify_reply(text: str, proposal_text: Optional[str]) -> Optional[Tuple[str, str, str]]:
    """(kind, evidence sentence, why) for a user message replying to `proposal_text`, or None.

    `proposal_text` None means the parent is an assistant message that proposed nothing.
    """
    plain = unquoted(text)
    sents = _sentences(plain)
    acc = next((x for x in sents if _accept_cue(x)), None) or _first(_ACCEPT_START, sents)
    rej = _first(_REJECT_ANY, sents) or _first(_REJECT_START, sents)
    if acc is None and rej is None:
        raw = _sentences(text or "")
        quoted = _first(_ACCEPT_ANY, raw) or _first(_ACCEPT_START, raw)
        if quoted is not None:
            return UNRESOLVED, quoted, "approval words appear only inside a quotation"
        return None
    if acc is not None and rej is not None:
        return UNRESOLVED, acc, "both approval and refusal cues"
    sentence = acc or rej
    if _ambiguous(sentence, plain):
        return UNRESOLVED, sentence, "hedged or questioned"
    if proposal_text is None:
        return UNRESOLVED, sentence, "reply to an assistant message that proposed nothing"
    if rej is not None:
        return REJECT, sentence, "user refused the proposal it replies to"
    options = _options(proposal_text)
    if len(options) >= 2:
        named = {m.casefold() for m in _OPTION_NAMED.findall(plain)} & options
        if len(named) != 1:
            return UNRESOLVED, sentence, f"proposal offers {len(options)} options and the reply names {len(named)}"
        return ACCEPT, sentence, f"user accepted option {named.pop()} of the proposal it replies to"
    return ACCEPT, sentence, "user accepted the proposal it replies to"


class DecisionIndex:
    """Decision and status tables beside a `MessageIndex`, sharing its SQLite connection."""

    def __init__(self, index: MessageIndex) -> None:
        self.con: sqlite3.Connection = index.con
        with self.con:
            self.con.executescript(_SCHEMA)
            self.con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('decision_schema', ?)",
                             (DECISION_SCHEMA_VERSION,))
        found = self.con.execute("SELECT value FROM meta WHERE key='decision_schema'").fetchone()[0]
        if found != DECISION_SCHEMA_VERSION:
            raise ValueError(f"decision store has {found!r}, not {DECISION_SCHEMA_VERSION!r}; rebuild it")

    # ---- building -------------------------------------------------------------------------------------------

    def add(self, bundles: Iterable[ConversationMessageBundle]) -> int:
        """Write events for every unit (most units make none). Returns events written."""
        latest: Dict[str, tuple] = {}
        for bundle in bundles:
            by_node = {u.node_id: u for u in bundle.messages}
            for u in bundle.messages:
                latest.pop(u.message_unit_id, None)
                latest[u.message_unit_id] = (bundle, u, by_node.get(u.parent_node_id or ""))
        written = 0
        with self.con:
            for uid, (bundle, u, parent) in latest.items():
                self.con.execute("DELETE FROM dec_ids WHERE event_id IN "
                                 "(SELECT event_id FROM dec_events WHERE message_unit_id = ?)", (uid,))
                self.con.execute("DELETE FROM dec_events WHERE message_unit_id = ?", (uid,))
                for n, (kind, status, target, evidence, why, ids) in enumerate(self._events(u, parent)):
                    eid = f"{uid}#{n}"
                    self.con.execute("INSERT INTO dec_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                     (eid, uid, u.conversation_id, bundle.title, u.author_role,
                                      u.branch_status.value, _ts(u.create_time), kind, status, target, evidence, why))
                    self.con.executemany("INSERT INTO dec_ids VALUES (?, ?, ?)", [(eid, d, r) for d, r in ids])
                    written += 1
        return written

    @staticmethod
    def _events(u: MessageUnit, parent: Optional[MessageUnit]) -> List[tuple]:
        text = u.text or ""
        mentions = [(d, "mention") for d in dict.fromkeys(_DEC_ID.findall(text))]
        plain = unquoted(text)
        sents = _sentences(plain)
        out: List[tuple] = []
        if u.author_role == "assistant":
            claim = _first(_CLAIM, sents)
            if claim:
                out.append((CLAIM, "claimed-by-assistant", None, claim,
                            "an assistant's statement about a decision, not the user's act", mentions))
            prop = _proposal_sentence(plain)
            if prop:
                out.append((PROPOSAL, "proposed-by-assistant", None, prop, "assistant proposed", mentions))
        elif u.author_role == "user":
            sup = next(((s, m) for s in sents for m in [_SUPERSEDE.search(s)] if m), None)
            own = _first(_SELF, sents)
            if sup and _ambiguous(sup[0], plain):
                out.append((UNRESOLVED, "unresolved", None, sup[0], "tentative or questioned supersession", mentions))
            elif sup:
                s, m = sup
                old = m.group(2) or m.group(3)
                ids = mentions + [(old, "superseded")]
                out.append((SUPERSEDE, "superseded", None, s, f"user stated that {old} is superseded", ids))
            elif own and _ambiguous(own, plain):
                out.append((UNRESOLVED, "unresolved", u.message_unit_id, own,
                            "tentative or questioned self-decision", mentions))
            elif own:
                out.append((SELF, "accepted", u.message_unit_id, own, "user stated their own decision",
                            _adopted(own, mentions)))
            else:
                act = None
                if parent is not None and parent.author_role == "assistant":
                    pplain = unquoted(parent.text or "")  # the same test that made (or didn't make) its proposal event
                    act = classify_reply(text, pplain if _proposal_sentence(pplain) else None)
                if act:
                    kind, evidence, why = act
                    status = {ACCEPT: "accepted", REJECT: "rejected", UNRESOLVED: "unresolved"}[kind]
                    ids = _adopted(evidence, mentions) if kind == ACCEPT else mentions
                    out.append((kind, status, parent.message_unit_id, evidence, why, ids))
                elif _first(_USER_PROPOSAL, sents):
                    out.append((PROPOSAL, "proposed-by-user", None, _first(_USER_PROPOSAL, sents), "user proposed",
                                mentions))
        if not out and mentions:
            out.append((REFERENCE, "referenced", None, (_first(_DEC_ID, _sentences(text)) or "")[:300],
                        "names a decision id; a mention is not proof of adoption", mentions))
        return out

    # ---- queries --------------------------------------------------------------------------------------------

    _COLS = ("e.event_id, e.message_unit_id, e.conversation_id, e.title, e.author_role, e.branch_status, e.ts, "
             "e.kind, e.status, e.target_unit_id, e.evidence, e.why")

    def _rows(self, where: str, params: list) -> List[DecEvent]:
        rows = self.con.execute(f"SELECT {self._COLS} FROM dec_events e WHERE {where} "
                                "ORDER BY e.ts IS NULL, e.ts, e.event_id", params).fetchall()
        out = []
        for r in rows:
            ids = tuple(d for (d,) in self.con.execute("SELECT dec_id FROM dec_ids WHERE event_id = ? "
                                                       "ORDER BY rowid", (r[0],)))
            out.append(DecEvent(*r, dec_ids=tuple(dict.fromkeys(ids))))
        return out

    def events(self, *, kind: Optional[str] = None, status: Optional[str] = None,
               role: Optional[str] = None) -> List[DecEvent]:
        """Events in time order, filtered by kind, status and the speaker partition (before anything else)."""
        where, params = ["1 = 1"], []
        if role is not None:
            if role not in _ROLES:
                raise ValueError(f"role must be one of {sorted(_ROLES)} or None, not {role!r}")
            where.append(f"e.author_role IN ({','.join('?' * len(_ROLES[role]))})")
            params += list(_ROLES[role])
        for col, val in (("kind", kind), ("status", status)):
            if val is not None:
                where.append(f"e.{col} = ?")
                params.append(val)
        return self._rows(" AND ".join(where), params)

    def decisions(self) -> List[DecEvent]:
        """The user's own acts that accepted something. Never contains an assistant's words."""
        return [e for e in self.events(status="accepted") if e.author_role == "user"]

    def proposal_status(self, proposal_unit_id: str) -> ProposalStatus:
        """Where a proposal stands: decided only by the newest active-branch user act on it."""
        props = self._rows("e.message_unit_id = ? AND e.kind = ?", [proposal_unit_id, PROPOSAL])
        if not props:
            raise KeyError(f"{proposal_unit_id} holds no proposal")
        history = tuple(self._rows("e.target_unit_id = ? AND e.message_unit_id != ?",
                                   [proposal_unit_id, proposal_unit_id]))
        active = [e for e in history if e.branch_status == "active" and e.author_role == "user"]
        if active:
            last = active[-1]
            return ProposalStatus(props[0], last.status, last, history, f"newest active-branch act: {last.why}")
        if history:
            return ProposalStatus(props[0], "unresolved", None, history,
                                  "acts exist only on alternate branches")
        return ProposalStatus(props[0], props[0].status, None, history, "no user act on it")

    def dec_history(self, dec_id: str) -> Tuple[str, List[DecEvent]]:
        """(standing, every event naming `dec_id` in time order). Earlier events are never changed."""
        events = self._rows("e.event_id IN (SELECT event_id FROM dec_ids WHERE dec_id = ?)", [dec_id])
        superseded = [e for e in events if e.author_role == "user" and e.kind == SUPERSEDE and
                      e.event_id in {eid for (eid,) in self.con.execute(
                          "SELECT event_id FROM dec_ids WHERE dec_id = ? AND rel = 'superseded'", (dec_id,))}]
        if superseded:
            return f"superseded (by the user, {superseded[-1].message_unit_id})", events
        adopted = {eid for (eid,) in self.con.execute(
            "SELECT event_id FROM dec_ids WHERE dec_id = ? AND rel = 'adopted'", (dec_id,))}
        if any(e.author_role == "user" and e.status == "accepted" and e.event_id in adopted for e in events):
            return "accepted by a user act that names it in the same sentence", events
        return "referenced only (a mention is not proof of adoption)", events
