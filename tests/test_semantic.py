"""Semantic index, speaker partition and RRF fusion (memory-agent plan step 2). Synthetic data only.

Requirements: R-MEM-6 (model_id on every vector row), R-ENG-1 (no-install core) (implementer mapping).
"""
from __future__ import annotations

import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from anamnesis import HashingEmbedder, MessageIndex, VectorIndex, hybrid_search, rrf
from anamnesis import vectors as vectors_mod
from anamnesis.embedders_local import EmbedderUnavailable, load_embedder
from anamnesis.units import bundles_from_export

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "experiments" / "embedding-probe" / "fixture.json"


def write_export(tmp: str, conversations) -> Path:
    """conversations: [(conv_id, title, [(role, text), ...])] as one linear ChatGPT-style export."""
    out = []
    for c, (cid, title, turns) in enumerate(conversations):
        mapping, parent = {"root": {"id": "root", "message": None, "parent": None, "children": []}}, "root"
        for i, (role, text) in enumerate(turns):
            nid = f"{cid}-m{i}"
            mapping[nid] = {"id": nid, "parent": parent, "children": [],
                            "message": {"id": nid, "author": {"role": role}, "create_time": 1800000000 + 100 * c + i,
                                        "content": {"content_type": "text", "parts": [text]}}}
            mapping[parent]["children"].append(nid)
            parent = nid
        out.append({"id": cid, "title": title, "mapping": mapping, "current_node": parent})
    path = Path(tmp) / "conversations.json"
    path.write_text(json.dumps(out), encoding="utf-8")
    return path


class SynonymEmbedder:
    """Test stand-in for a semantic model: maps a few synonyms to one bucket, so a paraphrase with no
    shared word still matches. Deterministic and dependency-free."""

    SYN = {"holiday": "trip", "vacation": "trip", "trip": "trip", "lisbon": "portugal", "portugal": "portugal",
           "moved": "resched", "rescheduled": "resched", "postponed": "resched"}

    def __init__(self) -> None:
        self.inner = HashingEmbedder(64)
        self.model_id, self.dim = "test:synonym-64", 64

    def embed(self, texts):
        mapped = [" ".join(self.SYN.get(w, w) for w in re.findall(r"\w+", t.lower())) for t in texts]
        return self.inner.embed(mapped)


CONVS = [
    ("c_trip", "travel", [("user", "The Lisbon vacation got postponed to May."),
                          ("assistant", "Noted, I moved the flights.")]),
    ("c_bread", "baking", [("user", "My sourdough starter smells of acetone."),
                           ("assistant", "Feed it more often; acetone means it is hungry.")]),
    ("c_prs", "workflow", [("user", "I only look at green pull requests."),
                           ("assistant", "Then lanes mark finished pull requests ready.")]),
]


class Fixture:
    def __init__(self, convs=CONVS):
        self.tmp = tempfile.TemporaryDirectory()
        self.bundles = bundles_from_export(write_export(self.tmp.name, convs))
        self.ix = MessageIndex()
        self.ix.add(self.bundles)

    def close(self):
        self.ix.close()
        self.tmp.cleanup()


class VectorIndexTests(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()
        self.vix = VectorIndex(self.f.ix)

    def tearDown(self):
        self.f.close()

    def test_every_row_has_model_id_and_dim(self):
        emb = HashingEmbedder(32)
        self.assertEqual(self.vix.add(self.f.bundles, emb), 6)
        rows = self.f.ix.con.execute("SELECT model_id, dim, length(vec) FROM vectors").fetchall()
        self.assertEqual({(m, d) for m, d, _ in rows}, {(emb.model_id, 32)})
        self.assertTrue(all(n == 32 * 4 for _, _, n in rows))  # float32

    def test_readd_is_skipped_and_models_are_separate_indices(self):
        a, b = HashingEmbedder(32), SynonymEmbedder()
        self.vix.add(self.f.bundles, a)
        self.assertEqual(self.vix.add(self.f.bundles, a), 0)
        self.vix.add(self.f.bundles, b)
        self.assertEqual(self.vix.models(), sorted([a.model_id, b.model_id]))
        self.assertEqual(self.vix.count(a.model_id), 6)
        # a model that indexed nothing finds nothing; vectors of other models are never compared
        self.assertEqual(self.vix.search("acetone", HashingEmbedder(16)), [])

    def test_role_partition_keeps_model_text_out_of_user_search(self):
        emb = HashingEmbedder(64)
        self.vix.add(self.f.bundles, emb)
        for role, expect in (("user", {"user"}), ("reply", {"assistant"})):
            hits = self.vix.search("acetone pull requests", emb, role=role, limit=10)
            self.assertTrue(hits)
            self.assertEqual({h.author_role for h in hits}, expect)
        lex = self.f.ix.search("acetone", role="user")
        self.assertEqual([h.author_role for h in lex], ["user"])
        with self.assertRaises(ValueError):
            self.vix.search("x", emb, role="system")

    def test_paraphrase_found_by_semantic_only(self):
        emb = SynonymEmbedder()
        self.vix.add(self.f.bundles, emb)
        query = "Portugal holiday rescheduled"
        self.assertEqual(self.f.ix.search(query), [])  # no shared word: lexical misses it
        hits = hybrid_search(self.f.ix, query, embedder=emb, vectors=self.vix, limit=3)
        self.assertEqual(hits[0].conversation_id, "c_trip")
        self.assertEqual(set(hits[0].found_by), {"semantic"})
        self.assertIn("Lisbon", hits[0].text)

    def _edited_bundles(self):
        """The same conversations with the bread message's text replaced (same unit ids)."""
        convs = [(cid, title, [(r, "Rye loaves need a long cold proof." if "acetone." in t and r == "user" else t)
                               for r, t in turns]) for cid, title, turns in CONVS]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return bundles_from_export(write_export(tmp.name, convs))

    def test_stale_vector_is_not_scored_against_new_text(self):
        # Codex review of bb6d7b5: a vector from the old text must not rank the replacement text.
        a, b = HashingEmbedder(64), SynonymEmbedder()
        self.vix.add(self.f.bundles, a)
        self.vix.add(self.f.bundles, b)
        edited = self._edited_bundles()
        self.f.ix.add(edited)
        self.vix.add(edited, a)  # only model a is re-run
        rye = "Rye loaves need a long cold proof."
        # model b still holds a vector of the old acetone text: it is ignored, never paired with the new text
        stale = self.vix.search("sourdough starter smells of acetone", b, role="user", limit=10)
        self.assertNotIn(rye, [h.text for h in stale])
        self.assertEqual(len(stale), 2)  # the two unchanged user turns only
        # model a was re-run, so it finds the new text
        self.assertEqual(self.vix.search("rye loaves cold proof", a, role="user")[0].text, rye)

    def test_last_occurrence_of_a_unit_wins(self):
        # Codex review of bb6d7b5: [older, newer] must leave the newer version's vector, as MessageIndex does.
        emb = HashingEmbedder(64)
        edited = self._edited_bundles()
        self.f.ix.add(edited)
        self.vix.add(edited, emb)
        self.vix.add(list(self.f.bundles) + list(edited), emb)
        hits = self.vix.search("rye loaves cold proof", emb, role="user")
        self.assertEqual(hits[0].text, "Rye loaves need a long cold proof.")
        unit_id = hits[0].message_unit_id
        stored = self.f.ix.con.execute("SELECT v.content_hash = u.content_hash FROM vectors v JOIN units u"
                                       " USING (message_unit_id) WHERE message_unit_id = ? AND model_id = ?",
                                       (unit_id, emb.model_id)).fetchone()[0]
        self.assertEqual(stored, 1)

    def test_units_without_content_hash_still_detect_text_changes(self):
        # Copilot review of #45: with content_hash None on both versions, None == None skipped re-embedding
        # and the search join paired the old vector with the new text.
        import dataclasses

        def unhashed(bundles):
            return [dataclasses.replace(b, messages=[dataclasses.replace(u, content_hash=None) for u in b.messages])
                    for b in bundles]

        a, b = HashingEmbedder(64), SynonymEmbedder()
        old = unhashed(self.f.bundles)
        self.f.ix.add(old)
        self.vix.add(old, a)
        self.vix.add(old, b)
        edited = unhashed(self._edited_bundles())
        self.f.ix.add(edited)
        rye = "Rye loaves need a long cold proof."
        # model b holds only the old text's vector: it must not rank the new text
        self.assertNotIn(rye, [h.text for h in self.vix.search("sourdough starter smells of acetone", b, role="user")])
        # re-adding re-embeds exactly the changed unit for model a
        self.assertEqual(self.vix.add(edited, a), 1)
        self.assertEqual(self.vix.search("rye loaves cold proof", a, role="user")[0].text, rye)
        self.assertEqual(self.vix.add(edited, a), 0)  # unchanged text stays cached

    def test_pure_python_and_numpy_rank_the_same(self):
        emb = HashingEmbedder(64)
        self.vix.add(self.f.bundles, emb)
        first = [h.message_unit_id for h in self.vix.search("pull requests green", emb)]
        with mock.patch.object(vectors_mod, "_numpy", return_value=None):
            second = [h.message_unit_id for h in self.vix.search("pull requests green", emb)]
        self.assertEqual(first, second)


class FusionTests(unittest.TestCase):
    def test_rrf_scores_and_found_by(self):
        fused = rrf({"lexical": ["a", "b", "c"], "semantic": ["b", "d"]}, k=60)
        ids = [u for u, _, _ in fused]
        self.assertEqual(ids[0], "b")  # in both
        b = dict((u, (s, f)) for u, s, f in fused)["b"]
        self.assertAlmostEqual(b[0], 1 / 62 + 1 / 61)
        self.assertEqual(b[1], {"lexical": 2, "semantic": 1})
        self.assertEqual(dict((u, f) for u, _, f in fused)["d"], {"semantic": 2})
        self.assertEqual(rrf({"x": ["a", "a", "b"]})[1][2], {"x": 2})  # duplicates don't take two ranks

    def test_lexical_only_without_embedder(self):
        f = Fixture()
        try:
            hits = hybrid_search(f.ix, "acetone")
            self.assertTrue(hits)
            self.assertTrue(all(set(h.found_by) == {"lexical"} for h in hits))
            self.assertEqual(hits[0].conversation_id, "c_bread")
            self.assertTrue(hits[0].text)
        finally:
            f.close()

    def test_both_indices_named_when_both_find_it(self):
        f = Fixture()
        try:
            emb = HashingEmbedder(64)
            VectorIndex(f.ix).add(f.bundles, emb)
            hits = hybrid_search(f.ix, "sourdough acetone", embedder=emb)
            self.assertEqual(set(hits[0].found_by), {"lexical", "semantic"})
            user_only = hybrid_search(f.ix, "sourdough acetone", embedder=emb, role="user")
            self.assertEqual({h.author_role for h in user_only}, {"user"})
        finally:
            f.close()


class OptionalEmbedderTests(unittest.TestCase):
    def test_missing_package_says_how_to_install(self):
        with mock.patch("importlib.import_module", side_effect=ImportError("no")):
            with self.assertRaises(EmbedderUnavailable) as cm:
                load_embedder("wordllama")
        self.assertIn("anamnesis[semantic]", str(cm.exception))
        with self.assertRaises(EmbedderUnavailable):
            load_embedder("nope")


@unittest.skipUnless(importlib.util.find_spec("wordllama"), "optional extra anamnesis[semantic] not installed")
class ProbeFixtureWithWordLlama(unittest.TestCase):
    """The embedding probe's fixture (experiments/embedding-probe), now run through the engine."""

    def test_probe_fixture_recall(self):
        data = json.loads(PROBE.read_text())
        convs = [(c["id"], c["id"], [("user" if s == "human" else "assistant", t) for s, t in c["messages"]])
                 for c in data["conversations"]]
        f = Fixture(convs)
        try:
            emb = load_embedder("wordllama")
            VectorIndex(f.ix).add(f.bundles, emb)
            top3 = 0
            for q in data["queries"]:
                hits = hybrid_search(f.ix, q["q"], embedder=emb, limit=10)
                convs_ranked = list(dict.fromkeys(h.conversation_id for h in hits))
                top3 += q["gold"] in convs_ranked[:3]
            # probe result (2026-11-15): hybrid recall@3 = 1.000 at conversation level; allow one miss
            self.assertGreaterEqual(top3, len(data["queries"]) - 1)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
