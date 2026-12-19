"""Tests for the governed-library prototype (experiments/library-mcp; docs/design/libraries-as-mcp-servers.md).

Reviewer guide: synthetic data only. These cover the rules (who sees what, versions, withdrawal), not the MCP
transport; experiments/library-mcp/stdio_check.py drives the real server and needs a Telosmith checkout.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "library-mcp"))
import governed_library as gl  # noqa: E402

BY = {"by": "owner", "basis": "test"}


class LibraryPrototype(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = gl.build_demo(Path(tmp.name) / "demo")
        self.owner, self.lane, self.stranger = (gl.Reader(self.lib, n) for n in ("owner-local", "lane", "stranger"))

    def items(self, reader):
        return {i["item"]: i for i in reader.list()["items"]}

    def assertNotFound(self, reader, ref):
        with self.assertRaises(gl.LibraryError) as cm:
            reader.get(ref)
        self.assertEqual(str(cm.exception), gl.NOT_FOUND)

    def test_a_quote_is_verbatim_and_its_ref_resolves_to_the_same_passage(self):
        hit = self.stranger.search("emergent routing", limit=1)["hits"][0]
        got = self.stranger.get(hit["ref"])
        self.assertEqual(got["passages"], [{k: hit[k] for k in got["passages"][0]}])
        self.assertIn(json.dumps(hit["text"])[1:-1], self.lib.text(self.lib.at()[1].revisions["irrigation-thread"][0].object))

    def test_an_old_version_returns_the_old_text_and_says_it_is_old(self):
        old = self.lib.at()[0]
        self.lib.admit("watering-rule-2", "Water on Mondays.", title="Watering rule, second", level="public", **BY)
        then = self.stranger.get(f"demo@{old}/watering-rule-2")
        self.assertIn("second day", then["passages"][0]["text"])
        self.assertFalse(then["item"]["latest_revision"])
        self.assertIn("Mondays", self.stranger.get("watering-rule-2")["passages"][0]["text"])

    def test_a_version_this_ledger_never_had_is_refused(self):
        self.assertNotFound(self.stranger, "demo@3-0000000000000000/watering-rule-1")
        self.assertNotFound(self.stranger, "other@1-0000000000000000/watering-rule-1")

    def test_a_superseded_item_stays_readable_is_marked_and_ranks_after_its_successor(self):
        hits = self.stranger.search("water the north bed", limit=99)["hits"]
        order = [h["item"] for h in hits if h["item"].startswith("watering")]
        self.assertEqual(order, ["watering-rule-2", "watering-rule-1"])
        self.assertTrue(hits[-1]["superseded"])
        self.assertEqual(hits[-1]["superseded_by"], "watering-rule-2")

    def test_catalogued_is_not_retrievable(self):
        card = self.items(self.lane)["valve-package"]
        self.assertFalse(card["retrievable"])
        self.assertNotIn("basis", card)
        self.assertEqual(self.lane.get("valve-package")["passages"], [])
        self.assertEqual(self.lane.search("valvekit")["hits"], [])

    def test_an_item_a_reader_may_not_list_looks_like_one_that_does_not_exist(self):
        self.assertNotIn("valve-package", self.items(self.stranger))
        self.assertNotFound(self.stranger, "valve-package")
        self.assertNotFound(self.stranger, "no-such-item")

    def test_local_only_text_never_goes_to_a_hosted_reader(self):
        self.assertEqual(self.lane.get("soil-readings")["passages"], [])
        self.assertEqual(self.lane.search("broken probe")["hits"], [])
        self.assertTrue(self.owner.get("soil-readings")["passages"])

    def test_a_summary_is_as_private_as_its_most_private_source(self):
        self.assertNotIn("garden-summary", self.items(self.lane))
        card = self.owner.get("garden-summary")["item"]
        self.assertEqual(card["class"], "derived")
        self.assertEqual([ref.split("/")[1] for ref in card["derived_from"]], ["watering-rule-2", "neighbour-note"])

    def test_a_released_summary_does_not_name_its_hidden_source(self):
        self.lib.admit("garden-public", "Every second day.", title="Public summary", level="public",
                       derived_from=("watering-rule-2", "neighbour-note"), release_basis="owner read it", **BY)
        card = self.stranger.get("garden-public")["item"]
        self.assertEqual([ref.split("/")[1] for ref in card["derived_from"]], ["watering-rule-2"])
        self.assertFalse(card["derived_from_complete"])
        self.assertNotIn("neighbour", json.dumps(card))

    def test_a_summary_says_when_its_source_has_changed(self):
        self.lib.admit("neighbour-note", "Any time is fine now.", title="A note from next door", level="private", **BY)
        card = self.owner.get("garden-summary")["item"]
        self.assertTrue(card["sources_changed"])
        used = self.owner.get(card["derived_from"][1])  # still resolves to the revision the summary was made from
        self.assertIn("before seven", used["passages"][0]["text"])
        self.assertEqual(used["item"]["ref"], card["derived_from"][1])

    def test_withdrawal_reaches_every_version_and_every_summary(self):
        ref = f"demo@{self.lib.at()[0]}/neighbour-note"
        self.lib.withdraw("neighbour-note", by="owner", reason="asked to forget", erase=True)
        got = self.owner.get(ref)
        self.assertEqual((got["passages"], got["item"]["erased"]), ([], True))
        self.assertNotIn("title", got["item"])
        summary = self.owner.get("garden-summary")
        self.assertEqual(summary["passages"], [])
        self.assertNotIn("title", summary["item"])  # a title can repeat the source
        self.assertNotIn("not to water before seven", "".join(
            p.read_text(encoding="utf-8") for p in self.lib.root.rglob("*") if p.is_file()))

    def test_tightening_an_item_also_covers_its_older_versions(self):
        old = self.lib.at()[0]
        self.lib.admit("watering-rule-1", "Moved.", title="Watering rule, first", level="private", **BY)
        self.assertNotFound(self.stranger, f"demo@{old}/watering-rule-1")

    def test_only_an_admitter_changes_the_library_and_a_refusal_writes_nothing(self):
        before = (self.lib.at()[0], sorted((self.lib.root / "objects").iterdir()))
        with self.assertRaises(gl.LibraryError):
            self.lib.admit("x", "text", title="x", by="lane", basis="I was told to", level="public")
        with self.assertRaises(gl.LibraryError):
            self.lib.withdraw("watering-rule-1", by="lane", reason="no")
        self.assertEqual(before, (self.lib.at()[0], sorted((self.lib.root / "objects").iterdir())))

    def test_an_item_cannot_become_its_own_source(self):
        with self.assertRaises(gl.LibraryError):
            self.lib.admit("neighbour-note", "loop", title="loop", level="private",
                           derived_from=("garden-summary",), **BY)

    def test_text_changed_outside_the_library_is_refused(self):
        oid = self.lib.at()[1].revisions["watering-rule-1"][0].object
        path = self.lib.root / "objects" / f"{oid}.json"
        path.write_text(path.read_text(encoding="utf-8").replace("every day", "never"), encoding="utf-8")
        with self.assertRaises(gl.LibraryError):
            self.stranger.get("watering-rule-1")

    def test_shared_sources_are_judged_once_per_read(self):
        names = ["watering-rule-1", "watering-rule-2"]
        for n in range(40):  # each from the two before it: without sharing, the work doubles every step or so
            names.append(f"mix-{n}")
            self.lib.admit(names[-1], "x", title="x", level="public", derived_from=tuple(names[-3:-1]), **BY)
        calls, judge = [], self.owner._policy
        self.owner._policy = lambda now, rev: calls.append(1) or judge(now, rev)
        self.owner.list()
        self.assertLess(len(calls), 2000)

    def test_a_hidden_successor_is_signalled_but_never_named(self):
        self.lib.admit("rule-3", "hidden text", title="hidden title", level="private",
                       supersedes="watering-rule-2", **BY)
        card = self.stranger.get("watering-rule-2")["item"]
        self.assertEqual((card["superseded"], card["superseded_by"]), (True, None))
        self.assertNotIn("rule-3", json.dumps(self.stranger.list()))

    def test_the_owner_can_ask_what_an_item_fed(self):
        self.assertEqual(self.lib.fed("neighbour-note"), ["garden-summary"])
        self.assertEqual(self.lib.fed("garden-summary"), [])

    def test_a_setting_the_code_does_not_enforce_is_refused(self):
        path = self.lib.root / "library.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**config, "sealed": ["neighbour-note"]}), encoding="utf-8")
        with self.assertRaises(gl.LibraryError):
            gl.Library(self.lib.root)

    def test_every_result_says_it_grants_nothing(self):
        for result in (self.lane.describe(), self.lane.list(), self.lane.search("water"), self.lane.get("watering-rule-1")):
            self.assertTrue(result["authority"].startswith("none:"))
            self.assertIn("read_at", result)


if __name__ == "__main__":
    unittest.main()
