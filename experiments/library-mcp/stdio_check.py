"""Drive the real server over stdio with both protocol eras. Needs Telosmith:

    PYTHONPATH=<Telosmith>/src python3 experiments/library-mcp/stdio_check.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent / "governed_library.py"
NEW = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}


def call(n, name, args, extra=None):
    return {"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": name, "arguments": args, **(extra or {})}}


with tempfile.TemporaryDirectory() as tmp:
    demo = str(Path(tmp) / "demo")
    subprocess.run([sys.executable, str(HERE), "demo", demo], check=True, stdout=subprocess.DEVNULL)
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        call(3, "library_search", {"query": "emergent routing", "limit": 1}),
        call(4, "library_get", {"ref": "neighbour-note"}),
        call(5, "library_get", {"ref": "valve-package"}, NEW),
        call(6, "library_search", {"query": "water", "nope": 1}, NEW),
    ]
    run = subprocess.run([sys.executable, str(HERE), "serve", demo, "--reader", "lane"], text=True, encoding="utf-8",
                         input="".join(json.dumps(m) + "\n" for m in messages), capture_output=True, timeout=60)
    if run.returncode:
        sys.exit(run.stderr.strip() or f"server exited {run.returncode}")
    r = {m["id"]: m["result"] for m in map(json.loads, run.stdout.splitlines())}
assert [t["name"] for t in r[2]["tools"]] == ["library_describe", "library_list", "library_search", "library_get"]
assert r[3]["structuredContent"]["hits"][0]["ref"].startswith("demo@")
assert r[4]["isError"] and "no such item" in r[4]["content"][0]["text"]
assert r[5]["structuredContent"]["passages"] == [] and r[5]["resultType"] == "complete"
assert r[6]["isError"]
print("ok: 4 tools, 6 exchanges, both protocol eras")
print(json.dumps(r[3]["structuredContent"], indent=1))
