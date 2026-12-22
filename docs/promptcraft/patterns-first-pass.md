# PromptCraft patterns: first pass

- Status: **draft, not admitted.** Twelve patterns from Zach's own turns as the Kairos records show them, scored against the tests in [the design note](../design/promptcraft-pattern-library.md) §2. Only Zach admits a pattern.
- Author: claude:anamnesis#wake-20261222-13, a scheduled run. Reviewer: none yet (a Kate pass is step 3 of the note's order of work). model=claude-opus-5-5 (configured; serving model may differ).
- Basis: private handoff HO-ANA-20261222-7GNS, DEC-20261222-AZ28.
- **Sources:** the private Kairos records repository, pinned at commit `fd1a2db5`. `R@fd1a2db5:` below abbreviates it. Records are named by id: a decision line (`DEC-…`), a handoff (`HO-…`), a challenge (`CH-…`), a conversation file by date and title. **Chat exports were not read** (note §6), so this pass sees Zach's turns only where an agent recorded them.
- **Quotes** marked **[Zach]** are his words as recorded in a decision line's `basis`, at that commit. The decision line names its original locator (a session and a time); that original was not re-checked in this run: *text versus record checked; record versus original unverified*.

How to read a pattern: **Statement** is the prescriptive line. **Aim** is what the move tried to do (`said` if he said so, `inferred` if not). **Outcome** is what later records show, kept apart from the aim. **Grade** is E0 to E3 (note §2.2). **Credit** gives origin, name and shape separately (note §2.3).

## Summary

| # | Pattern | Move | Grade | Origin |
|---|---|---|---|---|
| 1 | Separate success tests | check | E2 | several lanes and Kates; named by Zach |
| 2 | Ask for ramifications, not mechanics | frame | E3 | Zach |
| 3 | Untangle bundled decisions | split | E3 | Zach |
| 4 | Answer by item, with amendments inline | split / bound | E2 | Zach |
| 5 | Ask for the reading back | check | E2 | Zach (idea); coordinator (format) |
| 6 | Push back on the glass box | reframe | E2 | Zach |
| 7 | Point to a known system as the spec | analogise | E3 | Zach |
| 8 | Name the missing type in passing | name | E2 | Zach |
| 9 | Test the reading with a fresh reader | check | E3 | Zach |
| 10 | Tell the agents how you actually look | constrain | E2 | Zach |
| 11 | Make the convention a check | enforce | E2 | Zach |
| 12 | Wu Wei: use the tool that fits, or ask if one is worth building | route | E1 | Zach (with Kate's routing proposal) |

All twelve pass P1 to P3 unless a row says otherwise.

---

### 1. Separate success tests

- **Also called:** "Premises, pressures, precision" (Zach's name for the reasoning style, as quoted in the handoff; first-hand locator not in the records).
- **Statement:** Name each success test separately, write them down before the work runs, and don't let one stand in for another.
- **Move:** check. **Aim** (`said`, as the handoff quotes him): he called it "the reasoning I prefer".
- **Appearances:**
  - R@fd1a2db5: conversation 2026-12-19 "Kates ask Assay about evaluation": the coordinator's ask asks whether Assay can tell "the models agree" from "it's right" from "it helped"; Assay answers with a method that freezes tasks and graders by hash before any run.
  - R@fd1a2db5: conversation 2026-12-19 "BIZ: Kate asks BIZ about ranking": claude:biz (2026-12-20T15:17Z) proposes writing down two separate success tests for one engagement "so a happy client doesn't get counted as a proven proposition" (the coordinator's later paraphrase).
  - Research's stage-1 reasons list, committed before any run (commit `f7f4912c` in the records repository).
- **Outcome:** three lanes reached the same rule from research, evaluation and business; the coordinator wrote that down (BIZ conversation, 2026-12-22T05:58Z), and Zach then made it the first PromptCraft pattern (DEC-20261222-AZ28). It was used again here: the design note's §2 is two tests written before scoring.
- **Grade: E2.** The rule was reused across lanes, but no record yet shows a case where keeping the tests apart *changed a result*. That would make it E3.
- **Credit:** origin: the 2026-12-19 asks and the Assay, BIZ and Research lanes' answers (several, close together; which was first is not settled here). Named by: Zach. Shaped as a rule by: the coordinator. *Not* Zach's origin; his contribution is the name and the choice to make it a pattern.

### 2. Ask for ramifications, not mechanics

- **Statement:** When asking for help with a decision, ask what changes if you make it, what doesn't, what the counterfactual is, whether it can wait and what depends on it, not for a description of what the action does.
- **Move:** frame. **Aim** (`said`): "Think decision support."
- **Appearance:** DEC-140 (R@fd1a2db5: governance/decisions.jsonl). **[Zach]** "I don't need that to be like literally what happens. I mean, what is the ramifications? … what changes if I make this, what doesn't, what's the counterfactual? Can this wait? What depends on this decision?"
- **Outcome:** the five questions became the standard form for asking Zach anything: the daily decision sheet's entries (lane rules §6), the "Calls for the owner" tables in design notes (this repository's PR #47 §9, and this PR's), and a decision-support record kind.
- **Grade: E3.** Reused without prompting by lanes that never saw the original turn, and Zach's later answers to such tables are short and item by item (pattern 4), which is what the frame was for.
- **Counter:** the field guide notes "mechanism-heavy notes make the owner reverse-engineer the stakes", which implies the failure still recurs.
- **Credit:** origin, name and shape: Zach. The same turn also asks that Kate's judgement weigh "a little heavier" than the coordinator's: a related move, not scored here.

### 3. Untangle bundled decisions

- **Statement:** When a recommendation bundles several choices, split it into separate yes/no items, each with its own reversibility, before deciding any of them.
- **Move:** split. **Aim** (`said`): to stop accepting or rejecting conservative suggestions wholesale.
- **Appearance:** DEC-200. **[Zach]** "I'm going to start pushing back on some of the extremely conservative suggestions. Not all of them, but at the very least, I would like to untangle the decisions."
- **Outcome:** six items were then accepted separately (DEC-200, DEC-201); the field guide made it a named practice; and later proposals arrive pre-split, as numbered or lettered calls.
- **Grade: E3.** The split form was reused by every lane that brings Zach a decision.
- **Credit:** Zach.

### 4. Answer by item, with amendments inline

- **Statement:** Answer a list of proposals item by item, and attach any amendment or bound to the item it changes, in the same turn.
- **Move:** split / bound. **Aim** (`inferred`): to keep each yes small and exact, so nothing extra is read into it.
- **Appearances:** DEC-239 **[Zach]** "Yes to A, C, B"; DEC-255 "1) yes. 2) yes. 3) yes."; DEC-244 **[Zach]** "I agree to that with the following amendment … You don't have to continue to loop it"; DEC-214 **[Zach]** "I would like to enforce it as long as it doesn't break anything during this workday"; DEC-260 "The above is an amendment and clarification".
- **Outcome:** the amendment in DEC-244 survived into the adopted rule as written: a bounded second Copilot pass, not an indefinite loop (lane rules §2). DEC-214's bound became staged enforcement, warn first.
- **Grade: E2.** The bounded amendments show up in the rules. Whether item-by-item answers reduced misreadings isn't measured.
- **Credit:** Zach. The lettered or numbered calls he answers are the agents' format (pattern 3's outcome).

### 5. Ask for the reading back

- **Statement:** When your words weren't an explicit instruction, have the other side say back what it heard and what it will do, and answer yes, no or adjust.
- **Move:** check. **Aim** (`said`): **[Zach]** "How can we enforce some clearer 'You said this, which I'm pretty sure meant this' yes/no clarifications?" (DEC-224).
- **Outcome:** the coordinator proposed the `You said → I read it as → So I'll` form, Zach adopted it as described, and decision lines from then on carry a reading, enforced by the ledger check. It is visibly used in both directions: "That reading is correct" (DEC-256), "Your readings for 258 and 257 are correct" (DEC-260), and "Adjust." (DEC-20261222-AZ28, the decision behind this very pass).
- **Grade: E2.** Used often and enforced by a check, so reuse isn't voluntary; that keeps it below E3 under the note's rule. An "Adjust" shows it catching a misreading at least once.
- **Counter / before:** DEC-184 shows the problem it solves: "be public, yet" needed a coordinator's reading ("not be public yet").
- **Credit:** idea: Zach. Format and enforcement: the coordinator.

### 6. Push back on the glass box

- **Statement:** When the advice is to keep testing before shipping, ask how you will learn without putting something live, and ship a labelled, reversible experiment.
- **Move:** reframe. **Aim** (`said`): **[Zach]** "How do you expect to iterate if you only ever keep something in a glass box?" (DEC-200).
- **Outcome:** the build gate changed from a demonstrated benefit to an asserted one (DEC-200); `speckit derive` went live as an experiment (DEC-201); the later "test it as load bearing now" (DEC-212) applied it again.
- **Grade: E2.** The change of gate is recorded and used. Whether live experiments found what glass-box tests would have missed isn't yet shown in one record.
- **Credit:** Zach.

### 7. Point to a known system as the spec

- **Statement:** When a behaviour is hard to specify, name a system the other side can study that already has it, and let them borrow its model.
- **Move:** analogise. **Aim** (`said`): **[Zach]** "When a block or stall forms, please route resources to dry channels that are not stalled. If you aren't familiar with it, I recommend perusing discussions and other things about Satisfactory, the game." (DEC-187).
- **Outcome:** the lanes' flow rule (records `kairos/wake/flow-rule.md`) quotes the turn and works from "the Satisfactory picture"; the field guide's "route around a stall" row cites "Zach's Satisfactory model"; six weeks later the coordinator still frames merge throughput in the same terms ("one belt into the main bus", conversation 2026-12-20).
- **Grade: E3.** Reused, unprompted, long after the turn, and it still generates new framings.
- **Credit:** Zach.

### 8. Name the missing type in passing

- **Statement:** When you notice the vocabulary has no slot for something you care about, say so in the same breath ("X should be a record type, like Y"), without stopping the task.
- **Move:** name. **Aim** (`inferred`): to get a concept recorded without derailing the decision in hand.
- **Appearance:** DEC-031. **[Zach]** "my ambition (ambition should be a record type, like decision) is for others to find it useful."
- **Outcome:** `ambition` exists as a record type in Telosmith and the field guide uses it ("recorded so commitments don't foreclose it").
- **Grade: E2.** One clear case. A second would raise it.
- **Credit:** Zach.

### 9. Test the reading with a fresh reader

- **Statement:** To check whether something you made is clear, give it to a new context that hasn't seen it built, ask it fixed questions about it, and treat its confusion as the signal.
- **Move:** check. **Aim** (`said`): **[Zach]** "Confusion and mistakes are signals for refinement." (DEC-141).
- **Outcome:** run as "DEC-141 fresh reads" on Cockpit layouts (HO-CKPT-20261106-D1C5, runs 1 and 2) and on a later Cockpit page (HO-CKPT-20261115-PC6Y: six findings, fixed). The field guide names it as a practice for any diagram.
- **Grade: E3.** Reused by other lanes, with findings that led to fixes.
- **Credit:** Zach. The general idea (fresh-context review) predates Kairos; the visual, question-based form is his.

### 10. Tell the agents how you actually look

- **Statement:** Say plainly what you do and don't pay attention to, so the other side puts things where you will see them.
- **Move:** constrain. **Aim** (`said`): **[Zach]** "I would prefer to have more 'green' to look at, as I ignore Grey unless directed to it" (DEC-220).
- **Outcome:** draft-versus-ready became a signal of whose turn it is (lane rules §1).
- **Counter:** one statement wasn't enough. A ready PR opened by a bot account sat unseen for three days because it never reached his review list (relay-kit #60, lane rules §1); the fix was a second rule, asking him to review. The move works only as far as the self-description is complete.
- **Grade: E2**, with counter-evidence.
- **Credit:** Zach.

### 11. Make the convention a check

- **Statement:** When you agree to a practice, ask in the same turn how it will be enforced, and prefer a check that fails over a rule that relies on memory.
- **Move:** enforce. **Aim** (`said`): **[Zach]** "why can't we put that as a CI check?" (DEC-225); "we need enforcement of these things too" (DEC-237).
- **Outcome:** the hook guard became a CI check (DEC-225); readings became a ledger check (DEC-224); DEC-237's practice changes got a warn-first enforcement handoff.
- **Grade: E2.** The checks exist. Whether they cut the failures they target isn't measured in one record.
- **Credit:** Zach.

### 12. Wu Wei: use the tool that fits, or ask whether one is worth building

- **Statement:** When an existing cognitive tool fits the task, use it; when none does, ask whether the missing capability is worth building before building it.
- **Move:** route. **Aim** (`inferred`): least effort for the same result.
- **Appearance:** DEC-131. **[Zach]** "#4 is rolling Wu Wei, which also might be an Official Heuristic or part of the philosophy of the NewCode or PromptCraft we're doing here."
- **Outcome:** named an Official Heuristic. No later record in this pass shows a routing choice made because of it.
- **Grade: E1.** Endorsed; not yet shown working.
- **Credit:** the routing proposal (QAT-Kits issue #4, selective cognitive-tool routing) was Kate's; the name and the claim that it is a principle are Zach's.

---

## Candidates not scored

Seen in the records, but not yet with enough evidence for a pattern of their own:

- **Two clocks** (DEC-156): plan for the human clock apart from the machine clock. Fails P1 narrowly: it reads as a scheduling decision more than a move in a turn. It may be a pattern about *when* to continue.
- **Let agents talk as colleagues** (DEC-248, DEC-262): pattern 1 came out of such talk, which is promising evidence, but the credit for the conversations is mixed.
- **Refutation as discovery** (DEC-228: made-up facts "can occasionally spark new discovery in their interrogation and refutation"): one appearance, no outcome.
- **Weigh the other family's reviewer more** (DEC-140's second half; DEC-038): pertinent, not separated here from the review-order rule.
