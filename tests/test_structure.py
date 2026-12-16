"""Structural indices (memory-agent plan step 3a, part 1): time, thread structure, links. Synthetic data only."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from anamnesis import MessageIndex
from anamnesis.structure import DAY, StructureIndex, extract_links, parse_period
from anamnesis.units import bundles_from_export

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def t(y, m, d):
    return datetime(y, m, d, 12, tzinfo=timezone.utc).timestamp()


def write_tree(tmp: str, conversations) -> Path:
    """conversations: [(conv_id, title, current_node, [(node, parent, role, text, time)])]. A node with
    role None carries no message, so it becomes no unit (the walk must pass through it)."""
    out = []
    for cid, title, current, nodes in conversations:
        mapping = {"root": {"id": "root", "message": None, "parent": None, "children": []}}
        for node, parent, role, text, when in nodes:
            msg = None if role is None else {"id": node, "author": {"role": role}, "create_time": when,
                                             "content": {"content_type": "text", "parts": [text]}}
            mapping[node] = {"id": node, "parent": parent, "children": [], "message": msg}
            mapping[parent]["children"].append(node)
        out.append({"id": cid, "title": title, "mapping": mapping, "current_node": current})
    path = Path(tmp) / "conversations.json"
    path.write_text(json.dumps(out), encoding="utf-8")
    return path


CONVS = [
    ("c_spring", "garden plan", "s3", [
        ("s1", "root", "user", "Plan the beds; notes in garden/plan.md please.", t(2026, 4, 10)),
        ("s2", "s1", "assistant", "Drafted; see https://github.com/Example-Org/Garden/pull/7.", t(2026, 4, 10)),
        ("s2b", "s1", "assistant", "Alternate draft, tracked in example-org/garden#9.", t(2026, 4, 10)),
        ("gap", "s2", None, "", None),
        ("s3", "gap", "user", "Merged. Thanks.", t(2026, 4, 11)),
    ]),
    ("c_june", "trip", "j2", [
        ("j1", "root", "user", "Around early June we fly; itinerary at https://example.com/trip?x=1.", t(2026, 6, 2)),
        ("j2", "j1", "assistant", "Booked.", t(2026, 6, 2)),
    ]),
    ("c_nov", "lanes", "n1", [
        ("n1", "root", "user", "Lanes read kairos/wake/lane-rules.md first.", t(2026, 11, 20)),
    ]),
]


def uid(conv, node):
    return f"chatgpt-message:{conv}:{node}"


class Fixture:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bundles = bundles_from_export(write_tree(self.tmp.name, CONVS))
        self.ix = MessageIndex()
        self.ix.add(self.bundles)
        self.sx = StructureIndex(self.ix)
        self.sx.add(self.bundles)

    def close(self):
        self.ix.close()
        self.tmp.cleanup()


class PeriodTests(unittest.TestCase):
    def span(self, phrase):
        p = parse_period(phrase, now=NOW)
        return (datetime.fromtimestamp(p.start, timezone.utc).date().isoformat(),
                datetime.fromtimestamp(p.end, timezone.utc).date().isoformat(), p.fuzzy)

    def test_plain_phrases_are_filters(self):
        self.assertEqual(self.span("in March 2026"), ("2026-03-01", "2026-04-01", False))
        self.assertEqual(self.span("2026-11-05"), ("2026-11-05", "2026-11-06", False))
        self.assertEqual(self.span("during 2026-02"), ("2026-02-01", "2026-03-01", False))
        self.assertEqual(self.span("last month"), ("2026-11-01", "2026-12-01", False))
        self.assertEqual(self.span("last year"), ("2025-01-01", "2026-01-01", False))

    def test_month_without_year_is_the_latest_one(self):
        self.assertEqual(self.span("in november"), ("2026-11-01", "2026-12-01", False))
        self.assertEqual(self.span("in december"), ("2026-12-01", "2027-01-01", False))
        self.assertEqual(self.span("that thing in may"), ("2026-05-01", "2026-06-01", False))
        self.assertEqual(self.span("last december"), ("2025-12-01", "2026-01-01", False))  # we're in this one
        self.assertEqual(self.span("last november"), ("2026-11-01", "2026-12-01", False))

    def test_seasons(self):
        self.assertEqual(self.span("last spring"), ("2026-03-01", "2026-06-01", False))
        self.assertEqual(self.span("winter 2025"), ("2025-12-01", "2026-03-01", False))
        self.assertEqual(self.span("this winter"), ("2026-12-01", "2027-03-01", False))
        self.assertEqual(self.span("last winter"), ("2025-12-01", "2026-03-01", False))  # we're in this one

    def test_hedges_make_it_fuzzy(self):
        self.assertTrue(parse_period("around last spring", now=NOW).fuzzy)
        self.assertTrue(parse_period("I think in June", now=NOW).fuzzy)
        self.assertTrue(parse_period("three weeks ago".replace("three", "3"), now=NOW).fuzzy)  # "ago" always is

    def test_no_time_and_ordinary_words(self):
        self.assertIsNone(parse_period("the sourdough starter", now=NOW))
        self.assertIsNone(parse_period("you may march on", now=NOW))
        self.assertEqual(self.span("I may have mentioned it in June"), ("2026-06-01", "2026-07-01", False))
        self.assertEqual(self.span("may I see the notes from last November"), ("2026-11-01", "2026-12-01", False))
        self.assertIsNone(parse_period("DEC-20261201-V9Y8 was accepted", now=NOW))  # an id, not December


class LinkTests(unittest.TestCase):
    def test_kinds(self):
        got = extract_links("See https://github.com/Example-Org/Garden/pull/7. Also example-org/garden#9, "
                            "notes in garden/plan.md, and (https://example.com/a?b=1).")
        self.assertEqual(got, [
            ("url", "https://github.com/Example-Org/Garden/pull/7"), ("repo", "example-org/garden"),
            ("pr", "example-org/garden#7"), ("url", "https://example.com/a?b=1"),
            ("ref", "example-org/garden#9"), ("file", "garden/plan.md")])

    def test_absolute_and_home_paths(self):
        self.assertEqual([v for k, v in extract_links("ran /tmp/result.json and ~/notes/a.md, then x/y.py")
                          if k == "file"], ["/tmp/result.json", "~/notes/a.md", "x/y.py"])

    def test_no_file_from_inside_a_url_or_an_email(self):
        self.assertEqual([k for k, _ in extract_links("https://example.com/x/readme.md and me@site.md")], ["url"])


class StructureIndexTests(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()
        self.sx = self.f.sx

    def tearDown(self):
        self.f.close()

    def test_every_unit_has_a_row_and_hits_keep_provenance(self):
        rows = self.f.ix.con.execute("SELECT count(*) FROM struct_units").fetchone()[0]
        self.assertEqual(rows, 7)  # the message-less node is not a unit
        hit = self.sx.links(kind="pr")[0][0]
        self.assertEqual((hit.message_unit_id, hit.conversation_id, hit.title, hit.author_role, hit.branch_status),
                         (uid("c_spring", "s2"), "c_spring", "garden plan", "assistant", "active"))

    def test_plain_period_filters_and_role_partition(self):
        spring = parse_period("last spring", now=NOW)
        self.assertEqual({h.conversation_id for h in self.sx.in_period(spring)}, {"c_spring"})
        self.assertEqual({h.author_role for h in self.sx.in_period(spring, role="user")}, {"user"})
        self.assertEqual({h.message_unit_id for h in self.sx.in_period(spring, role="reply", active_only=True)},
                         {uid("c_spring", "s2")})

    def test_fuzzy_period_ranks_the_margin_after_the_window(self):
        hits = self.sx.in_period(parse_period("around last spring", now=NOW))
        self.assertEqual({h.conversation_id for h in hits}, {"c_spring", "c_june"})  # noon on June 2 is 1.5 days out
        self.assertEqual(hits[-1].conversation_id, "c_june")
        self.assertEqual(hits[-1].why, "time: 2 days outside window")
        self.assertTrue(all(h.why == "time: in window" for h in hits if h.conversation_id == "c_spring"))

    def test_thread_walks_through_a_message_less_node(self):
        s3 = uid("c_spring", "s3")
        self.assertEqual([h.message_unit_id for h in self.sx.path(s3)],
                         [uid("c_spring", n) for n in ("s1", "s2", "s3")])
        self.assertEqual([h.message_unit_id for h in self.sx.children(uid("c_spring", "s2"))], [s3])
        sib = self.sx.siblings(uid("c_spring", "s2"))
        self.assertEqual([(h.message_unit_id, h.branch_status) for h in sib], [(uid("c_spring", "s2b"), "alternate")])
        self.assertEqual(self.sx.siblings(uid("c_spring", "s1")), [])
        with self.assertRaises(KeyError):
            self.sx.path("chatgpt-message:none:x")

    def test_links_by_value_and_role(self):
        self.assertEqual([h.message_unit_id for h, _, _ in self.sx.links(kind="repo", value="Example-Org/Garden")],
                         [uid("c_spring", "s2"), uid("c_spring", "s2b")])
        self.assertEqual([v for _, k, v in self.sx.links(kind="file", role="user")],
                         ["garden/plan.md", "kairos/wake/lane-rules.md"])
        self.assertEqual(self.sx.links(kind="pr", role="user"), [])

    def test_rebuild_replaces_rows_and_last_occurrence_wins(self):
        before = self.f.ix.con.execute("SELECT count(*) FROM struct_links").fetchone()[0]
        self.sx.add(self.f.bundles + self.f.bundles)
        self.assertEqual(self.f.ix.con.execute("SELECT count(*) FROM struct_links").fetchone()[0], before)
        self.assertEqual(self.f.ix.con.execute("SELECT count(*) FROM struct_units").fetchone()[0], 7)

    def test_per_unit_link_delete_uses_an_index(self):
        plan = " ".join(r[-1] for r in self.f.ix.con.execute(
            "EXPLAIN QUERY PLAN DELETE FROM struct_links WHERE message_unit_id = ?", ("x",)))
        self.assertIn("struct_links_unit", plan)

    def test_schema_version_is_checked(self):
        self.f.ix.con.execute("UPDATE meta SET value='old' WHERE key='structure_schema_version'")
        with self.assertRaises(ValueError):
            StructureIndex(self.f.ix)


if __name__ == "__main__":
    unittest.main()


class ReviewFindingTests(unittest.TestCase):
    """Codex findings on #45 (2026-12-15), in this module's code."""

    def test_non_utc_now_uses_the_utc_instant(self):
        from datetime import timedelta
        local = datetime(2026, 12, 1, 0, 30, tzinfo=timezone(timedelta(hours=14)))
        self.assertEqual(parse_period("yesterday", now=local), parse_period("yesterday", now=local.astimezone(timezone.utc)))
        self.assertEqual(datetime.fromtimestamp(parse_period("yesterday", now=local).start, timezone.utc).date().isoformat(),
                         "2026-11-29")

    def test_naive_now_is_refused(self):
        with self.assertRaises(ValueError):
            parse_period("yesterday", now=datetime(2026, 12, 1))

    def test_long_linear_thread_depths_are_linear_time(self):
        import time
        nodes, parent = [], "root"
        for i in range(12000):
            nodes.append((f"m{i}", parent, "user" if i % 2 == 0 else "assistant", "", t(2026, 1, 1) + i))
            parent = f"m{i}"
        with tempfile.TemporaryDirectory() as tmp:
            bundles = bundles_from_export(write_tree(tmp, [("c_long", "long", parent, nodes)]))
            ix = MessageIndex()
            try:
                sx = StructureIndex(ix)
                started = time.perf_counter()
                sx.add(bundles)
                elapsed = time.perf_counter() - started
                depths = dict(ix.con.execute("SELECT message_unit_id, depth FROM struct_units").fetchall())
            finally:
                ix.close()
        self.assertEqual(depths[uid("c_long", "m0")], 0)
        self.assertEqual(depths[uid("c_long", "m11999")], 11999)
        self.assertLess(elapsed, 3.0)  # the quadratic walk took over 3 s here at 12000 units; the linear one well under 1 s


class CopilotFindingTests(unittest.TestCase):
    """Copilot findings on #31 (2026-12-16 15:34Z)."""

    def test_naive_iso_timestamp_is_utc_whatever_the_host_zone(self):
        import os
        import time
        from anamnesis.structure import _ts
        old = os.environ.get("TZ")
        try:
            got = []
            for zone in ("UTC", "America/New_York", "Pacific/Kiritimati"):
                os.environ["TZ"] = zone
                time.tzset()
                got.append(_ts("2026-12-01T00:00:00"))
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()
        self.assertEqual(set(got), {datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()})

    def test_balanced_url_brackets_are_kept(self):
        wiki = "https://en.wikipedia.org/wiki/Python_(programming_language)"
        self.assertIn(("url", wiki), extract_links(f"see {wiki}."))
        self.assertIn(("url", "http://[::1]"), extract_links("try http://[::1] now"))
        self.assertIn(("url", "https://example.com/a"), extract_links("(see https://example.com/a)"))
        self.assertIn(("url", wiki), extract_links(f"(see {wiki})"))

    def test_fall_as_a_verb_is_not_autumn(self):
        june = parse_period("we made it fall back to lexical search in June", now=NOW)
        self.assertEqual(june.label, "june")
        self.assertIsNone(parse_period("fall back to lexical search", now=NOW))
        self.assertEqual(parse_period("in the fall", now=NOW).label, "fall")
        self.assertEqual(parse_period("last fall", now=NOW).label, "last fall")
        self.assertEqual(parse_period("fall 2025", now=NOW).label, "fall 2025")

    def test_thread_queries_take_the_speaker_partition(self):
        f = Fixture()
        try:
            sx, s3 = f.sx, uid("c_spring", "s3")
            self.assertEqual([h.message_unit_id for h in sx.path(s3, role="user")],
                             [uid("c_spring", "s1"), s3])  # walks through the assistant's s2
            self.assertEqual([h.message_unit_id for h in sx.path(s3, role="reply")], [uid("c_spring", "s2")])
            self.assertEqual(sx.children(uid("c_spring", "s2"), role="reply"), [])
            self.assertEqual([h.message_unit_id for h in sx.children(uid("c_spring", "s2"), role="user")], [s3])
            self.assertEqual([h.message_unit_id for h in sx.siblings(uid("c_spring", "s2"), role="reply")],
                             [uid("c_spring", "s2b")])
            self.assertEqual(sx.siblings(uid("c_spring", "s2"), role="user"), [])
            with self.assertRaises(ValueError):
                sx.children(s3, role="system")
        finally:
            f.close()


class CodexInvalidDateTests(unittest.TestCase):
    """Codex re-review of #31 at 21496c4: an invalid date-shaped match raised instead of being skipped."""

    def test_invalid_dates_are_skipped_and_the_scan_goes_on(self):
        self.assertIsNone(parse_period("ticket 2026-13", now=NOW))
        self.assertIsNone(parse_period("notes on 2026-02-30", now=NOW))
        self.assertEqual(parse_period("ticket 2026-13, written in June", now=NOW).label, "june")
        self.assertEqual(parse_period("2026-02-30 or 2026-03-01", now=NOW).label, "2026-03-01")
        self.assertEqual(parse_period("ticket 2026-13 from 2026-04", now=NOW).label, "2026-04")
