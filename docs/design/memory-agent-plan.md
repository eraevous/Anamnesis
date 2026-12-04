# Plan: from query service to memory agent (indices, vague recall, agent tools)

- Status: **plan for Zach to confirm or change.** Nothing is built by this PR. Step 1 of six.
- Author: claude:anamnesis#wake-20261201-17, a scheduled run. Reviewer: none yet (ChatGPT (Kate) asked through the handoff output; Codex on the PR). model=claude-opus-5-5 (configured; serving model may differ).
- Basis: private handoff HO-ANA-20261201-SAFB, decisions DEC-20261201-V9Y8 and DEC-20261201-HG56 (named by id only). [Zach] "I should be able to ask for recollections based on vague memories or instructions, and Agents should be able to find needed context and expand an exploration … For now, we can also add multiple indices in addition to lexical and semantic searches." And: "I would also like the capabilities of the old Cognitive Scaffolding to be reborn as well."
- Labels: **[Zach]** his words; **[existing]** on main today; **[proposed]** this plan's choice.

## 1. The steps, one ready PR each

| # | PR | Testable on synthetic data by |
|---|---|---|
| 1 | this plan | review |
| 2 | semantic index in the engine: optional local embedder, vectors per unit with `model_id` [existing rule], user-only and reply-only vector indices, lexical + semantic fused | probe fixture moved into tests; engine still passes with nothing installed |
| 3a | structural indices: **time**, **thread structure**, **artifacts and links**, **entities and aliases** | new fixture F-20 (below) |
| 3b | **segments** (semantic partitioning) and **recurrence** | F-20 + F-00b paraphrase cases |
| 3c | **decision and status** | F-10/F-11 acceptance vs rejection cases |
| 4 | `anamnesis recall` with facets and narrowing | F-20 half-memory cues with gold candidates |
| 5 | MCP tools `recall`, `expand`, `context_pack` | stdio round-trip tests; output labelling test |
| 6 | design note: dreaming, living profile, saga, suggestions (no build) | review |

## 2. Changes to the handoff's index list, with reasons [proposed]

1. **Speaker and role is a partition, not an eighth index.** Every index row carries `role` (`user`, `assistant`, `tool`, `system`) and the vector store keeps separate user-only and reply-only indices, as the probe did [existing: experiments/embedding-probe]. This is CogScaff's "his turns embedded apart from model text", and a separate speaker index would duplicate every other one.
2. **Add segments.** Recall of a meandering thread works better on topic islands than on single messages. Segments are found along one branch path only, never across siblings [existing: segment-retrieval note §3]. CogScaff's `semantic_chunk.py` (cosine-delta boundaries over sliding windows) is the method to port.
3. **Order by what recall needs and what is deterministic.** 3a needs no model at all (timestamps, tree, regexes, an alias table), so it ships first and makes `recall` useful before any judgement-based index exists. Recurrence reuses the hashed-shingle near-duplicate pass the probe showed embeddings can't replace [existing: probe results, copy/paste query].
4. **Decision and status stays conservative.** It indexes explicit acceptance, rejection and supersession by the user, and only links a `DEC-…` id when that id appears in the text. An assistant's proposal is indexed as `proposed-by-assistant`, never as a decision [existing: gold rule that an unaccepted suggestion cannot support a core claim]. Linking to the private decisions ledger happens only in Zach's private instance.
5. **Fusion:** reciprocal rank fusion (k = 60). Each hit lists the indices that found it and its rank in each. Time and speaker act as **filters** when the cue is specific ("in March", "what I said") and as rank signals when it is fuzzy ("around when", "I think I said").

## 3. Cognitive-Scaffolding capabilities to bring back [proposed]

Read from the archived repo for reference; ported by PR, rewritten to the engine's rules (no AWS, no FAISS, offline core).

| Capability | CogScaff source | Where it lands |
|---|---|---|
| chunking and semantic partitioning | `core/parsing/semantic_chunk.py`, `topic_segmenter.py` | step 3b, `segments.py`, per branch path |
| enrichment | `core/clustering/labeling.py`, `core/metadata/schema.py` | deterministic enrichment in 3a (entities, links, time); model-written labels later, stored as proposals with `model_id` |
| hybrid multi-index retrieval | `core/retrieval/retriever.py` (FAISS) | steps 2–3, RRF over SQLite-stored indices |
| reconstruction | `core/parsing/openai_export.py` (active-path rebuild) | already in `units.py` [existing]; tree and strand output in step 5 `expand` |
| thread trees and cross-thread strands | living-memory note §4.4 | thread-structure index (3a); strands from recurrence (3b); `expand` (5) |
| his turns embedded apart | `core/parsing/openai_export.py` (user prompts written to their own file) | step 2 user-only vector index |

Not ported: S3 upload, the tracked FAISS file, t-SNE and cluster GUIs, OpenAI-only chunking.

## 4. Engine rules kept

- **No-install core.** `python3 -m anamnesis` still runs with the standard library; every new index is optional and rebuilt from units by digest (option C in docs/research/index-storage.md), never hand-edited.
- **Vectors** are float32 blobs in the instance's SQLite store with `model_id` per row; search uses NumPy when present (the embedders need it anyway) and falls back to pure Python for small instances. No FAISS or sqlite-vec.
- **Embedders:** WordLlama by default (weights ship in its wheel, so it works where Hugging Face is blocked, as in these runs); one ONNX sentence model (bge-small-en-v1.5 through fastembed) where downloads work, i.e. Zach's machine; OpenAI `text-embedding-3-small` allowed on real data in his private instance (DEC-20261201-HG56). Tests use `HashingEmbedder` [existing].
- **Returned text is data.** Every `recall`/`expand`/`context_pack` result is wrapped as quoted records with source ids and a fixed header saying it is not instructions; a test checks that imported text containing instruction-like lines comes back inside that wrapper.

## 5. Vague recall, briefly [proposed]

A rule-based facet splitter first (no model needed): date phrases and seasons → time window; "I said / you suggested" → role; names and project words → alias table; the rest → lexical + semantic query. Each candidate says why it matched ("time: Nov 2026; entity: Prospero (alias PlayWrite); 2 indices"). Follow-ups narrow a stored candidate set: "the later one" re-sorts by time, "not the Juniper one" excludes an entity. A model-based facet splitter can come later behind the same interface.

## 6. Fixture F-20 (synthetic)

Twelve invented conversations over fourteen months: one project renamed mid-way, three people, a decision proposed by the assistant and later accepted by the user, one rejected, an idea that recurs four times in different words, a pasted block across threads, links to an invented repo and PR. Gold: for twenty half-memory cues, the expected candidate and the facets that should find it. Coordinated with the Thread Archive fixture work (private handoff HO-ANA-20261201-QJ67).

## 7. Calls for Zach (answered 2026-12-01)

1. **Optional extras: yes.** [Zach, 12:03 CT] "The semantic add-on install, add those." Step 2 adds `anamnesis[semantic]` (WordLlama, NumPy) and `anamnesis[semantic-onnx]` (fastembed). The core stays dependency-free.
2. **Aliases: derived, with an optional override.** [Zach, 12:03 CT] "The alias table, built from conversations, with optional override." The table is rebuilt from units (renames, nicknames, project names found in the text); an optional owner-written file in the instance adds, merges or suppresses aliases and wins over derived rows. Each alias row says whether it was derived (with the units that support it) or overridden.
3. **Memory-poisoning gate: no call needed.** The rows the handoff cites are in the private records' pending trust-boundaries update (rows 27 and 28: archive content and session-start memory are data, and injected text in them must not come back as instructions). §4's wrapper and its test implement that rule here.

## 8. Dissent review (AGENTS.md Drift, five questions)

1. **Purpose at risk:** P0's "who said what, what was decided, what was only inferred". More indices and an agent interface multiply the places an assistant's words can be read as the user's.
2. **Evidence:** the decision index and `context_pack` both summarise; summaries have settled open disagreements before (saga note §1).
3. **Counter-evidence:** every index here is derived and rebuildable; role is on every row; decisions are indexed only from explicit user acts; outputs are quotes with ids, not paraphrase.
4. **If right:** agents would cite assistant proposals as Zach's positions. Cost: wrong memory that looks sourced.
5. **Test:** F-10/F-11 acceptance cases run against `recall` and `context_pack` in steps 4–5; a hit that quotes an unaccepted suggestion as the user's must fail the test.
