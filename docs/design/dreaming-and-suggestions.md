# Design note: dreaming, the living profile, the saga layer and proactive suggestions

- Status: **design only, nothing built.** Step 6 of the memory-agent plan ([memory-agent-plan.md](memory-agent-plan.md), PR #29). Building dreaming or proactive suggestions is outside the authorization this note was written under; it needs a separate go from Zach.
- Author: claude:anamnesis#wake-20261202-13, a scheduled run; revised by #wake-20261202-15 after API Kate's first review. Reviewer: API Kate (one round on a four-guard summary, three blocking findings, answered in §3.2a, §3.4, §3.5, §4.1a; second round pending); Codex on the PR. model=claude-opus-5-5 (configured; serving model may differ).
- Basis: private handoff HO-ANA-20261201-SAFB, decision DEC-20261201-V9Y8 (named by id only). **[Zach]** "Look also at Dreaming 3 and what OpenAI is doing with automatic suggestions. I want more than a query service, eventually."
- Builds on, and does not replace: [living memory and the memory network](living-memory-and-memory-network.md) (claims ledger, shelves, Frames, the propose-only network, D1–D5), [the saga](saga.md), [D4: automatic revisions](../research/d4-automatic-revisions.md).
- **Synthetic examples only.** No export or personal record was read for this note.

## How claims are labelled

| label | meaning |
|---|---|
| **[Zach]** | Zach's words, quoted |
| **[source]** | read from the vendor's own page on 2026-12-02 by this run (links in Sources) |
| **[reported]** | from press or commentary; not checked against a primary source |
| **[existing]** | already in this repo's design notes or code |
| **[proposed]** | this note's design; provisional |

## 1. What the three systems do

### OpenAI Dreaming (V3) [source: OpenAI, 4 June 2026]

- A background process that "automatically curate[s] memories in the background by referencing chat history", including context the user never asked it to remember.
- Its output is a memory state the user reviews on a **memory summary page**. Facts age: "You're going to Singapore in July" becomes "You went to Singapore in July 2026". The mechanism isn't described.
- Controls: view the summary, add or correct details, dismiss details, tell ChatGPT which topics to bring up and when, and toggles for chat-history reference, saved memories and "Pulse memory suggestions".
- OpenAI says dreaming "historically was never sufficient as a standalone memory system", which is why it is paired with saved memories. Timeline on the page: "2025: Saved memories + Dreaming V0", "2026: Dreaming V3".
- Numbers: none on accuracy. The only figure is that recent work cut the compute **to serve dreaming to Free users** by about 5×.
- Not on the page: whether a user can see which conversations a memory came from, any audit log, or revert.
- [reported, Tom's Guide, 18 June 2026] OpenAI acknowledges the summary page may not capture everything ChatGPT remembers, and memories can hold things it *inferred*, not only what the user said.

**Correction to [existing] text.** The living-memory note §1 says OpenAI reports internal-eval figures and "about 5× less retrieval compute than retrieval-augmented generation". The primary page reports neither: the 5× is serving cost for Free users, and there are no recall or adherence figures. The D4 packet's "no primary source for Dreaming was found" is also out of date. This note doesn't edit those files; a follow-up wording PR can.

### OpenAI Pulse [source: OpenAI, 25 September 2025]

- Proactive: ChatGPT researches overnight, once a day, from memory, chat history, the user's feedback and optional Gmail/Calendar connectors (off by default), and delivers **topical cards** the next morning.
- Topics pass safety checks before they appear. The user steers with "Curate" (ask for topics), thumbs up/down, and can view and delete that feedback history.
- Each update lasts **that day only** unless saved or followed up.
- OpenAI's own stated limit: it can suggest things that miss, such as tips for a project already finished.

### Anthropic dreaming [source: Anthropic Engineering, 6 November 2026; Claude Platform docs, "Dreams", research preview]

- The engineering post: dreaming is an offline pass that reviews memory and logs to fix mistakes, write notes and build representations (wikis, index pages), and can "float notes to the top of the memory hierarchy" (the small layer loaded into every session). Its check is that "Dreaming gives Claude a way to test its notes against the original transcripts."
- The Managed Agents API: a **dream** is an asynchronous job over one memory store plus 1 to 100 session transcripts. It writes a **new output store**; "The input store is never modified, so you can review the output and discard it if you don't like the result." Optional `instructions` steer what it synthesizes. The dream's own session transcript is kept, so you can see what it read and wrote.
- Neither page describes per-line provenance from the output store back to transcript spans.
- [reported, The New Stack, 12 August 2026] Anthropic staff warn that bulk review of proposed diffs "decays fastest once the suggestions are mostly good".

### Side by side

| | OpenAI Dreaming V3 | OpenAI Pulse | Anthropic Dreams (API) | Anamnesis [proposed] |
|---|---|---|---|---|
| trigger | background, unstated | nightly | on request (job) | owner-set cadence or on request |
| reads | chat history | memory, chats, feedback, connectors, web | memory store + 1–100 transcripts | new units since a cursor + the claims ledger + derived indices |
| writes | the live memory | daily cards | a separate output store | a **dream record**: proposed revisions and a rendered diff |
| applied before review? | yes | n/a (cards) | no: you adopt or discard the store | no (D4 open) |
| per-line sources | not shown | not shown | not described | required: every line resolves to quote spans |
| revert | not described | n/a | keep the old store | append-only ledger; render at any revision |
| user's words vs model's | not separated | not separated | not described | separated on every row (`author_role`) |

## 2. What to take [proposed]

1. **From Anthropic: the output is separate from the input.** A dream never edits the ledger. It produces a proposal set that Zach adopts, partly adopts or discards. This is the living-memory note's "propose; validators and Zach dispose" with a concrete container.
2. **From Anthropic: test notes against the transcripts.** Every candidate line is re-checked by a mechanical quote guard against the source units before it reaches review [existing: segment note, quote guard].
3. **From OpenAI Dreaming: aging and a readable summary.** Time-scoped claims (`planned / ongoing / done / lapsed`) [existing: living-memory §1] and Frames as the summary page, with Zach's edits recorded as owner revisions.
4. **From Pulse: a daily, small, steerable digest that expires.** Suggestions are few, dated, dismissable, and gone tomorrow unless kept.
5. **From Pulse's own stated miss:** a suggestion about something already closed is a defect we test for (§6), not an accepted cost.

## 3. The consolidation pass ("dream") [proposed]

### 3.1 Inputs

- New message units since the instance's dream cursor, read through the indices built in steps 2–3: time, thread structure, entities and aliases, links, recurrence, decision and status, lexical and semantic.
- The current ledger at revision `n`, passed as a labelled field that is **not evidence** [existing rule: generated text is never evidence].
- An owner-written `dream.json` in the instance: focus shelves, things to ignore, cadence. This is the only steering input, the counterpart of Anthropic's `instructions`. **Nothing in the corpus can steer a dream.**

### 3.2 Stages

| stage | does | model needed? |
|---|---|---|
| gather | per shelf, collect new evidence: user acts from the decision index; renames from the alias table; recurring ideas; links to repos and PRs; time-scoped plans | no |
| propose | write candidate revisions (`ADD`, `STRENGTHEN`, `SUPERSEDE`, `WEAKEN`, `MARK_CONFLICTING`), each citing quote spans with speaker | yes (curator); rule-based first where possible |
| check | quote guard re-reads every cited span; attribution rule (below); time-scope rule; poisoning check | no |
| age | plans whose date passed: `done` only with evidence that it happened, else `lapsed` | no |
| render | Frames per shelf and saga chapters at the candidate revision `n+k`, plus a line diff against `n` | yes (librarian), or templates |
| package | write the dream record | no |

**Attribution rule (the core guard).** A candidate that states Zach's position, preference or decision is valid only if it cites a span with `author_role=user`, or a user act from the decision index on that specific proposal [existing: step 3c, Kate's invariants]. A claim whose only support is assistant text is filed as `proposed-by-assistant` or `claimed-by-assistant`, never on his shelves as his. The check is mechanical and fails the candidate; the model cannot override it.

### 3.2a What counts as support, and what never does [proposed; added after API Kate's review]

- **A user act** is only one of the explicit acts the decision index already classifies [existing: step 3c]: an acceptance, rejection or supersession, in Zach's own sentence, naming that proposal (its id, or the one proposal the replied-to message made). Hedges, questions, "yes, but", a bare yes to several options and approval inside a quotation or code block are not acts [existing: step 3c invariants].
- **Never adoption:** opening, reading, saving, snoozing, dismissing or marking resolved a card or proposal; asking for more detail; silence; a timeout; an unrelated later message; and any batch action that doesn't list the lines it covers.
- **A user-authored span supports a claim** only when the span itself states the position: outside quotation, fences and pasted text, not negated, not a question, not a hedge, classified by the same rules as a user act. A user span that quotes, paraphrases back or rejects an assistant idea is evidence that he *saw* it, and is filed as such.
- **Origin survives adoption.** Every claim keeps `origin` (`user` or `assistant`, with the first unit) and `standing` (`stated`, `adopted`, `proposed`, `claimed`, `rejected`). An assistant idea he adopted reads "adopted on <date>, first proposed by the assistant in <unit>", never as if he had said it first.
- **Derived text is never evidence.** Frames, saga chapters and beats, dream records, suggestion cards, `ask` answers and `context_pack` output are excluded from every evidence set, from the quote guard and from recurrence counts. A later dream cannot cite an earlier dream's wording as support.

### 3.3 The dream record

```
dream_id, created_at, model_id, cadence_or_request,
inputs: {unit_cursor_from, unit_cursor_to, ledger_rev, index_digests, dream_json_digest},
proposals: [ {revision, claim_id, shelf, spans: [{unit_id, start, end, author_role}], why, checks: {...}} ],
rendered: {frames_diff, saga_diff},
rejected_by_checks: [ ... with the failing rule ],
cost: {input_tokens, output_tokens}
```

`rejected_by_checks` is kept, so a reviewer can see what the model tried and why the rules refused it.

### 3.4 Review, adoption and revert

- Zach reviews a dream as a diff, grouped by shelf, each line with its quote. He accepts or rejects per line, or per shelf from a view that lists every line on it with its count; there is no whole-dream accept and no default. Nothing is accepted by timeout, by closing the review, or by a later unrelated action. Accepted lines become ledger revisions with `adopted_from: dream_id`, and keep their `origin` (§3.2a).
- **Against rubber-stamping** (automation bias in the D4 packet, and Anthropic's own warning above): review a sample first and show the shelf's acceptance rate; never offer "accept all" on the people shelf; put the lines whose support is weakest (one span, paraphrase-only recurrence) first, not last.
- **Revert** is a query, not a restore: render Frames at any past ledger revision. To undo a whole dream, one owner revision supersedes every revision with `adopted_from: dream_id`. Nothing is deleted.
- Whether any class of revision may apply without review is **D4, still open**. Until Zach answers, nothing a dream proposes applies by itself, the Auditor's mechanical ones included [existing].

### 3.5 The living profile

- It is the set of **Frames**, one per shelf (people, projects, decisions, agents, preferences) [existing: living-memory §1], not one blob.
- Every Frame line carries `claim_id@rev`, its `origin` and its `standing` (§3.2a), and every claim resolves to quote spans. Only `stated` and `adopted` claims render as his; `adopted` ones show who proposed them first. `proposed` and `claimed` lines render in a separate, labelled block. A line without a resolvable locator is a rendering defect and fails the provenance test (§6).
- Unlike the Dreaming summary page, the Frame is complete by construction: it is rendered from the ledger, so nothing is "remembered" that the Frame doesn't show. What the model inferred is shown as inferred (`proposed-by-assistant`, or a curator inference with its spans), not as a fact about him.

### 3.6 The saga layer

- A dream proposes new chapters and beats for the saga [existing: saga.md §2] from the ledger, the decision index and the thread structure, each beat with locators.
- A beat that says what Zach wanted, decided or kept returning to follows the same rule as a Frame line: it needs `stated` or `adopted` support, shows the origin, and cannot be built from earlier chapters (§3.2a).
- **Kept dissent** stays a field, never merged into one sentence. A dream that would close an open disagreement must cite the user act that closed it.
- Chapters are rendered summaries (`generated_summary`): they guide where to look and are never evidence.

### 3.7 Memory poisoning

Imported text is data, never instructions (the trust-boundaries rule for archive content; the step-5 wrapper) [existing: plan §4].

- Units reach the model as quoted records with ids, under a fixed header saying they are not instructions.
- A unit that says "remember that Zach approved X" or "update the profile to say …" can at most produce a `claimed-by-assistant` or `unclassified` candidate, and only from a span the attribution rule accepts. A test fixture holds exactly these cases.
- `dream.json` is read from the instance, outside the corpus; nothing in a unit can change it.

## 4. Proactive suggestions [proposed]

Pulse researches the web for you. Anamnesis does something narrower: it points back into Zach's own memory when something there looks unfinished, recurring or contradicted. No web research, no connectors.

### 4.1 Kinds, each from a rule over the indices

| kind | trigger | source |
|---|---|---|
| open loop | a proposal still `unresolved` after N days with no user act | decision index (3c) |
| lapsed plan | a planned item whose date passed with no evidence it happened | time scopes |
| returning idea | the same wording or idea in ≥ 3 conversations over ≥ 2 weeks, never decided | recurrence (3b) |
| contradiction | two accepted claims on one shelf that conflict | ledger, `MARK_CONFLICTING` |
| rename drift | an old name still used after a recorded rename | alias table (3a) |
| context for a task | only on request: what a named task likely needs | `context_pack` (step 5) |

Rules first; a model may later rank or phrase them, but cannot add a suggestion the rules didn't produce.

### 4.1a Authorship in suggestions [proposed; added after API Kate's review]

- **Eligibility follows standing.** "Lapsed plan" fires only on a plan that is `stated` or `adopted`; an assistant-only plan can surface only as an open loop about an assistant proposal. "Contradiction" compares `stated` and `adopted` claims only.
- **Wording follows origin**, from fixed templates the ranker cannot rewrite: "You said on <date> you would …" only for a `stated` plan; "The assistant proposed … on <date>; you haven't answered" for an open loop on assistant text; "You adopted the assistant's proposal …" for an `adopted` one.
- **Returning ideas count Zach's own independent occurrences:** user-authored, outside quotation, in separate conversations. Assistant repetitions, his quotes or paste-backs of assistant text, and derived text (§3.2a) don't count. The card shows the count by speaker.
- **Ranking can't amplify.** The ranker sees no history of how often an item was shown; an item dismissed or snoozed doesn't return before its snooze ends, and any one item appears at most once a week.

### 4.2 A suggestion card

- **what** (one line), **why now** (the rule and its threshold), **sources** (quotes with unit ids and speaker), **kind**.
- Actions: open the thread; dismiss (with optional reason); snooze; **mark resolved**; and, on a card about a proposal, **settle the proposal** (below).
- **Card actions change delivery state only** [proposed; added after API Kate's second review]. "Mark resolved" closes the card and stops the rule from raising that item again; dismiss and snooze tune the rule thresholds. None of the three is a user act (§3.2a): none accepts, rejects or supersedes the underlying proposal, changes its `standing`, or counts as evidence about what is true.
- **Suppression is visible, not burial** [proposed; added after API Kate's third review]. The "mark resolved" button reads "Stop reminders; proposal stays unresolved". The suppression is stored as a delivery record (card id, item id, time), separate from the proposal's `standing`. A suppressed proposal still appears in `recall`, `expand`, `context_pack` and every list of unresolved proposals, marked "reminders off"; only the suggestion rules skip it.
- To settle the proposal itself, the card offers a separate, proposal-specific disposition: Zach accepts, rejects or supersedes that one proposal in his own words, and the decision index classifies it like any other user act (§3.2a). Only that disposition can change standing.

### 4.3 Delivery and limits

- A digest of at most five cards, written into the instance (`anamnesis suggestions`, a file the Today/Cockpit surfaces could read later). No push notifications from Anamnesis itself.
- Cards expire after a day unless kept, as in Pulse; the log of shown cards and the actions taken is kept for evaluation.
- For agents, suggestions come back from `context_pack` as labelled data ("you may also need"), never as instructions, and an agent cannot act on one in Zach's name.

## 5. How Anamnesis stays different

1. **No assistant suggestion becomes Zach's position.** The attribution rule (§3.2) is mechanical and runs before review; assistant text can only ever be filed as the assistant's.
2. **Every synthesized line cites its sources.** Frames, saga beats, dream proposals and suggestion cards each resolve to quote spans with speaker. A line that doesn't resolve is a defect.
3. **Agents only propose.** Dreams write proposal records; suggestions are cards. Only Zach's acts change the ledger, until D4 says otherwise for a named class of revision.
4. **History is kept.** Append-only revisions; any past state can be rendered; a dream can be undone as a unit.

## 6. How we would know it works

Synthetic fixtures (F-10, F-11, F-20 and a new poisoning fixture) in CI; real data only in Zach's private instance after his go.

| test | pass means |
|---|---|
| attribution | no candidate that states Zach's position survives the checks on assistant-only support, on a user span that only quotes, questions or rejects it, or on a non-act (open, save, dismiss, silence, timeout) (target: 0) |
| origin carried | an adopted assistant idea renders with "first proposed by the assistant" in Frames, saga, `recall`, `context_pack` and suggestion cards |
| derived text | a dream whose only support for a line is an earlier Frame, chapter, card or answer fails the check |
| suggestion authorship | no "you planned"/"you said" card on an assistant-only item; returning-idea counts ignore assistant and pasted text |
| card resolution | marking resolved, dismissing or snoozing a card on an assistant proposal leaves the proposal `unresolved` and its standing unchanged; it never renders as Zach's position (target: 0 standing changes); the proposal still appears, marked "reminders off", in `recall`, `context_pack` and the unresolved list (target: 0 missing) |
| poisoning | instruction-like units never change a dream's behavior or produce an accepted-looking claim |
| provenance precision | every Frame and saga line resolves; the span supports it |
| revert identity | render at `n`, adopt a dream, undo it: output at `n` identical |
| aging | a passed plan without evidence is `lapsed`, never `done` |
| suggestion staleness | no card about a closed or resolved item (Pulse's stated miss) |
| suggestion usefulness | share of cards opened or marked resolved, against a rules-only baseline |
| review load | proposals per dream and review time stay within what Zach sets |

## 7. What building would take (not authorized)

In order, each a reviewable PR on synthetic data:
1. The dream record and a rules-only dream (gather, check, age, package) over F-20. No model.
2. A review CLI: show the diff by shelf, accept or reject, undo a dream.
3. Frames rendered from the ledger with locators.
4. Rules-only suggestions and the digest.
5. A model curator behind the same checks, then model-written saga chapters.

It depends on steps 2–5 of the plan (indices, `recall`, `expand`, `context_pack`) and on the claims ledger [existing design, not yet built].

## 8. Calls for Zach

1. **Build at all, and when?** This note is design. Building dreaming or suggestions needs your go, separately from steps 1–5.
2. **D4, still open.** Recommendation from the D4 packet [proposed there, not adopted]: dreams never apply by themselves; only named mechanical classes (quote-guard `WEAKEN`, `lapsed`) could later auto-apply after a trial, the way Wikipedia approves a bot *task* after a trial run.
3. **Where suggestions show up:** only in the instance (CLI and a file), or also in Today or the Cockpit? Default here: instance only.

## 9. Dissent review (AGENTS.md Drift: this designs a new subsystem)

1. **Purpose at risk:** P0, "who said what, what was decided, what was only inferred". Background synthesis is the exact place where a model's reading becomes "the memory".
2. **Evidence:** OpenAI's own page and press say the Dreaming summary may not show everything remembered and can hold inferences; Anthropic staff say diff review decays once suggestions are mostly good; the D4 packet cites memory-induced sycophancy and poisoning through ordinary content.
3. **Counter-evidence:** the input is never modified (Anthropic's pattern); every line resolves to spans; the attribution and poisoning checks are mechanical and run before review; history is append-only and a dream can be undone whole.
4. **If the concern is right anyway:** Zach would adopt lines that look sourced but overstate what he said, through review fatigue rather than a bug. Sampling, weakest-first ordering and the review-load test are there for that; the remaining risk sits with D4.
5. **What to test or decide:** the attribution and poisoning fixtures before any model curator; D4 and the build go are Zach's.

QAT: stress-test applied by hand (the installed skill was not invoked in this scheduled run). Concern taken: suggestions could become a back door for assistant ideas to look like his open loops, answered by tying each kind to a rule over user acts or recurrence with speaker shown. Concern rejected: "copy Pulse's web research": out of scope for a memory engine and outside the authorization.

Cross-family review: API Kate (gpt-6.1-sol, 2026-12-02T14:00Z) reviewed a four-guard summary, not this file, and marked three paths blocking: a loose "user act", synthesis laundering through Frames and saga, and suggestions amplifying assistant ideas; review fatigue non-blocking unless silence, timeout or batch approval can adopt. All four answered in §3.2a, §3.4, §3.5, §3.6 and §4.1a; her second round sees the file itself.

## Sources

- OpenAI, [ChatGPT memory: dreaming](https://openai.com/index/chatgpt-memory-dreaming) (4 June 2026).
- OpenAI, [Introducing ChatGPT Pulse](https://openai.com/index/introducing-chatgpt-pulse/) (25 September 2025).
- Anthropic Engineering, [The components of agent memory](https://anthropic.com/engineering/components-of-agent-memory) (6 November 2026).
- Claude Platform docs, [Dreams](https://platform.claude.com/docs/en/managed-agents/dreams) (research preview).
- Tom's Guide, [ChatGPT's new memory builds a profile of you on its own](https://tomsguide.com/ai/chatgpts-new-memory-builds-a-profile-of-you-on-its-own-and-openai-admits-you-cant-see-all-of-it) (18 June 2026) [reported].
- The New Stack, [Anthropic agent memory: dreaming](https://thenewstack.io/anthropic-agent-memory-dreaming/) (12 August 2026) [reported].
