---
name: build
description: Software factory build loop. Runs the approved plan in the feature worktree: contracts slice, then acceptance tests written independently from the spec, then each slice by a fresh implementer, keeping the build green with one commit per slice and escalating major design deviations. Normally invoked by factory:feature.
argument-hint: "<slug>"
---

# Build loop

Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md`. Load `state.md` (current `slice`) and `state.local.md` (worktree `W`)
and `plan.md`. This skill orchestrates; agents do the work. Keep your own context lean: read the
reports, not the diffs.

Emit `phase phase=build status=start`. This runs in the **worktree session** (cwd = `W`).
Give every agent a `description` like `slice 2: write manifests` or `acceptance tests`.

## Sequence

1. **Slice 0 (contracts)**: launch `factory:implementer` in slice mode for slice 0.
2. **Acceptance tests**: launch `factory:test-writer` with the paths to the spec, design, brain, `W` and the
   slice-0 sha. Its prompt must not include anything about how the feature will be implemented beyond
   `design.md`. If it reports an AC that can't be tested as written, that's a **spec problem**: go back
   to the spec gate with the user.
3. **Extraction slices (E1…), then slices 1…n**, in plan order: launch a **new** `factory:implementer`
   per slice (a fresh context per slice is cheaper than one agent carrying every earlier slice's
   context on every turn). Pass the paths only. Continuity between slices comes from `implementation-notes.md`, not
   from your conversation.

After each agent finishes (run `python3 $F status <slug>` first; never report an agent as running
without it — see protocol → "Agent state is read, never remembered"):
- Verify its claims cheaply: `git -C W log -1 --stat`, and re-run the slice's "done when" commands. If they
  aren't green, **continue the same implementer** with `SendMessage` (its id is `last_implementer` in
  `status`) and the failure output: it already has the slice's context, so this costs far fewer tokens
  than a new agent. Only launch a new implementer if continuing fails (the agent can no longer be
  reached). If it's still red after one retry, escalate to the user.
- Update `plan.md` → expected-failing tracker, and `state.md` (`slice`, log).
- Emit `slice id=<id> status=done sha=<sha>` (and `status=start` before launching it; `failed` /
  `deviation note="..."` when that happens).
- Say one line to the user: `slice 2/5 ✓ <name> — <sha>, AC-2 green`.

## Deviations

On `DEVIATION`: show the user the problem and the implementer's options (`AskUserQuestion`,
recommendation first). Then either:
- **Adjust locally**: record the decision in `settled.md` and relaunch the slice with it.
- **Back to design**: tell the conductor to re-enter design. The design and plan are revised, and slices
  already done stay unless the revision invalidates them.

## Done

When every slice is committed and every acceptance test passes, run the full toolchain once
(build, lint, all tests). If it's green, set `phase: review` and invoke `factory:review` in the same turn. If it's red, fix it via an implementer in fix mode,
with a brief built from the failure output.
