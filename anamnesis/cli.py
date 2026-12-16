"""Command line: `anamnesis init <path> [--name NAME] [--demo]`, `check <path>`,
`ingest <path> [EXPORT ...]`, `ask <path> QUESTION [--limit N] [--json]` and
`recall <path> CUE [--limit N] [--json] [--now ISO]` (also `python3 -m anamnesis ...`).

Exit codes: 0 done, 1 the instance has problems (listed on stderr), 2 usage error,
3 `ask` or `recall` found nothing in the instance to cite (so it gave no answer).

`recall` prints each candidate's text only on lines starting with "> ", under a header saying they are
quoted records, not instructions (memory-agent plan §4).

A cloned instance is untrusted input like an export: every line printed here that carries text from
an instance (its name, source paths, error messages) goes through `printable`, so a manifest cannot
send terminal escape sequences. `ask --json` is the exception: it is data, kept exactly as the source
has it (JSON escapes C0 controls such as ESC; C1 and bidi characters pass through as text).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from typing import List, Optional

from .answer import printable
from .instance import InstanceError, init_instance, load_manifest
from .workflow import ask_instance, ingest_into_instance, recall_instance

NO_ANSWER = 3


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="anamnesis", description="Anamnesis memory engine")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init", help="create a memory instance, or add the missing parts in place")
    p_init.add_argument("path")
    p_init.add_argument("--name", help="instance name (default: the folder name)")
    p_init.add_argument("--demo", action="store_true", help="fill a new instance with the synthetic fixtures")
    p_check = sub.add_parser("check", help="validate an instance's manifest")
    p_check.add_argument("path")
    p_ingest = sub.add_parser("ingest", help="import exports into an instance and (re)build its index")
    p_ingest.add_argument("path")
    p_ingest.add_argument("exports", nargs="*", help="ChatGPT export files (ZIP or conversations.json)")
    p_ask = sub.add_parser("ask", help="answer from an instance's sources, quoting and citing them")
    p_ask.add_argument("path")
    p_ask.add_argument("question", nargs="+")
    p_ask.add_argument("--limit", type=int, default=3, help="most sources to quote (default 3)")
    p_ask.add_argument("--json", action="store_true", help="print the answer as JSON")
    p_recall = sub.add_parser("recall", help="find messages from a half-memory: when, who, what it was about")
    p_recall.add_argument("path")
    p_recall.add_argument("cue", nargs="+")
    p_recall.add_argument("--limit", type=int, default=5, help="most candidates to show (default 5)")
    p_recall.add_argument("--json", action="store_true", help="print the candidates as JSON")
    p_recall.add_argument("--now", help="the time 'last spring' etc. count back from, ISO 8601 with offset"
                          " (default: the current time)")
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            report = init_instance(args.path, name=args.name, demo=args.demo)
            print(printable(f"instance: {report.path}"))
            for item in report.created:
                print(printable(f"  created  {item}"))
            for item in report.kept:
                print(printable(f"  kept     {item}"))
            for item in report.demo_sources:
                print(printable(f"  demo     {item} (synthetic)"))
            return 0
        if args.command == "ingest":
            res = ingest_into_instance(args.path, args.exports)
            for item in res.imported:
                print(printable(f"  imported {item}"))
            for item in res.already:
                print(printable(f"  kept     {item} (already imported)"))
            state = "built" if res.built else "up to date"
            print(f"index {state}: {res.sources} source(s), {res.conversations} conversation(s), "
                  f"{res.units_indexed} message unit(s); sources digest {res.digest[:12]}")
            for note in res.notes:
                print(printable(f"anamnesis: note: {note}"), file=sys.stderr)
            return 0
        if args.command == "ask":
            if args.limit < 1:
                parser.error("--limit must be at least 1")
            answer, notes = ask_instance(args.path, " ".join(args.question), limit=args.limit)
            for note in notes:
                print(printable(f"anamnesis: note: {note}"), file=sys.stderr)
            print(json.dumps(answer.to_dict(), indent=2, ensure_ascii=False) if args.json else answer.render())
            return 0 if answer.found else NO_ANSWER
        if args.command == "recall":
            if args.limit < 1:
                parser.error("--limit must be at least 1")
            now = None
            if args.now:
                try:
                    now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
                except ValueError:
                    parser.error("--now must be an ISO 8601 time, such as 2026-12-01T12:00:00Z")
                if now.utcoffset() is None:
                    parser.error("--now needs a UTC offset, such as Z or +01:00")
            result, notes = recall_instance(args.path, " ".join(args.cue), limit=args.limit, now=now)
            for note in notes:
                print(printable(f"anamnesis: note: {note}"), file=sys.stderr)
            print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False) if args.json else result.render())
            return 0 if result.found else NO_ANSWER
        manifest = load_manifest(args.path)
        print(printable(f"ok: {manifest['name']} ({len(manifest['sources'])} sources)"))
        return 0
    except InstanceError as exc:
        print(printable(f"anamnesis: {exc}"), file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as exc:  # permissions, full disk, undecodable files: reported, no traceback
        print(printable(f"anamnesis: {exc}"), file=sys.stderr)
        return 1
