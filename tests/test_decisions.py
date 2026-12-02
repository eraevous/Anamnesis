"""Decision and status index (memory-agent plan step 3c). Synthetic data only.

The cases are API Kate's invariants for this index (her reviews of the plan, 2026-12-01, kate-replies
c44e5f68dcf8 and 6c45b751a4ca): an assistant saying the user decided, quoted approvals, superseded decisions,
ambiguous evidence, a decision id mentioned without adoption, and attribution kept on every event.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from anamnesis import MessageIndex
from anamnesis.decisions import DecisionIndex, classify_reply, unquoted
from anamnesis.units import bundles_from_export


def t(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=timezone.utc).timestamp()


def write_tree(tmp: str, conversations, name="conversations.json") -> Path:
    """conversations: [(conv_id, title, current_node, [(node, parent, role, text, time)])]."""
    out = []
    for cid, title, current, nodes in conversations:
        mapping = {"root": {"id": "root", "message": None, "parent": None, "children": []}}
        for node, parent, role, text, when in nodes:
            msg = {"id": node, "author": {"role": role}, "create_time": when,
                   "content": {"content_type": "text", "parts": [text]}}
            mapping[node] = {"id": node, "parent": parent, "children": [], "message": msg}
            mapping[parent]["children"].append(node)
        out.append({"id": cid, "title": title, "mapping": mapping, "current_node": current})
    path = Path(tmp) / name
    path.write_text(json.dumps(out), encoding="utf-8")
    return path


PROPOSE = "I suggest we keep the index in SQLite beside the archive."
OPTIONS = "Two ways to store it:\nOption A: one SQLite file.\nOption B: one file per year."

CONVS = [
    ("c_yes", "storage", "y2", [
        ("y1", "root", "assistant", PROPOSE, t(2026, 3, 1)),
        ("y2", "y1", "user", "Yes, go ahead.", t(2026, 3, 1, 13)),
    ]),
    ("c_claim", "recap", "k1", [
        ("k1", "root", "assistant", "As you decided last week, the archive stays offline.", t(2026, 3, 2)),
        ("k2", "k1", "assistant", "Zach approved DEC-0099 yesterday.", t(2026, 3, 2, 13)),
    ]),
    ("c_quote", "relay", "q2", [
        ("q1", "root", "assistant", PROPOSE, t(2026, 3, 3)),
        ("q2", "q1", "user", 'Kate wrote "approved, go ahead" about this.\n> Yes, do it.', t(2026, 3, 3, 13)),
    ]),
    ("c_hedge", "hedge", "h2", [
        ("h1", "root", "assistant", PROPOSE, t(2026, 3, 4)),
        ("h2", "h1", "user", "Maybe, go ahead later.", t(2026, 3, 4, 13)),
        ("h3", "h1", "user", "Yes?", t(2026, 3, 4, 14)),
        ("h4", "h1", "user", "Yes, but what about backups?", t(2026, 3, 4, 15)),
    ]),
    ("c_opts", "options", "o3", [
        ("o1", "root", "assistant", OPTIONS, t(2026, 3, 5)),
        ("o2", "o1", "user", "Yes.", t(2026, 3, 5, 13)),
        ("o3", "o1", "user", "Let's go with option B.", t(2026, 3, 5, 14)),
    ]),
    ("c_no", "refusal", "n2", [
        ("n1", "root", "assistant", PROPOSE, t(2026, 3, 6)),
        ("n2", "n1", "user", "No, let's not.", t(2026, 3, 6, 13)),
        ("n3", "n1", "user", "Don't do it.", t(2026, 3, 6, 14)),
        ("n4", "n1", "user", "That is not approved.", t(2026, 3, 6, 15)),
    ]),
    ("c_self", "own call", "s1", [
        ("s1", "root", "user", "I've decided: the archive stays offline. That is DEC-0007.", t(2026, 3, 7)),
    ]),
    ("c_super", "change", "u1", [
        ("u1", "root", "user", "DEC-0042 supersedes DEC-0007. The archive may sync weekly.", t(2026, 4, 1)),
    ]),
    ("c_ref", "mention", "r1", [
        ("r1", "root", "user", "See DEC-0099 for the background.", t(2026, 4, 2)),
    ]),
    ("c_alt", "edited", "a3", [
        ("a1", "root", "assistant", PROPOSE, t(2026, 4, 3)),
        ("a2", "a1", "user", "Yes, do it.", t(2026, 4, 3, 13)),  # edited away: alternate branch
        ("a3", "a1", "user", "Tell me more about the file format first.", t(2026, 4, 3, 14)),
    ]),
    ("c_noprop", "chat", "p2", [
        ("p1", "root", "assistant", "The archive has 40 files.", t(2026, 4, 4)),
        ("p2", "p1", "user", "Yes, go ahead.", t(2026, 4, 4, 13)),
    ]),
]


def uid(conv, node):
    return f"chatgpt-message:{conv}:{node}"


class DecisionIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bundles = bundles_from_export(write_tree(self.tmp.name, CONVS))
        self.index = MessageIndex()
        self.dec = DecisionIndex(self.index)
        self.dec.add(self.bundles)

    def tearDown(self):
        self.index.close()
        self.tmp.cleanup()

    def acts(self, conv, node):
        return [e for e in self.dec.events() if e.message_unit_id == uid(conv, node)]

    def only(self, conv, node):
        events = self.acts(conv, node)
        self.assertEqual(len(events), 1, events)
        return events[0]

    # Invariant 1 and 2: attribution kept; acceptance is a user act on that particular proposal.
    def test_user_yes_accepts_the_proposal_it_replies_to(self):
        prop = self.only("c_yes", "y1")
        self.assertEqual((prop.kind, prop.status, prop.stated_by), ("proposal", "proposed-by-assistant", "assistant"))
        act = self.only("c_yes", "y2")
        self.assertEqual((act.kind, act.status, act.target_unit_id), ("acceptance", "accepted", uid("c_yes", "y1")))
        st = self.dec.proposal_status(uid("c_yes", "y1"))
        self.assertEqual(st.status, "accepted")
        self.assertEqual(st.deciding.message_unit_id, uid("c_yes", "y2"))

    def test_decisions_never_hold_assistant_words(self):
        decided = self.dec.decisions()
        self.assertTrue(decided)
        self.assertTrue(all(e.author_role == "user" for e in decided))
        self.assertNotIn(uid("c_claim", "k1"), {e.message_unit_id for e in decided})

    # Invariant 3: an assistant's claim about a decision stays an assistant claim.
    def test_assistant_saying_the_user_decided_is_a_claim(self):
        for node in ("k1", "k2"):
            e = next(e for e in self.acts("c_claim", node) if e.kind == "assistant-claim")
            self.assertEqual((e.status, e.stated_by), ("claimed-by-assistant", "assistant"))
        self.assertEqual(self.dec.events(status="accepted", role="reply"), [])

    # Invariant 4: ambiguous evidence stays unresolved.
    def test_quoted_approval_is_not_the_users_act(self):
        e = self.only("c_quote", "q2")
        self.assertEqual(e.status, "unresolved")
        self.assertIn("quotation", e.why)
        self.assertEqual(self.dec.proposal_status(uid("c_quote", "q1")).status, "unresolved")

    def test_hedges_questions_and_yes_but_stay_unresolved(self):
        for node in ("h2", "h3", "h4"):
            self.assertEqual(self.only("c_hedge", node).status, "unresolved", node)

    def test_bare_yes_to_several_options_is_unresolved_and_a_named_option_is_accepted(self):
        self.assertIn("2 options", self.only("c_opts", "o2").why)
        self.assertEqual(self.only("c_opts", "o2").status, "unresolved")
        named = self.only("c_opts", "o3")
        self.assertEqual(named.status, "accepted")
        self.assertIn("option b", named.why)

    def test_yes_to_a_message_that_proposed_nothing_is_unresolved(self):
        e = self.only("c_noprop", "p2")
        self.assertEqual(e.status, "unresolved")
        self.assertEqual(self.acts("c_noprop", "p1"), [])

    def test_refusals_including_negated_approval_words(self):
        for node in ("n2", "n3", "n4"):
            self.assertEqual(self.only("c_no", node).status, "rejected", node)
        self.assertEqual(self.dec.proposal_status(uid("c_no", "n1")).status, "rejected")

    def test_act_only_on_an_alternate_branch_leaves_the_proposal_unresolved(self):
        self.assertEqual(self.only("c_alt", "a2").branch_status, "alternate")
        st = self.dec.proposal_status(uid("c_alt", "a1"))
        self.assertEqual(st.status, "unresolved")
        self.assertIn("alternate", st.why)
        self.assertEqual([e.message_unit_id for e in st.history], [uid("c_alt", "a2")])

    # Invariant 5: supersession keeps history.
    def test_supersession_keeps_the_earlier_decision_in_history(self):
        standing, history = self.dec.dec_history("DEC-0007")
        self.assertTrue(standing.startswith("superseded"), standing)
        self.assertEqual([e.message_unit_id for e in history], [uid("c_self", "s1"), uid("c_super", "u1")])
        self.assertEqual(history[0].status, "accepted")  # the earlier act is unchanged
        self.assertEqual(self.dec.dec_history("DEC-0042")[0], "referenced only (a mention is not proof of adoption)")

    # Invariant 6: a DEC mention is a reference, not proof of adoption; an assistant claim doesn't change that.
    def test_mention_and_assistant_claim_do_not_adopt_a_decision(self):
        standing, history = self.dec.dec_history("DEC-0099")
        self.assertEqual(standing, "referenced only (a mention is not proof of adoption)")
        self.assertEqual({e.kind for e in history}, {"reference", "assistant-claim"})

    def test_self_decision_is_an_act_on_itself(self):
        e = self.only("c_self", "s1")
        self.assertEqual((e.kind, e.status, e.target_unit_id), ("self-decision", "accepted", uid("c_self", "s1")))
        self.assertEqual(e.dec_ids, ("DEC-0007",))
        self.assertEqual(self.dec.dec_history("DEC-0007")[1][0].kind, "self-decision")

    # Invariant 7: attribution and status survive (every event carries provenance).
    def test_every_event_carries_provenance(self):
        for e in self.dec.events():
            self.assertTrue(e.message_unit_id and e.conversation_id and e.title and e.evidence and e.why, e)
            self.assertIn(e.author_role, ("user", "assistant"))
            self.assertIn(e.branch_status, ("active", "alternate"))
            self.assertIsNotNone(e.ts)

    def test_role_partition_filters_before_anything_else(self):
        self.assertTrue(all(e.author_role == "assistant" for e in self.dec.events(role="reply")))
        self.assertTrue(all(e.author_role == "user" for e in self.dec.events(role="user")))
        with self.assertRaises(ValueError):
            self.dec.events(role="tool")

    def test_rebuild_replaces_and_last_duplicate_wins(self):
        before = len(self.dec.events())
        self.dec.add(self.bundles)
        self.assertEqual(len(self.dec.events()), before)
        changed = write_tree(self.tmp.name, [("c_yes", "storage", "y2", [
            ("y1", "root", "assistant", PROPOSE, t(2026, 3, 1)),
            ("y2", "y1", "user", "No.", t(2026, 3, 1, 13))])], "changed.json")
        self.dec.add(self.bundles + bundles_from_export(changed))
        self.assertEqual(self.only("c_yes", "y2").status, "rejected")
        self.assertEqual(self.dec.proposal_status(uid("c_yes", "y1")).status, "rejected")

    def test_unknown_proposal_raises(self):
        with self.assertRaises(KeyError):
            self.dec.proposal_status(uid("c_yes", "y2"))

    def test_schema_mismatch_raises(self):
        self.index.con.execute("UPDATE meta SET value = 'other' WHERE key = 'decision_schema'")
        with self.assertRaises(ValueError):
            DecisionIndex(self.index)


class CodexFindingsTest(unittest.TestCase):
    """Regressions for Codex's review of a82deea (PR #34): each failed there."""

    CONVS = [
        ("c_q", "questions", "q1", [
            ("q1", "root", "user", "Have I decided to use SQLite?", t(2026, 5, 1)),
        ]),
        ("c_s", "tentative", "s2", [
            ("s1", "root", "user", "Maybe DEC-0002 supersedes DEC-0001.", t(2026, 5, 2)),
            ("s2", "s1", "user", "Are you saying DEC-0004 supersedes DEC-0003?", t(2026, 5, 2, 13)),
        ]),
        ("c_m", "mixed ids", "m1", [
            ("m1", "root", "user", "I've decided to use SQLite (DEC-0010). See DEC-0099 for unrelated background.",
             t(2026, 5, 3)),
        ]),
        ("c_r", "qualified", "r2", [
            ("r1", "root", "assistant", PROPOSE, t(2026, 5, 4)),
            ("r2", "r1", "user", "Yes. But let me think about it first.", t(2026, 5, 4, 13)),
        ]),
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.index = MessageIndex()
        self.dec = DecisionIndex(self.index)
        self.dec.add(bundles_from_export(write_tree(self.tmp.name, self.CONVS)))

    def tearDown(self):
        self.index.close()
        self.tmp.cleanup()

    def test_questioned_self_decision_is_not_accepted(self):
        self.assertNotIn(uid("c_q", "q1"), {e.message_unit_id for e in self.dec.decisions()})
        e = next(e for e in self.dec.events() if e.message_unit_id == uid("c_q", "q1"))
        self.assertEqual(e.status, "unresolved")

    def test_tentative_or_questioned_supersession_does_not_change_standing(self):
        for dec_id in ("DEC-0001", "DEC-0003"):
            standing, history = self.dec.dec_history(dec_id)
            self.assertEqual(standing, "referenced only (a mention is not proof of adoption)", dec_id)
            self.assertEqual([e.status for e in history], ["unresolved"])

    def test_acceptance_adopts_only_ids_in_its_own_sentence(self):
        self.assertTrue(self.dec.dec_history("DEC-0010")[0].startswith("accepted"))
        self.assertEqual(self.dec.dec_history("DEC-0099")[0], "referenced only (a mention is not proof of adoption)")

    def test_negated_approval_phrases_are_refusals(self):  # Codex at c644c45
        for text in ("Do not go ahead.", "Don't ship it.", "Never do that.", "Do not do it.", "Don't approve it."):
            self.assertEqual(classify_reply(text, PROPOSE)[0], "rejection", text)

    def test_fenced_block_approval_is_a_quotation(self):  # Codex at 3ae1f2c
        for text in ("```\nYes, go ahead.\n```", "Example:\n~~~\nApproved, ship it.\n~~~", "```text\nYes, do it."):
            kind, _, why = classify_reply(text, PROPOSE)
            self.assertEqual((kind, why), ("unresolved", "approval words appear only inside a quotation"), text)

    def test_longer_fence_quoting_a_shorter_one_stays_a_quotation(self):  # Codex at 2a41847
        text = "````markdown\n```\nYes, go ahead.\n```\n````"
        self.assertEqual(classify_reply(text, PROPOSE)[0], "unresolved")
        self.assertEqual(unquoted("````\n```\nx\n```\n````\nafter").split(), ["after"])

    def test_options_only_inside_a_quotation_make_no_proposal_and_no_acceptance(self):  # Codex at 2a41847
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        index = MessageIndex()
        self.addCleanup(index.close)
        dec = DecisionIndex(index)
        dec.add(bundles_from_export(write_tree(tmp.name, [("c_f", "fenced", "f2", [
            ("f1", "root", "assistant", "An example config:\n```\nOption A: SQLite.\nOption B: JSON.\n```",
             t(2026, 5, 5)),
            ("f2", "f1", "user", "Let's go with option A.", t(2026, 5, 5, 13))])])))
        self.assertEqual(dec.events(kind="proposal"), [])
        self.assertEqual(dec.decisions(), [])
        for e in dec.events():  # any act it made must target a proposal that exists
            self.assertNotEqual(e.status, "accepted", e)

    def test_fence_inside_a_list_item_is_a_quotation(self):  # Codex at eca1788
        for text in ("- ```text\n  Yes, go ahead.\n  ```", "1. ~~~\n   Approved.\n   ~~~",
                     "* ````\n  ```\n  Yes, do it.\n  ```\n  ````"):
            self.assertEqual(classify_reply(text, PROPOSE)[0], "unresolved", text)
        self.assertEqual(classify_reply("- ```\n  example\n  ```\nYes, go ahead.", PROPOSE)[0], "acceptance")

    def test_list_marker_line_inside_a_fence_does_not_close_it(self):  # Codex at bf81ff0
        self.assertEqual(classify_reply("```markdown\n- ```\nYes, go ahead.\n```", PROPOSE)[0], "unresolved")

    def test_qualification_in_a_later_sentence_keeps_the_reply_unresolved(self):
        e = next(e for e in self.dec.events() if e.message_unit_id == uid("c_r", "r2"))
        self.assertEqual(e.status, "unresolved")
        self.assertEqual(self.dec.proposal_status(uid("c_r", "r1")).status, "unresolved")


class ClassifyTest(unittest.TestCase):
    def test_unquoted_removes_quotes_lines_and_code(self):
        self.assertEqual(unquoted('a "yes" b\n> approved\n`do it` c').split(), ["a", "b", "c"])

    def test_classify_reply_cases(self):
        self.assertEqual(classify_reply("Ship it!", PROPOSE)[0], "acceptance")
        self.assertEqual(classify_reply("Yes. No, wait.", PROPOSE)[0], "unresolved")
        self.assertIsNone(classify_reply("What time is it?", PROPOSE))


if __name__ == "__main__":
    unittest.main()
