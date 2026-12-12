"""Recurrence index (memory-agent plan step 3b, part 1): repeated wording across messages. Synthetic data only."""
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from anamnesis import MessageIndex
from anamnesis.recurrence import RecurrenceIndex, normalise, shingles
from anamnesis.units import bundles_from_export


def t(y, m, d):
    return datetime(y, m, d, 12, tzinfo=timezone.utc).timestamp()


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


BLOCK = ("Rotate the compost weekly, keep the pile damp like a wrung sponge, add brown leaves when it smells "
         "sour, and turn the outer edge into the middle so every part reaches heat before spring planting starts.")
PHRASE = "the river remembers what the map forgets"

CONVS = [
    ("c_a", "compost", "a2", [
        ("a1", "root", "user", "How should I manage the compost pile?", t(2026, 3, 1)),
        ("a2", "a1", "assistant", BLOCK, t(2026, 3, 1)),
        ("a2b", "a1", "assistant", BLOCK + " Regenerated with one extra sentence.", t(2026, 3, 1)),
    ]),
    ("c_b", "garden notes", "b2", [
        # The user pastes the assistant's block a month later, with different case and punctuation.
        ("b1", "root", "user", "From my notes: " + BLOCK.upper().replace(",", ";") + " Does that still hold?",
         t(2026, 4, 2)),
        ("b2", "b1", "assistant", "Yes, that still holds.", t(2026, 4, 2)),
    ]),
    ("c_c", "essay one", "c1", [
        ("c1", "root", "user", f"I keep coming back to it: {PHRASE}, and that is the whole essay.", t(2026, 5, 1)),
    ]),
    ("c_d", "essay two", "d2", [
        ("d1", "root", "assistant", f"You once wrote that {PHRASE}.", t(2026, 6, 1)),
        ("d2", "d1", "user", f"Right, {PHRASE}. Use it as the title.", t(2026, 6, 2)),
    ]),
    ("c_e", "essay three", "e1", [
        ("e1", "root", "user", f"Opening line: {PHRASE}.", t(2026, 7, 1)),
    ]),
    ("c_f", "unrelated", "f1", [
        ("f1", "root", "user", "Book a table for four on Friday near the station, somewhere quiet.", t(2026, 7, 2)),
        ("f2", "f1", "assistant", "", t(2026, 7, 2)),
    ]),
]


def uid(conv, node):
    return f"chatgpt-message:{conv}:{node}"


class Fixture:
    def __init__(self, sample=4, convs=CONVS):
        self.tmp = tempfile.TemporaryDirectory()
        self.bundles = bundles_from_export(write_tree(self.tmp.name, convs))
        self.ix = MessageIndex()
        self.ix.add(self.bundles)
        self.rx = RecurrenceIndex(self.ix, sample=sample)
        self.rx.add(self.bundles)

    def close(self):
        self.ix.close()
        self.tmp.cleanup()


class ShingleTests(unittest.TestCase):
    def test_normalise_folds_case_punctuation_and_width(self):
        self.assertEqual(normalise("Ｒｉｖｅｒ, MAP; forgets!"), ["river", "map", "forgets"])

    def test_sampling_is_the_same_rule_for_every_text(self):
        a = {h for h, _, _ in shingles(BLOCK)}
        b = {h for h, _, _ in shingles("prefix words here. " + BLOCK.upper() + " suffix")}
        self.assertTrue(a)
        self.assertLessEqual(a, b)

    def test_short_text_keeps_no_shingles(self):
        self.assertEqual(shingles("four words only here"), [])


class PasteTests(unittest.TestCase):
    """A block pasted from one conversation into another is found, and attributed to who wrote it first."""

    @classmethod
    def setUpClass(cls):
        cls.f = Fixture()

    @classmethod
    def tearDownClass(cls):
        cls.f.close()

    def test_paste_found_across_conversations_with_provenance(self):
        hits = self.f.rx.near_duplicates(uid("c_b", "b1"), other_conversations=True)
        ids = [h.message_unit_id for h in hits]
        self.assertIn(uid("c_a", "a2"), ids)
        hit = hits[ids.index(uid("c_a", "a2"))]
        self.assertEqual((hit.conversation_id, hit.title, hit.author_role, hit.branch_status),
                         ("c_a", "compost", "assistant", "active"))
        self.assertIn("other conversation", hit.why)
        self.assertNotIn(uid("c_f", "f1"), ids)

    def test_origin_attributes_the_paste_to_the_assistant(self):
        o = self.f.rx.origin(uid("c_b", "b1"))
        self.assertIsNotNone(o)
        self.assertEqual(o.conversation_id, "c_a")
        self.assertEqual(o.author_role, "assistant")
        self.assertIn("repeats earlier assistant text", o.why)

    def test_origin_of_the_first_occurrence_is_none(self):
        self.assertIsNone(self.f.rx.origin(uid("c_a", "a2")))

    def test_regenerated_sibling_is_same_conversation_and_can_be_dropped(self):
        both = self.f.rx.near_duplicates(uid("c_a", "a2"))
        sib = [h for h in both if h.message_unit_id == uid("c_a", "a2b")]
        self.assertEqual(len(sib), 1)
        self.assertIn("same conversation", sib[0].why)
        self.assertNotEqual(sib[0].branch_status, "active")
        cross = self.f.rx.near_duplicates(uid("c_a", "a2"), other_conversations=True)
        self.assertNotIn(uid("c_a", "a2b"), [h.message_unit_id for h in cross])

    def test_role_partition_filters_before_ranking(self):
        user_only = self.f.rx.near_duplicates(uid("c_b", "b1"), role="user")
        self.assertEqual(user_only, [])
        reply = self.f.rx.near_duplicates(uid("c_b", "b1"), role="reply")
        self.assertTrue(reply and all(h.author_role == "assistant" for h in reply))
        with self.assertRaises(ValueError):
            self.f.rx.near_duplicates(uid("c_b", "b1"), role="tool")

    def test_unit_without_text_has_no_matches(self):
        self.assertEqual(self.f.rx.near_duplicates(uid("c_f", "f2")), [])
        with self.assertRaises(KeyError):
            self.f.rx.near_duplicates("chatgpt-message:nope:x")

    def test_same_idea_in_other_words_is_not_wording_recurrence(self):
        # Binds the module's stated limit: paraphrase needs the semantic index, not this one.
        f = Fixture(sample=1, convs=[
            ("p1", "one", "x1", [("x1", "root", "user", "Turn the compost every week and keep it moist.", t(2026, 1, 1))]),
            ("p2", "two", "y1", [("y1", "root", "user", "Each seven days, flip the heap and water it a bit.", t(2026, 2, 1))]),
        ])
        try:
            self.assertEqual(f.rx.near_duplicates(uid("p2", "y1")), [])
        finally:
            f.close()


class PhraseTests(unittest.TestCase):
    """A phrase used across conversations is listed once, with every occurrence and who used it first."""

    @classmethod
    def setUpClass(cls):
        cls.f = Fixture(sample=1)  # a seven-word phrase is shorter than sampling reliably keeps

    @classmethod
    def tearDownClass(cls):
        cls.f.close()

    def test_recurring_phrase_across_four_conversations(self):
        ph = [p for p in self.f.rx.phrases(min_conversations=3) if p.gram == "the river remembers what the"]
        self.assertEqual(len(ph), 1)
        p = ph[0]
        self.assertEqual(p.conversations, 3)
        self.assertEqual({h.conversation_id for h in p.hits}, {"c_c", "c_d", "c_e"})
        self.assertEqual(p.first.message_unit_id, uid("c_c", "c1"))
        self.assertEqual(p.first.author_role, "user")
        self.assertEqual([h.ts for h in p.hits], sorted(h.ts for h in p.hits))

    def test_user_partition_drops_the_assistant_quote(self):
        p = [p for p in self.f.rx.phrases(min_conversations=3, role="user")
             if p.gram == "the river remembers what the"][0]
        self.assertNotIn(uid("c_d", "d1"), [h.message_unit_id for h in p.hits])
        self.assertTrue(all(h.author_role == "user" for h in p.hits))

    def test_threshold_excludes_phrases_in_fewer_conversations(self):
        grams = {p.gram for p in self.f.rx.phrases(min_conversations=4)}
        self.assertNotIn("the river remembers what the", grams)


class StoreTests(unittest.TestCase):
    @staticmethod
    def edited(bundle, node, text):
        msgs = [replace(m, text=text) if m.node_id == node else m for m in bundle.messages]
        return replace(bundle, messages=msgs)

    def test_readd_replaces_rows(self):
        f = Fixture()
        try:
            b = [x for x in f.bundles if x.conversation_id == "c_b"][0]
            f.rx.add([self.edited(b, "b1", "Nothing pasted any more.")])
            self.assertEqual(f.rx.near_duplicates(uid("c_b", "b1")), [])
            n = f.ix.con.execute("SELECT COUNT(*) FROM rec_units WHERE message_unit_id = ?",
                                 (uid("c_b", "b1"),)).fetchone()[0]
            self.assertEqual(n, 1)
        finally:
            f.close()

    def test_duplicate_unit_in_one_call_keeps_the_last(self):
        f = Fixture()
        try:
            b = [x for x in f.bundles if x.conversation_id == "c_b"][0]
            f.rx.add([b, self.edited(b, "b1", "Replaced text with nothing shared.")])
            self.assertEqual(f.rx.near_duplicates(uid("c_b", "b1")), [])
            f.rx.add([self.edited(b, "b1", "Replaced text with nothing shared."), b])
            self.assertTrue(f.rx.near_duplicates(uid("c_b", "b1")))
        finally:
            f.close()

    def test_other_settings_on_the_same_store_raise(self):
        f = Fixture()
        try:
            with self.assertRaises(ValueError):
                RecurrenceIndex(f.ix, sample=2)
            RecurrenceIndex(f.ix, sample=4)  # same settings reopen
            with self.assertRaises(ValueError):
                RecurrenceIndex(f.ix, n=1)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
