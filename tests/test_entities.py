"""Entities and aliases (memory-agent plan step 3a, part 2). Synthetic data only: invented names."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from anamnesis import MessageIndex
from anamnesis.entities import EntityIndex, extract_alias_evidence, load_overrides
from anamnesis.units import bundles_from_export


def t(y, m, d):
    return datetime(y, m, d, 12, tzinfo=timezone.utc).timestamp()


def write_export(tmp: str, conversations) -> Path:
    """conversations: [(conv_id, title, [(node, role, text, time)])], one linear branch each."""
    out = []
    for cid, title, nodes in conversations:
        mapping = {"root": {"id": "root", "message": None, "parent": None, "children": []}}
        parent = "root"
        for node, role, text, when in nodes:
            mapping[node] = {"id": node, "parent": parent, "children": [], "message": {
                "id": node, "author": {"role": role}, "create_time": when,
                "content": {"content_type": "text", "parts": [text]}}}
            mapping[parent]["children"].append(node)
            parent = node
        out.append({"id": cid, "title": title, "mapping": mapping, "current_node": parent})
    path = Path(tmp) / "conversations.json"
    path.write_text(json.dumps(out), encoding="utf-8")
    return path


CONVS = [
    ("c1", "writing tool", [
        ("a1", "user", "Sketching Quillwork, the script editor.", t(2026, 2, 3)),
        ("a2", "assistant", "Quillwork could split scenes into cards.", t(2026, 2, 3)),
    ]),
    ("c2", "rename", [
        ("b1", "user", "We renamed Quillwork to Lanternfish; the old name clashed.", t(2026, 6, 9)),
        ("b2", "assistant", "Noted: Lanternfish (formerly Quillwork).", t(2026, 6, 9)),
    ]),
    ("c3", "later", [
        ("d1", "user", "Lanternfish needs an export button.", t(2026, 9, 1)),
        ("d2", "assistant", "Maybe call the exporter Driftnet, aka the Bundler.", t(2026, 9, 1)),
        ("d3", "assistant", "Suggestion: Lanternfish is now Glowworm.", t(2026, 9, 1)),
    ]),
    ("c4", "people", [
        ("p1", "user", "Talked to Mira Holt (aka Mimi) about the garden.", t(2026, 10, 2)),
        ("p2", "user", "Mimi says the tomatoes are in.", t(2026, 10, 3)),
    ]),
]


def uid(conv, node):
    return f"chatgpt-message:{conv}:{node}"


class Fixture:
    def __init__(self, overrides=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.bundles = bundles_from_export(write_export(self.tmp.name, CONVS))
        self.ix = MessageIndex()
        self.ix.add(self.bundles)
        self.ex = EntityIndex(self.ix, overrides)
        self.ex.add(self.bundles)

    def close(self):
        self.ix.close()
        self.tmp.cleanup()


class ExtractTest(unittest.TestCase):
    def test_rename_forms(self):
        cases = {
            "We renamed Quillwork to Lanternfish today.": ("Quillwork", "Lanternfish"),
            "Lanternfish (formerly Quillwork) ships.": ("Quillwork", "Lanternfish"),
            "Lanternfish, previously known as Quillwork, ships.": ("Quillwork", "Lanternfish"),
            "Quillwork is now called Lanternfish.": ("Quillwork", "Lanternfish"),
            "Rename plan: Quillwork -> Lanternfish": ("Quillwork", "Lanternfish"),
            "Renamed `old-tool` to `New Tool`.": ("old-tool", "New Tool"),
        }
        for text, (old, new) in cases.items():
            with self.subTest(text=text):
                self.assertIn(("rename", old, new), extract_alias_evidence(text))

    def test_aka_and_non_names(self):
        self.assertEqual(extract_alias_evidence("Mira Holt (aka Mimi) called."), [("aka", "Mira Holt", "Mimi")])
        # pronouns and lower-case words are not names; an arrow without "rename" is not a rename
        self.assertEqual(extract_alias_evidence("It is now Done. The build is now green."), [])
        self.assertEqual(extract_alias_evidence("Flow: Intake -> Review -> Merge"), [])
        # a name ending in "aka" is not a nickname marker
        self.assertEqual(extract_alias_evidence("Osaka Station is busy. Tanaka Hiroshi called."), [])

    def test_denied_or_questioned_renames_are_not_evidence(self):
        for text in ("We have not renamed Alder to Birch.", "We haven't renamed Alder to Birch.",
                     "I never renamed Alder to Birch.", "Should we rename Alder to Birch?",
                     "Is Alder now Birch?", "Alder is no longer going to be renamed to Birch."):
            with self.subTest(text=text):
                self.assertEqual(extract_alias_evidence(text), [])
        self.assertEqual(extract_alias_evidence("Not sure why, but we renamed Alder to Birch."),
                         [("rename", "Alder", "Birch")])  # a negation in another clause does not deny it

    def test_a_rename_said_again_is_kept_but_one_statement_counts_once(self):
        text = "Renamed Alder to Birch. Renamed Birch to Cedar. Renamed Cedar to Alder. Renamed Alder to Birch."
        self.assertEqual([e[1:] for e in extract_alias_evidence(text)],
                         [("Alder", "Birch"), ("Birch", "Cedar"), ("Cedar", "Alder"), ("Alder", "Birch")])
        self.assertEqual(extract_alias_evidence("Renamed Alder -> Birch."), [("rename", "Alder", "Birch")])

    def test_evidence_follows_textual_order_across_forms(self):
        self.assertEqual(extract_alias_evidence("Birch (formerly Alder). Later we renamed Birch to Cedar."),
                         [("rename", "Alder", "Birch"), ("rename", "Birch", "Cedar")])


class EntityIndexTest(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()
        self.ex = self.f.ex

    def tearDown(self):
        self.f.close()

    def test_rename_groups_names_and_newest_name_is_canonical(self):
        ent = self.ex.resolve("quillwork", trust="user")
        self.assertEqual(ent.canonical, "Lanternfish")
        al = {a.name: a for a in ent.aliases}
        self.assertEqual(set(al), {"Quillwork"})
        self.assertEqual(al["Quillwork"].source, "derived")
        self.assertEqual(al["Quillwork"].stated_by, ("user",))
        self.assertEqual(al["Quillwork"].support, (uid("c2", "b1"),))

    def test_assistant_only_rename_is_kept_apart_under_user_trust(self):
        # the assistant floated "Lanternfish is now Glowworm"; the user never said it
        self.assertEqual(self.ex.resolve("Glowworm"), None)  # trust="user" is the default
        self.assertEqual(self.ex.resolve("Lanternfish").canonical, "Lanternfish")
        loose = self.ex.resolve("Glowworm", trust="any")  # shown on request, labelled as the assistant's
        self.assertEqual(loose.canonical, "Glowworm")
        self.assertEqual({a.name: a.stated_by for a in loose.aliases}["Lanternfish"], ("assistant", "user"))
        self.assertEqual({a.name: a.stated_by for a in loose.aliases}["Quillwork"], ("assistant", "user"))
        self.assertEqual(self.ex.resolve("Driftnet"), None)  # an assistant's nickname, too
        self.assertEqual(self.ex.resolve("Driftnet", trust="any").aliases[0].stated_by, ("assistant",))

    def test_mentions_find_older_name_with_why_and_provenance(self):
        hits = self.ex.mentions("Lanternfish", trust="user")
        ids = [h.message_unit_id for h in hits]
        self.assertEqual(ids, [uid("c1", "a1"), uid("c1", "a2"), uid("c2", "b1"), uid("c2", "b2"),
                               uid("c3", "d1"), uid("c3", "d3")])  # by time
        first = hits[0]
        self.assertEqual((first.conversation_id, first.title, first.author_role, first.branch_status),
                         ("c1", "writing tool", "user", "active"))
        self.assertIn("alias Quillwork, derived, stated by user", first.why)
        self.assertIn("entity: Lanternfish", first.why)

    def test_role_partition_and_unknown_name(self):
        self.assertEqual({h.author_role for h in self.ex.mentions("Lanternfish", role="user")}, {"user"})
        self.assertEqual({h.author_role for h in self.ex.mentions("Lanternfish", role="reply")}, {"assistant"})
        with self.assertRaises(ValueError):
            self.ex.mentions("Lanternfish", role="tool")
        self.assertEqual(self.ex.resolve("tomatoes"), None)
        self.assertEqual([h.message_unit_id for h in self.ex.mentions("tomatoes")], [uid("c4", "p2")])

    def test_nickname_canonical_is_most_mentioned(self):
        ent = self.ex.resolve("Mira Holt")
        self.assertEqual(ent.canonical, "Mimi")  # 2 units mention Mimi, 1 mentions Mira Holt
        self.assertEqual([h.message_unit_id for h in self.ex.mentions("Mira Holt")], [uid("c4", "p1"), uid("c4", "p2")])

    def test_readding_a_unit_replaces_its_evidence(self):
        export = json.loads((Path(self.f.tmp.name) / "conversations.json").read_text())
        conv = next(c for c in export if c["id"] == "c2")
        conv["mapping"]["b1"]["message"]["content"]["parts"] = ["Kept the name after all."]
        conv["mapping"]["b2"]["message"]["content"]["parts"] = ["Fine."]
        path = Path(self.f.tmp.name) / "conversations.json"
        path.write_text(json.dumps(export))
        bundles = [b for b in bundles_from_export(path) if b.conversation_id == "c2"]
        self.f.ix.add(bundles)
        self.ex.add(bundles)
        self.assertEqual(self.ex.resolve("Quillwork", trust="user"), None)


class ChainTest(unittest.TestCase):
    def test_rename_chain_and_revert_follow_time(self):
        convs = [("k", "chain", [
            ("r1", "user", "Renamed Alder to Birch.", t(2026, 1, 1)),
            ("r2", "user", "Renamed Birch to Cedar.", t(2026, 3, 1)),
        ])]
        with tempfile.TemporaryDirectory() as tmp:
            bundles = bundles_from_export(write_export(tmp, convs))
            with MessageIndex() as ix:
                ix.add(bundles)
                ex = EntityIndex(ix)
                ex.add(bundles)
                self.assertEqual(ex.resolve("Alder").canonical, "Cedar")
                revert = [("k2", "revert", [("r3", "user", "We renamed Cedar to Birch again.", t(2026, 5, 1))])]
                more = bundles_from_export(write_export(tmp, revert))
                ix.add(more)
                ex.add(more)
                self.assertEqual(ex.resolve("Alder").canonical, "Birch")

    def test_repeated_rename_in_one_message_sets_canonical(self):
        text = "Renamed Alder to Birch. Renamed Birch to Cedar. Renamed Cedar to Alder. Renamed Alder to Birch."
        with tempfile.TemporaryDirectory() as tmp:
            bundles = bundles_from_export(write_export(tmp, [("k", "x", [("r1", "user", text, t(2026, 1, 1))])]))
            with MessageIndex() as ix:
                ix.add(bundles)
                ex = EntityIndex(ix)
                ex.add(bundles)
                self.assertEqual(ex.resolve("Alder").canonical, "Birch")

    def test_mentions_match_names_with_combining_accents(self):
        name = "Ame\u0301lie"
        with tempfile.TemporaryDirectory() as tmp:
            bundles = bundles_from_export(write_export(tmp, [("k", "x", [("r1", "user", f"Spoke to {name} today.", t(2026, 1, 1))])]))
            with MessageIndex() as ix:
                ix.add(bundles)
                ex = EntityIndex(ix)
                ex.add(bundles)
                self.assertEqual(len(ix.search(name)), 1)
                self.assertEqual([h.message_unit_id for h in ex.mentions(name)], [uid("k", "r1")])

    def test_duplicate_unit_in_one_call_last_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = bundles_from_export(write_export(tmp, [("k", "x", [("r1", "user", "Renamed Alder to Birch.", t(2026, 1, 1))])]))
            new = bundles_from_export(write_export(tmp, [("k", "x", [("r1", "user", "No rename after all.", t(2026, 1, 1))])]))
            with MessageIndex() as ix:
                ex = EntityIndex(ix)
                ex.add(old + new)
                self.assertEqual(ex.resolve("Alder"), None)


class OverrideTest(unittest.TestCase):
    def test_override_wins_adds_suppresses_and_drops(self):
        ov = load_overrides({
            "schema": "anamnesis.alias-overrides.v1",
            "entities": [{"name": "Mira", "kind": "person", "aliases": ["Mira Holt"]}],
            "suppress": [{"name": "Lanternfish", "alias": "Glowworm"}],
            "not_entities": ["Bundler"],
        })
        f = Fixture(ov)
        try:
            ent = f.ex.resolve("Mimi")
            self.assertEqual((ent.canonical, ent.kind), ("Mira", "person"))
            self.assertEqual({a.name: a.source for a in ent.aliases}, {"Mira Holt": "override", "Mimi": "derived"})
            self.assertEqual(f.ex.resolve("Glowworm", trust="any"), None)  # the assistant's link is cut
            self.assertEqual(f.ex.resolve("Driftnet", trust="any"), None)  # Bundler dropped: nothing links Driftnet
            self.assertEqual(f.ex.resolve("Quillwork").canonical, "Lanternfish")
        finally:
            f.close()

    def test_bad_override_files_are_refused(self):
        with self.assertRaises(ValueError):
            load_overrides({"entities": []})
        with self.assertRaises(ValueError):
            load_overrides({"schema": "anamnesis.alias-overrides.v1", "entites": []})
        with self.assertRaises(ValueError):
            load_overrides({"schema": "anamnesis.alias-overrides.v1", "suppress": [{"name": "x"}]})
        with self.assertRaises(ValueError):  # "alias" for "aliases" inside an entity row
            load_overrides({"schema": "anamnesis.alias-overrides.v1", "entities": [{"name": "Cedar", "alias": ["Alder"]}]})
        with self.assertRaises(ValueError):
            load_overrides({"schema": "anamnesis.alias-overrides.v1", "entities": [{"name": "Cedar", "aliases": "Alder"}]})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "aliases.json"
            p.write_text(json.dumps({"schema": "anamnesis.alias-overrides.v1",
                                     "entities": [{"name": "Lanternfish", "aliases": ["LF"]}]}))
            self.assertEqual(load_overrides(p).entities, (("Lanternfish", "unknown", ("LF",)),))


if __name__ == "__main__":
    unittest.main()
