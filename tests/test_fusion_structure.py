"""Fusion wiring of the structural indices into `hybrid_search` (memory-agent plan §2.5). Synthetic data only."""
from __future__ import annotations

import unittest

from anamnesis import hybrid_search
from anamnesis.structure import parse_period
from tests.test_structure import NOW, Fixture, uid


class FusionStructureTests(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()

    def tearDown(self):
        self.f.close()

    def search(self, q, **kw):
        return hybrid_search(self.f.ix, q, structure=self.f.sx, **kw)

    def test_without_cues_nothing_changes(self):
        plain = hybrid_search(self.f.ix, "draft")
        wired = self.search("draft")
        self.assertEqual([(h.message_unit_id, h.found_by) for h in plain],
                         [(h.message_unit_id, h.found_by) for h in wired])
        self.assertTrue(all(h.why == {} for h in wired))

    def test_specific_period_filters_every_index(self):
        # "booked" (June) and "drafted" (April) both match lexically on their own
        both = {h.conversation_id for h in self.search("drafted OR booked")}
        self.assertEqual(both, {"c_spring", "c_june"})
        hits = self.search("drafted OR booked", period=parse_period("last spring", now=NOW))
        self.assertEqual({h.conversation_id for h in hits}, {"c_spring"})
        self.assertTrue(all(h.why["time"].startswith("time: ") for h in hits))

    def test_fuzzy_period_boosts_but_adds_nothing(self):
        cue = parse_period("around last spring", now=NOW)
        hits = self.search("drafted OR booked OR lanes", period=cue)
        ids = [h.message_unit_id for h in hits]
        self.assertIn(uid("c_nov", "n1"), ids)  # found lexically, outside the margin: kept, not boosted
        self.assertNotIn("time", next(h for h in hits if h.message_unit_id == uid("c_nov", "n1")).found_by)
        # the in-window hit is time rank 1, gains score over the uncued search, and says why
        s2 = uid("c_spring", "s2")
        before = next(h for h in self.search("drafted OR booked OR lanes") if h.message_unit_id == s2)
        after = next(h for h in hits if h.message_unit_id == s2)
        self.assertEqual(after.found_by["time"], 1)
        self.assertGreater(after.score, before.score)
        self.assertEqual(after.why["time"], "time: in window")
        june = next(h for h in hits if h.conversation_id == "c_june")
        self.assertEqual(june.why["time"], "time: 2 days outside window")
        # nothing time-only: "s3" ("Merged. Thanks.") is in the window but matches no content index
        self.assertNotIn(uid("c_spring", "s3"), ids)

    def test_link_finds_units_and_respects_role(self):
        hits = self.search("zzzunmatched", link=("pr", "example-org/garden#7"))
        self.assertEqual([h.message_unit_id for h in hits], [uid("c_spring", "s2")])
        self.assertEqual(hits[0].found_by, {"link": 1})
        self.assertEqual(hits[0].why["link"], "link: pr example-org/garden#7")
        self.assertEqual(hits[0].title, "garden plan")
        self.assertIn("pull/7", hits[0].text)
        self.assertEqual(self.search("zzzunmatched", link=("pr", "example-org/garden#7"), role="user"), [])

    def test_link_and_lexical_fuse(self):
        hits = self.search("drafted", link=("pr", "example-org/garden#7"))
        self.assertEqual(hits[0].message_unit_id, uid("c_spring", "s2"))
        self.assertEqual(set(hits[0].found_by), {"lexical", "link"})

    def test_link_honours_active_only(self):
        hits = self.search("zzzunmatched", link=("ref", "example-org/garden#9"))
        self.assertEqual([h.message_unit_id for h in hits], [uid("c_spring", "s2b")])
        self.assertEqual(self.search("zzzunmatched", link=("ref", "example-org/garden#9"), active_only=True), [])

    def test_numbered_link_matches_pr_issue_and_bare_ref(self):
        # Codex review of #46 (b34a44a): resolving a cue to `pr` lost a bare `owner/repo#N` mention (`ref`).
        hits = self.search("zzzunmatched", link=("pr", "example-org/garden#9"))
        self.assertEqual([h.message_unit_id for h in hits], [uid("c_spring", "s2b")])
        hits = self.search("zzzunmatched", link=("ref", "example-org/garden#7"))
        self.assertEqual([h.message_unit_id for h in hits], [uid("c_spring", "s2")])

    def test_specific_period_is_applied_before_the_depth_cap(self):
        # Copilot review of #45: out-of-window matches filling `depth` hid the only in-window match.
        spring = parse_period("last spring", now=NOW)
        lexical = [h.message_unit_id for h in hybrid_search(self.f.ix, "drafted OR booked OR lanes", depth=50)]
        self.assertNotEqual(lexical[0], uid("c_spring", "s2"))  # an out-of-window match ranks first
        hits = self.search("drafted OR booked OR lanes", period=spring, depth=1)
        self.assertEqual([h.message_unit_id for h in hits], [uid("c_spring", "s2")])
        hits = self.search("zzzunmatched", link=("pr", "example-org/garden#7"), period=spring, depth=1)
        self.assertEqual([h.message_unit_id for h in hits], [uid("c_spring", "s2")])

    def test_cues_need_a_structure_index(self):
        with self.assertRaises(ValueError):
            hybrid_search(self.f.ix, "draft", period=parse_period("last spring", now=NOW))
        with self.assertRaises(ValueError):
            hybrid_search(self.f.ix, "draft", link=("pr", "x/y#1"))


if __name__ == "__main__":
    unittest.main()
