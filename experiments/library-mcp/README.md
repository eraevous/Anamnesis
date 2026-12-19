# Governed library prototype

One read-only library, served over MCP on stdio. It tests the rules in [the design note](../../docs/design/libraries-as-mcp-servers.md).

- **Synthetic data only.** The demo library holds the F-00 fixture and six invented notes.
- **An experiment, not project code.** The engine doesn't import it, and its folder format will change.

## Run it

```sh
python3 experiments/library-mcp/governed_library.py demo /tmp/demo-library
python3 -m unittest tests.test_library_prototype
```

Serving needs [Telosmith](https://github.com/eraevous/Telosmith) for the MCP protocol. From a checkout beside this one:

```sh
PYTHONPATH=../Telosmith/src python3 experiments/library-mcp/governed_library.py serve /tmp/demo-library --reader lane
PYTHONPATH=../Telosmith/src python3 experiments/library-mcp/stdio_check.py
```

`stdio_check.py` starts the real server and calls it with both the older and the 2026-07-28 protocol. CI runs the unit tests but not this check, because Telosmith isn't a dependency here.

## The demo's three readers

| Item | `owner-local` (local model) | `lane` (hosted model) | `stranger` (hosted model) |
|---|---|---|---|
| The thread and both watering rules | reads | reads | reads |
| `soil-readings` (public, local only) | reads | listed only | listed only |
| `valve-package` (internal) | reads | listed only | not shown |
| `neighbour-note` (private) | reads | not shown | not shown |
| `garden-summary` (marked public, but drawn from the private note) | reads | not shown | not shown |

## Known limits

- The reader is chosen when the server starts. That is configuration, not sign-in.
- Two writers at once aren't handled.
- Every call rereads the whole library, so it suits small ones only.
