---
name: review
description: Software factory review loop. Runs fresh-context reviewers in parallel on a feature's diff (architecture, consistency, practices, security, tests, spec, plus UX/UI/infra when relevant), has the approver decide DONE / FIX / ESCALATE, and dispatches fixes back to the implementer for up to 10 rounds. Normally invoked by factory:feature. Accepts extra review skills to inject, e.g. "+code-review:medium".
argument-hint: "<slug> [+skill[:args] ...]"
---

# Review loop

Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md`. Load `state.md` and `state.local.md`; set `W` = worktree and
`B` = merge-base of the feature branch with the default branch at plan time (record it in `state.md`
as `base` the first time).

**Independence rules.** Reviewers get **paths** to artifacts and the diff range: never your
reasoning, earlier findings, or what was fixed. Every round launches new agents (never `SendMessage`
to a previous reviewer; the one exception is the fix implementer, see §5). The approver alone decides; you don't re-triage its verdict.

Emit `phase phase=review status=start` on the first round.

## 1. Select reviewers

Changed files: `git -C W diff --name-only B...HEAD` plus uncommitted changes (there should be none;
the build commits every slice).

| Reviewer agent | Runs when |
|----------------|-----------|
| `factory:architecture-reviewer` (code mode) | always |
| `factory:consistency-reviewer` | always |
| `factory:practices-reviewer` | always |
| `factory:security-reviewer` | always |
| `factory:test-reviewer` | always |
| `factory:spec-reviewer` | always |
| `factory:api-reviewer` | the diff touches `*.proto`, `buf*.yaml`, OpenAPI specs, or API handler/transport code |
| `factory:ux-reviewer` | the diff changes a user-facing surface: CLI commands/flags/output, API request/response or error shapes, UI |
| `factory:ui-reviewer` | the diff touches frontend UI files |
| `factory:infra-reviewer` | the diff touches `*.tf`, Helm charts, k8s manifests, Dockerfiles, CI workflows (pass `model: opus` to the Agent call when it touches IAM, policies, network rules or secrets) |
| `factory:skill-reviewer` per injected skill | listed in the arguments (`+skill[:args]`) or in `project.md` → `review.extra_skills` (experimental) |

Rounds ≥ 2 run only the approver's **re-review scope**, with the diff range set to the commits since
the previous round, **plus** a full-range spec reviewer in the last round before DONE (fixes can break ACs).

## 2. Run the checks

In `W`, run the project's build, lint and test commands from `project.md` → Toolchain (scoped to the
affected modules if a full run is very slow, but always the full set before a DONE). Write the
results to `FEATURE/review/round-N/checks.md` (command, exit code, the relevant failure output).

## 3. Launch the reviewers in parallel

Emit `round n=<N> status=start reviewers='[...]'`. Launch every selected reviewer in one message
(`run_in_background` if available), each with `description: "review r<N>: <reviewer>"`. Prompt each one with:

```
Worktree: <W>   Diff range: <B or prev-round-sha>..HEAD   Round: N
Brain: <BRAIN>/{project,architecture,conventions,abstractions,learnings}.md, <BRAIN>/decisions/
Global learnings: <GLOBAL>/learnings.md (stacks: <stacks>)
Feature: <FEATURE>/{spec,design,settled,implementation-notes}.md   (spec-reviewer: no design.md)
Checks: <FEATURE>/review/round-N/checks.md
Review read-only. Return the findings format.
```

The plugin hook saves each report verbatim to `FEATURE/review/round-N/<reviewer>.md` when the reviewer
stops (it keys on the `review r<N>: <reviewer>` description, so keep that exact form). You don't copy
reports by hand.

**Wait correctly.** After each reviewer hand-back, run `python3 $F status <slug>` and do what its
`next` says. The moment it says `LAUNCH THE APPROVER NOW`, launch it — don't summarise findings to the
user first and don't wait for a reviewer you *think* is still running. Never tell the user which
reviewers are running without having run `status` in that turn (see protocol → "Agent state is read,
never remembered"). If `status` reports missing reports while nothing is running, run
`python3 $F collect <slug>`, then `status` again.

## 4. Approver

Launch `factory:approver` (description `review r<N>: approver`) with the round's directory, previous verdicts, the spec, `settled.md`,
`implementation-notes.md`, the worktree, the diff range, `max_rounds` (from `project.md` → `review.max_rounds`, default **10**)
and N. The hook saves its output to `review/round-N/verdict.md` (first line `# Round N verdict: <DECISION>`;
the dashboard parses it); confirm with `status` that `verdict` is true, emit `verdict n=<N> decision=<DECISION>`, and append the learnings candidates to `learnings-inbox.md`.
Update `state.md` (`review_round`, log).

## 5. Act on the verdict

- **FIX** → get the fix brief implemented. Run `status`: `last_implementer` is the most recent implementer.
  - **Small brief** (a handful of local, mechanical items) and that implementer was the previous
    round's fix implementer (or the last slice's): **continue it** with `SendMessage`, giving the path
    to this round's `verdict.md` and "fix mode, round N". It already holds the brain, design and code
    context, so this saves the start-up reading.
  - Otherwise (a large or cross-cutting brief, or continuing fails): launch a new `factory:implementer`
    in **fix mode** (description `review r<N>: fix`) with the paths to `verdict.md` (fix brief only),
    `design.md`, the brain and `W`.
  Either way it fixes, runs the checks, and commits `fix(<slug>): review round N`. Then go to round N+1.
- **ESCALATE** → present the approver's questions to the human with `AskUserQuestion` (its
  recommendation first). Record the answers in `settled.md`. If an answer sends the feature back to
  design or spec, return that to the conductor. Otherwise continue with FIX for the agreed items.
- **DONE** → write `FEATURE/review/summary.md`: a table per round (reviewers run; findings
  blocking/major/minor; fixed, deferred, rejected), the deferred items, and the final checks.
  Show the user the table and the deferred list. Set `phase: learn`, emit the phase events, and
  invoke `factory:learn` in the same turn (don't ask whether to start it).
