---
name: review
description: Software factory review loop. Builds a shared context pack per round and runs fresh-context reviewers on a feature's diff. Lean mode, one combined reviewer plus risk-triggered specialists that returns the verdict itself, up to 5 rounds. Full mode, a reviewer set scaled by diff size and risk (checklist, practices, architecture, security, plus API/UX/UI/infra when relevant), an approver that decides DONE / FIX / ESCALATE, up to 10 rounds. Normally invoked by factory:feature. Accepts --full and extra review skills to inject, e.g. "+code-review:medium".
argument-hint: "<slug> [--full] [+skill[:args] ...]"
---

# Review loop

Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` (especially **Modes**). Load `state.md` and
`state.local.md`; set `W` = worktree. `python3 $F status <slug>` → `mode` is **lean** or **full**.

**`--full`**, or the user asking for a full review at any point: `python3 $F mode <slug> full --reason
"full review requested"`. It takes effect at the next round; after a lean DONE, run one more round (in
full mode) before learn.

**Independence rules.** Reviewers get **paths** to artifacts, the context pack and the diff range: never
your reasoning, earlier findings, or what was fixed. Every round launches new agents. Never continue a
reviewer into a later round; the only `SendMessage` to a reviewer is lean mode's verdict request within
the same round (§4). In full mode the approver alone decides; in lean mode the combined reviewer does.
You don't re-triage either.

Emit `phase phase=review status=start` on the first round.

## 1. Start the round

`python3 $F review-round <slug>` starts the next round N. It writes the **context pack** every reviewer
shares (`review/round-N/context.md`, `diff.patch`, `round.json`) and prints the round, the ranges, the
diff size, the risk triggers and **`reviewers`**: name, agent, why, and `model` when it must be overridden.

- Launch exactly those reviewers, plus a `factory:skill-reviewer` per injected skill (arguments
  `+skill[:args]`, or `project.md` → `review.extra_skills`; experimental), named `skill`.
- You may **add** a specialist the triggers missed when the spec or design makes it relevant (the design
  changes authorization, say, in files whose names don't show it); say why in a `note`. Never drop one
  it selected.
- Round ≥ 2 is computed the same way: lean runs the combined reviewer again, plus specialists the fixes
  trigger; full runs the previous verdict's re-review scope, plus practices and checklist (whose spec
  pass always covers the full feature range), plus specialists the fixes trigger.

## 2. Run the checks

In `W`, run the project's build, lint and test commands from `project.md` → Toolchain (scoped to the
affected modules if a full run is very slow, but always the full set before a DONE). Write the
results to `FEATURE/review/round-N/checks.md` (command, exit code, the relevant failure output).

## 3. Launch the reviewers in parallel

Emit `round n=<N> status=start reviewers='[<names>]'`. Launch every reviewer in one message
(`run_in_background` if available), each with `description: "review r<N>: <name>"` (the name from
`reviewers`, e.g. `review r2: combined`) and the `model` override when present. Prompt each one with:

```
Round: N (<mode> mode, at most <max_rounds>)   Worktree: <W>
Context pack: <context>   (start here)   Diff: <diff>
Diff range: <range>   Full feature range: <full_range>
Feature: <FEATURE>/{spec,design,settled,implementation-notes}.md   (spec pass before reading design.md)
Earlier verdicts: <FEATURE>/review/round-*/verdict.md   (round ≥ 2)
Checks: <FEATURE>/review/round-N/checks.md
Specialists this round: <names, or none>   (combined reviewer only)
Review read-only. Return the findings format.
```

The plugin hook saves each report verbatim to `FEATURE/review/round-N/<name>.md` when the reviewer stops
(it keys on the `review r<N>: <name>` description, so keep that exact form). A combined reviewer's report
is split: everything from its `# Round N verdict:` heading goes to `verdict.md`. You don't copy reports.

**Wait correctly.** After each reviewer hand-back, run `python3 $F status <slug>` and do what its `next`
says. The moment it says `LAUNCH THE APPROVER NOW` or `CONTINUE THE COMBINED REVIEWER NOW`, do it: don't
summarise findings to the user first and don't wait for a reviewer you *think* is still running. Never
tell the user which reviewers are running without having run `status` in that turn (protocol → "Agent
state is read, never remembered"). If `status` reports missing reports while nothing is running, run
`python3 $F collect <slug>`, then `status` again.

## 4. Verdict

**Full mode: approver.** Launch `factory:approver` (description `review r<N>: approver`) with the round's
directory (context pack, reports, checks), previous verdicts, the spec, `settled.md`,
`implementation-notes.md`, the worktree, the diff range, `max_rounds` and N.

**Lean mode: the combined reviewer.**
- No specialists this round: its report already ends with the verdict.
- With specialists: when every report is in, `status` says `CONTINUE THE COMBINED REVIEWER NOW` with its
  agent id. `SendMessage` it: "Round N specialist reports: <paths>. Verify their blocking and major
  findings against the code, merge them with yours, and reply with the verdict only."
- If its report came back without a verdict, `status` says so: continue it once, asking for the
  `# Round N verdict:` section.

Either way the hook saves the verdict to `review/round-N/verdict.md` (first line `# Round N verdict:
<DECISION>`; the dashboard parses it). Confirm with `status` that `verdict` is true, emit
`verdict n=<N> decision=<DECISION>`, append the learnings candidates to `learnings-inbox.md`, and update
`state.md` (`review_round`, log).

## 5. Act on the verdict

- **FIX, full mode** → get the fix brief implemented. `status` → `last_implementer` is the most recent implementer.
  - **Small brief** (a handful of local, mechanical items) and that implementer was the previous
    round's fix implementer (or the last slice's): **continue it** with `SendMessage`, giving the path
    to this round's `verdict.md` and "fix mode, round N".
  - Otherwise (a large or cross-cutting brief, or continuing fails): launch a new `factory:implementer`
    in **fix mode** (description `review r<N>: fix`) with the paths to `verdict.md` (fix brief only),
    `design.md`, the brain and `W`.
  Either way it fixes, runs the checks, and commits `fix(<slug>): review round N`. Then go to round N+1.
- **FIX, lean mode** → fix it yourself, in this session. Emit `fix n=<N> status=start`, then work through
  the fix brief item by item, following `${CLAUDE_PLUGIN_ROOT}/agents/implementer.md` (fix mode). **You
  never dismiss an item**: if you believe one is wrong, ask the user with `AskUserQuestion` (your evidence,
  the reviewer's, and the options), and record the answer in `settled.md` so the next round doesn't
  re-raise it. Run the checks, commit `fix(<slug>): review round N`, emit `fix n=<N> status=done
  sha=<sha>`, and go to round N+1.
- **ESCALATE** → present the questions to the human with `AskUserQuestion` (the verdict's recommendation
  first). Record the answers in `settled.md`. If an answer sends the feature back to design or spec,
  return that to the conductor. Otherwise continue with FIX for the agreed items.
- **DONE** → write `FEATURE/review/summary.md`: the mode, then a table per round (reviewers run; findings
  blocking/major/minor; fixed, deferred, rejected), the deferred items, and the final checks.
  Show the user the table and the deferred list. Set `phase: learn`, emit the phase events, and
  invoke `factory:learn` in the same turn (don't ask whether to start it).
