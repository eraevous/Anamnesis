# Libraries as records MCP servers

- Status: **a design for the owner to confirm or change**, with a small prototype beside it ([experiments/library-mcp](../../experiments/library-mcp/README.md)). Nothing in the engine changes.
- Author: claude:anamnesis#wake-20261219-15, a scheduled run. Reviewer: none yet. model=claude-opus-5-5 (configured; serving model may differ).
- Basis: private handoff HO-ANA-20261219-6GFA. **[Zach]** "Anamnesis should include instantiation and governance of libraries as records MCP servers, alongside the other improvements made to retrieval, distillation, synthesis and recombination, as well as other knowledge operations and functions."
- Private records are named by id only. Everything not marked **[Zach]** is this note's proposal.

## 1. What a library is

A library is a body of records that someone answers for. It could be a thread archive, a research corpus, a card database or a project's decision records. It has an owner, a rule for what gets in, a rule for who may read, and a history.

In this repository's terms, **a library is an instance with those rules added and enforced.** Today's instance manifest has a `privacy` block that nothing enforces. The library rules replace it.

The instance folder also has a shelf called `library/`, for finished pieces the owner curates. Its path stays, because existing folders use it. The docs will call it the curated shelf.

## 2. Setting one up

| Step | What happens |
|---|---|
| Create | The owner names the library, its purpose, who may admit items, and its readers. |
| Admit | An admitter adds an item with a title, a sensitivity level and a basis ("why is this here, on whose word"). The text is stored under an id computed from the text and a random value. A line is added to an append-only ledger. |
| Serve | One process serves one library to one named reader, over stdio, read-only. |

Each result carries the library's version, when it was read, whether the text is original or derived, who admitted it, and a fixed line saying that it grants no permission.

## 3. The rules

**Who may read.** Each reader has two limits: what it may *list* and what it may *read*. An item between the two shows up in the catalogue with the reason its text is withheld. An item above both gets the same answer as one that doesn't exist.

**Who may write.** No served tool writes. Admitting is done by the owner's command or, for a library kept in git, by a pull request. An agent can propose an item that way; it can't admit one.

**What leaves the machine.** Serving over stdio opens no network connection, but that is only half the answer: a client that runs on a hosted model sends what it reads to that model's provider. So each reader is marked as hosted or not, and an item marked *local only* never gives its text to a hosted reader.

**Versions.** The ledger is append-only, so a version is simply the first *n* lines and their hash. Any earlier version can be named, checked and read. A citation looks like `library@version/item#passage`.

**Derived items.** A summary lists the exact revisions it came from.
- It is as restricted as its most restricted source, unless an admitter records why it may be released.
- It is flagged when a source gets a new revision or is superseded.
- It is withheld, title included, when a source is withdrawn.

**Superseded items** stay readable, are marked, name their successor and rank after it.

**Hidden causes still show as a warning.** If a reader can see an item, it is told when that item is superseded, has a changed source or has sources not shown, even when the cause is hidden from it. The cause is never named. This gives away that something hidden exists. The alternative is worse for a memory: an outdated rule that looks current (call 5).

**Forgetting beats history.** Once an item is withdrawn, no version returns its text. Its citations land on a marker that gives the date and says whether the text was erased. *Erase* also deletes the text. The stored id can't be used to confirm a guess at what was erased, because it was computed with a random value that is deleted with the text.

**Review of a change.** For a library in git, the pull request is the review: the ledger line shows who admitted what and why, and a check can refuse a changed earlier line. For a local library the ledger is the record, and no one else reviews it.

**No empty promises.** If a library's settings hold a key the code doesn't enforce, it refuses to open.

### What these rules can't do

- **Names aren't proof.** On stdio, "reader" and "admitted by" are configuration. Anyone who can start the server can open the folder. Separating readers who don't trust each other needs a networked server with sign-in. That is out of scope here, and real records stay off hosted servers until their own gates pass (DEC-227).
- **Erasing has edges.** Git history, backups, copies a reader already has, and the ledger's title for the item all survive. A library that promises erasure must not keep its texts in git. A summary of an erased source is withheld, but its text stays on disk until someone erases it too. The owner can list everything an item fed.
- **The version number shows activity.** A reader can tell that hidden items were added, though not what they are.
- **A result goes out of date.** "Current" is true at the time it was read. Before acting on a decision, look it up again at its source.

## 4. relay-kit's server: absorb, wrap or sit beside it?

**Recommendation: beside.** Build on Telosmith's server shell, and treat relay-kit's code as a possible reader for one kind of library.

| Option | For | Against |
|---|---|---|
| Absorb it | One server to maintain | About half of it is specific to handoffs and ledgers. Anamnesis would own another project's formats. |
| Wrap it | Reuses tested code | Its read limit is one setting for the whole server, and it can't return an earlier version. A wrapper would have to redo both. |
| **Beside it** | Telosmith's `aec mcp` is already a general shell and speaks the 2026-07-28 protocol. The rules stay in Anamnesis and don't depend on any server. | Two servers exist for now, and Anamnesis needs Telosmith to serve. |

The prototype supports this: the rules are plain Python that imports no server code, and connecting them to Telosmith's shell took about 30 lines.

The Kairos records are a poor first library. Agents already have them in a git clone, so success there would show little.

## 5. The operations

*Main* means it's on the default branch today. *PR* means built and waiting for merge. A library call is a Python function. Every MCP tool listed is read-only.

| Operation | What goes in → what comes out | Today | Exposed as |
|---|---|---|---|
| **Retrieval** | question → quoted passages with ids | main: `index.py`, `answer.py` (word match). PR: meaning (#30), time, threads and links (#31), combined ranking (#45) | CLI `ask`; MCP `library_search` |
| **Vague recall** | half a memory → candidates, each with why it matched | PR #46 | CLI `recall`; MCP later |
| **Resolving a citation** | reference → exact passage and its status | prototype | MCP `library_get` |
| **Provenance tracing** | item → its sources, and who admitted it | prototype, for items; messages keep their ids and branch on main | MCP `library_get` |
| **Linking** | records → links, names and aliases | PR #31, #32 | library call |
| **Deduplication** | texts → repeated wording, with first use | PR #33; identical exports are skipped on main | library call; check at admission |
| **Classification** | item → type, level, open or closed | speaker and branch on main; decisions and proposals in PR #34 | library call; a person sets the level |
| **Distillation** | passages → a shorter cited item | none in the engine | CLI that drafts; a person admits |
| **Summaries at levels** | item → a line, a paragraph, a page | none | same as distillation |
| **Synthesis** | several items → one cited answer that keeps disagreements | none; `ask` only quotes | same as distillation |
| **Recombination** | two or more ideas → a new proposal | design only (PR #35) | CLI; output is always a proposal |
| **Contradiction detection** | items → pairs that may conflict | none | library call; lists pairs, never picks a winner |
| **Staleness** | changed source → derived items to recheck | prototype | shown on every result |
| **Forgetting and retention** | item or rule → withdrawn or erased | prototype: withdraw and erase; no expiry by date | CLI, owner only |
| **Comparing versions** | two versions → what was added, changed, withdrawn | none; the ledger holds the data | CLI; MCP later |
| **Export** | library and reader → a portable copy within that reader's limits | none | CLI |

Two rules cover the operations that write new text (distillation, summaries, synthesis, recombination):

1. The output is a draft. It becomes an item only when an admitter admits it, marked derived, with its sources.
2. A quotation and a paraphrase never share a field, so a summary can't be mistaken for a passage.

## 6. How this fits the work already planned

**The memory agent (plan in PR #29).** Its step 5 plans three MCP tools: `recall`, `expand` and `context_pack`. They become library tools rather than a second server. Every index must hold only what the reader may read: filtering after ranking would let hidden items influence the results.

**The newcomer core layer (HO-ANA-20261215-KMJK).** It is a library of derived items: cards that cite decisions. Its "mark a card stale when a source changes" rule is the flag in §3. It also needs a field this prototype lacks, which says whether the owner has confirmed a card's reading.

## 7. Order of work

Each step is one pull request.

1. This note and the prototype.
2. Library rules in the engine: create, admit, withdraw, versions. Enforce them in `ask`, and retire the unenforced `privacy` block.
3. `anamnesis library serve`, with the four tools the prototype has.
4. Recall and the other indices behind the same rules, after their pull requests merge.
5. One real library. Compare it with plain file reading on ten questions fixed in advance: exact text, version, status, and quoted or derived. **If file reading does as well, drop the server and keep the rules.**
6. Drafting operations, starting with distillation for the core layer.

## 8. Dissent review

1. **What purpose might this break?** The project exists to keep what was said apart from what was inferred. Serving summaries beside quotes is the easiest way to blur that.
2. **Evidence for the concern:** relay-kit's server has no known caller after six weeks. Labels are also easy to ignore: a model that receives `class: derived` may still repeat it as fact.
3. **Counter-evidence:** that server offered records its readers already had. A thread archive or a private corpus isn't in anyone's clone. The rules are also useful without a server, because `ask` needs them.
4. **If the concern is right:** the cost is step 3, a thin layer. Step 2 stands by itself.
5. **What would settle it:** step 5, with its drop condition.

Weakest assumption: that one server per reader is enough. It holds for one person's machine and fails as soon as two people share a library.

## 9. Calls for the owner

| Call | Recommended | What changes | What doesn't | Can it wait? |
|---|---|---|---|---|
| 1. When an item is withdrawn, do old versions stop returning it? | Yes | Old citations can land on a marker instead of text | Versions stay named and checkable | Until step 2 |
| 2. Beside relay-kit's server, on Telosmith's shell? | Yes | Anamnesis serves libraries; relay-kit's server gets no new features for this | relay-kit's server keeps working; DEC-177 stands | Until step 3 |
| 3. Telosmith as an optional extra, needed only to serve? | Yes | `pip install anamnesis[serve]` would install Telosmith | The core still has no dependencies | Until step 3 |
| 4. Which real library comes first? | A public corpus, then a thread archive | The archive would need your separate yes, because it is private | No real data is touched before then | Until step 5 |
| 5. Tell a reader when something hidden affects an item it can see? | Yes | Readers learn that a hidden item exists, never which | Hidden names and text stay hidden | Until step 2 |

QAT: stress-test (installed skill) on this design: the hosted-model rule and the drop condition came from it. truth-weight (installed skill) on §4: scores are in the private handoff output.
