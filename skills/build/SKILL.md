---
name: build
description: Software factory build loop. Runs the approved plan in the feature worktree: contracts slice, then acceptance tests written independently from the spec, then each slice (in the conductor's session in lean mode, by a fresh implementer per slice in full mode), keeping the build green with one commit per slice and escalating major design deviations. Normally invoked by factory:feature.
argument-hint: "<slug>"
---

# Build loop

Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md`. Load `state.md` (current `slice`, `mode`) and
`state.local.md` (worktree `W`) and `plan.md`. How slices get built depends on the mode (protocol → Modes):

- **lean**: you implement every slice yourself, in this session, so the design, the brain and what earlier
  slices did stay in context. `${CLAUDE_PLUGIN_ROOT}/agents/implementer.md` is your procedure (read it
  once): reuse before writing, stay in the slice's scope, never weaken acceptance tests, minor deviations
  to `implementation-notes.md`, major ones stop the build. Only the acceptance tests come from an agent.
- **full**: this skill orchestrates and agents do the work. Keep your own context lean: read the
  reports, not the diffs.

Emit `phase phase=build status=start`. This runs in the **worktree session** (cwd = `W`).
Give every agent a `description` like `slice 2: write manifests` or `acceptance tests`.

## Sequence

1. **Slice 0 (contracts)**: lean, implement it yourself; full, launch `factory:implementer` in slice mode.
2. **Acceptance tests** (both modes): launch `factory:test-writer` with the paths to the spec, design,
   brain, `W` and the slice-0 sha. Its prompt must not include anything about how the feature will be
   implemented beyond `design.md`: in lean mode, not even what you just learned writing slice 0. If it reports an AC that can't be tested as written, that's a **spec problem**: go back
   to the spec gate with the user.
3. **Extraction slices (E1…), then slices 1…n**, in plan order.
   - **lean**: implement each one yourself: emit `slice id=<id> status=start`, write the code and its unit
     tests, run the slice's "done when" commands until green, commit (`feat(<slug>): <slice name>`, or
     `refactor(<slug>): …` for extraction slices; only the slice's files), and append to
     `implementation-notes.md` what a reviewer or a later reader needs to know. If a slice stays red after
     a real attempt to fix it, stop and show the user the failure.
   - **full**: launch a **new** `factory:implementer` per slice. Pass the paths only. Continuity between
     slices comes from `implementation-notes.md`, not from your conversation.

After each slice (lean: after your commit; full: after the agent finishes, and run `python3 $F status <slug>`
first: never report an agent as running without it, see protocol → "Agent state is read, never remembered"):
- Full mode: verify its claims cheaply: `git -C W log -1 --stat`, and re-run the slice's "done when" commands. If they
  aren't green, **continue the same implementer** with `SendMessage` (its id is `last_implementer` in
  `status`) and the failure output: it already has the slice's context, so this costs far fewer tokens
  than a new agent. Only launch a new implementer if continuing fails (the agent can no longer be
  reached). If it's still red after one retry, escalate to the user.
- Update `plan.md` → expected-failing tracker, and `state.md` (`slice`, log).
- Emit `slice id=<id> status=done sha=<sha>` (and `status=start` before launching it; `failed` /
  `deviation note="..."` when that happens).
- Say one line to the user: `slice 2/5 ✓ <name> — <sha>, AC-2 green`.

## Deviations

On `DEVIATION` (full: the implementer's report; lean: a major deviation you hit yourself): show the user the problem and the options (`AskUserQuestion`,
recommendation first). Then either:
- **Adjust locally**: record the decision in `settled.md` and relaunch the slice with it.
- **Back to design**: tell the conductor to re-enter design. The design and plan are revised, and slices
  already done stay unless the revision invalidates them.

## Done

When every slice is committed and every acceptance test passes, run the full toolchain once
(build, lint, all tests). If it's green, set `phase: review` and invoke `factory:review` in the same turn.
If it's red, fix it (lean: yourself; full: an implementer in fix mode, with a brief built from the failure
output).
