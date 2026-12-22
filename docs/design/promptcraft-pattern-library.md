# PromptCraft pattern library: design note

- Status: **a design for the owner to confirm or change.** Nothing in the engine changes. The first pattern set is beside it: [docs/promptcraft/patterns-first-pass.md](../promptcraft/patterns-first-pass.md).
- Author: claude:anamnesis#wake-20261222-13, a scheduled run. Reviewer: none yet. model=claude-opus-5-5 (configured; serving model may differ).
- Basis: private handoff HO-ANA-20261222-7GNS, decision DEC-20261222-AZ28. **[Zach]** "I'd like to build a PromptCraft resource, whether on WarpDrive, docs, repo, or otherwise. To begin, simply collect patterns as they have appeared in my use when pertinent and effective. That makes it a very sophisticated Anamnesis use case, with attendant new capabilities and tools as needed."
- Builds on the library design in PR #47 (`docs/design/libraries-as-mcp-servers.md`, open, not merged). This note uses its terms but nothing here depends on its code. Based on `main`, not stacked.
- Private records are named by id only, as in #47. Everything not marked **[Zach]** is this note's proposal.

## 1. What PromptCraft is, for this note

From the handoff's summary of what Zach has said about it (Oct to Nov 2026; the summary is the coordinator's, not his words):

- PromptCraft treats human-AI prompting as a **craft**, not engineering.
- Its unit is the **continuation**, not the prompt: a turn, from Zach, a model or another model, that moves something forward.
- It wants a **prescriptive layer**: techniques, dos and don'ts.
- It wants the AI to **infer what "effective" meant** for a past continuation from what it knows about him, instead of Zach defining it each time. This is a design requirement (§4.3).

So a pattern is a **recurring move in a continuation that moved the work in the direction its author wanted**, written so someone can use it again.

## 2. The tests, written before collecting

The handoff asks that the seed pattern ("separate success tests") be used on the collection itself. These tests were written after reading the source list and before scoring any pattern against them. "Pertinent" and "effective" are kept apart: a move that appears often has not thereby been shown to work.

### 2.1 Pertinent: does this belong in PromptCraft at all?

All three must hold.

| Test | Passes when | Fails when |
|---|---|---|
| **P1. It is a move, not a ruling.** | The pattern is about *how* a turn steers work: what it asks for, how it frames, bounds, splits or checks | It is only the content of a decision (which repo, which name, which tool) |
| **P2. It is traceable to a turn.** | At least one first-hand turn shows it, with a locator. Relayed words count only as relayed | The only evidence is a summary or an agent's restatement |
| **P3. It travels.** | It could be used on a different project without rewording its core | It only makes sense inside Kairos's plumbing |

### 2.2 Effective: did it work, the times it was used?

Graded, not passed or failed. Frequency is never evidence here.

| Grade | Meaning |
|---|---|
| **E3 strong** | A later record shows the move produced the outcome it aimed at, **and** someone other than its originator reused it without being told to, or a measured result followed |
| **E2 moderate** | The aimed-at outcome is visible in a later record at least once (a format adopted and used, an error caught, a decision made faster) |
| **E1 weak** | Adopted or endorsed only. Nothing after it shows the effect yet |
| **E0 none** | No later record bears on it, or later records show it failed |

Three rules go with the grades:

- **The aim is written separately from the outcome.** Each pattern says what the move was trying to do (*aim*) and, apart from that, what happened (*outcome*). If the aim is inferred rather than said, it is marked `inferred`.
- **Zach's approval is not effectiveness.** That he liked a move makes it pertinent. It does not show that it worked.
- **Counter-evidence is listed** when a record shows the move failing or being bypassed.

### 2.3 Credit

Credit goes to whoever had the idea first, not who typed the words. Each pattern records `origin` (first appearance), `named_by` (who gave it its name) and `shaped_by` (who turned it into a rule), as separate fields. "The assistant" is never credited for restating Zach's idea; an agent is credited where a record shows it proposed the move first.

## 3. One pattern record

A pattern is a **derived item** in #47's sense: it cites its sources and is admitted by a person.

```yaml
id: pc-separate-success-tests        # stable slug
version: 1
name: Separate success tests
also_called: ["Premises, pressures, precision"]
statement: >                          # one line, prescriptive
  Name each success test separately, write them down before the work runs,
  and don't let one stand in for another.
move: frame | bound | split | check | delegate | analogise | ...   # what kind of move
aim: {text: "...", basis: said | inferred}
appearances:                          # pinned locators, quote and paraphrase never share a field
  - locator: "records@<commit>:<path>#<anchor>"
    actor: zach | chatgpt:kate | claude:<lane>
    first_hand: true
    quote: "..."                      # exact words, or empty
    note: "..."                       # our paraphrase, never in `quote`
effect:
  grade: E1 | E2 | E3 | E0
  outcomes: [{locator: ..., what: ...}]
  counter: [{locator: ..., what: ...}]
credit: {origin: ..., named_by: ..., shaped_by: ...}
tests: {P1: pass, P2: pass, P3: pass}
related: [pc-...]
status: draft | admitted | superseded | withdrawn
admitted_by: zach                     # only a person admits
```

What each part is for:

- **`appearances` are pinned.** A locator names a commit, so the cited text can be read again exactly as it was. An unpinned link ("the coordinator chat") is allowed but marked unpinned, and counts only toward P2 if it is first-hand.
- **`aim` and `effect` are apart**, for §2.2. A reader can disagree with the grade without having to re-read every source.
- **`status`** follows #47: a superseded pattern stays readable and names its successor; a withdrawn one leaves a marker.

## 4. What Anamnesis needs that it doesn't have

| Need | Today | Gap | Size |
|---|---|---|---|
| **4.1 Find candidate moves in a thread** | `ask` finds passages by words; PR #45 ranks; PR #46 recalls from half a memory | Nothing finds *moves*: a turn that splits, bounds or reframes. A first cut can be a tagger that drafts candidates from turns by the owner, for a person to accept | New library call; drafts only |
| **4.2 Follow a move to its outcome** | Messages keep ids and branches; PR #31 links threads | Nothing connects a turn to the later record that shows its effect (a decision line, a changed rule, a reused format). This is the core of "effective" | New link kind, `effect_of`, drafted and confirmed |
| **4.3 Infer what "effective" meant** | None | The design requirement: draft the *aim* of a past continuation from context about the person (their stated preferences, later reactions), marked `inferred` and shown beside the evidence. Never filled in silently | Drafting operation (#47 §5 rule 1: output is a draft) |
| **4.4 Credit by first appearance** | Speaker is kept per message (main) | Nothing compares wording across threads to find who said an idea first. PR #33's repeated-wording detection is the nearest piece | Extend #33's first-use output to cross-thread |
| **4.5 A readable view** | `library/` shelf, no renderer | Patterns need a page a person reads, with the evidence one click away | A render command, or the home's own view (§5) |
| **4.6 Cross-repo sources** | Instances read one export set | The first-pass evidence sits in a private records repo. A library needs to cite it without copying it | Locators to an external git repo at a commit; text fetched on read, within the reader's limits (#47 §3) |

What doesn't need building: storage, versions, withdrawal and reader limits are #47's library rules. A pattern library is one library under them.

## 5. Where it could live

Zach chooses. This note doesn't create anything.

| Home | Gives | Costs |
|---|---|---|
| **Anamnesis library with a readable view** | Provenance, versions and withdrawal from #47; agents can query it over MCP; patterns sit next to the threads they cite | Waits on #47 steps 2-3 for the rules and the server; needs §4.5's view; the readable page is ours to build |
| **A repo (or a folder in one)** | Reviewable by PR, diffable, cheapest to start; this PR is already that, for a first pass | No queries beyond text search; locators into private records can't be followed by public readers; a public repo can't hold the private evidence (§6) |
| **A Claude doc** | Easiest for Zach to read, comment on and edit; exports to other formats | No versions agents can cite exactly; agents read it but can't reliably check a locator against it; edits bypass the credit and evidence fields |
| **Warp Drive** | Where Claude-Kate talk already happens; Kate can add patterns from her side | A relay document, not a store: no schema, no versions. Good for *proposing* patterns, poor for *keeping* them |

A combination that suits the order of work: **draft in a repo now** (this PR), **admit into an Anamnesis library once #47 lands**, and **render a readable page** (a doc or the library's view) from it. Warp Drive could be the intake for Kate's proposals.

## 6. Privacy and sources

- This repository is public. The pattern file names private records by id and pins them by commit; it quotes Zach only where the words are about how work is done, never personal or employer material.
- The fuller evidence (longer quotes, conversation passages) goes in the private handoff output, not here.
- **Chat exports were not read.** The handoff lists "the ChatGPT exports your importer already reads" as a source, but this lane's standing rule is synthetic fixtures only, never Zach's own exports or corpora. The rule was kept; whether to open that source is a question for Zach (handoff output, `## For Zach`). Most of PromptCraft's evidence is likely there, so the first pass is narrow by construction.

## 7. Order of work

1. This note and the first pattern pass, as files. (This PR.)
2. Zach picks a home and says whether chat exports are in scope.
3. A Kate pass on the pattern set, cross-family: does each grade hold, and is the credit right.
4. Once #47 step 2 lands: admit the set as a library, with §3 as its item schema.
5. §4.1 and §4.2 as drafting tools, tried against the hand-made first pass as ground truth: do they find the same moves and the same outcomes?
6. §4.3, the inferred aim, last, because it is the easiest to get confidently wrong.

## 8. Dissent review

1. **What might this break?** The project keeps what was said apart from what was inferred. A pattern is an inference *about* turns, and "effective" is a judgement. A library of them could be read as Zach's own doctrine.
2. **Evidence for the concern:** every pattern here was picked and graded by one same-family agent in one run. The records it reads were mostly written by agents summarising Zach, so P2 relies on quotes those agents chose.
3. **Counter-evidence:** each pattern keeps quote and paraphrase apart, marks aims as said or inferred, grades effect separately and lists counter-evidence. Nothing is admitted without Zach.
4. **If the concern is right:** the patterns become a style guide nobody checks. The cost is low while they are drafts in a PR.
5. **What would settle it:** step 3's Kate pass, and step 5: if a tool reading the same records can't find the same moves, the hand-made set is taste, not evidence.

Weakest assumption: that the Kairos records are a fair sample of Zach's prompting. They over-represent decisions and governance, because those are what get recorded.

## 9. Calls for the owner

| Call | Recommended | What changes | What doesn't | Can it wait? |
|---|---|---|---|---|
| 1. Home | Repo now, Anamnesis library after #47, readable page rendered from it | Where patterns are kept and who can query them | The pattern format (§3) | Yes; the files here work as a start |
| 2. May the lane read your chat exports for this? | Your call; this run didn't | The evidence base grows from records to your actual turns | Synthetic-only for tests and fixtures | Yes, but the second pass depends on it |
| 3. Do the pertinent and effective tests (§2) match what you mean? | Adopt, or adjust | What qualifies and how it's graded | The patterns already listed, which would be regraded | Yes |
| 4. Should Kate propose patterns too, through Warp Drive? | Yes, as proposals | Cross-family intake | Only you admit | Yes |

QAT: none used in this run. The dissent review above is same-family (one Claude run); a cross-family pass is step 3.
