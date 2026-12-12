---
name: plan
description: Software factory plan phase. Turns an approved design into plan.md, made of a contracts slice (interfaces, types, stubs) followed by thin vertical slices, each independently testable and committed separately. Normally invoked by factory:feature.
argument-hint: "<slug>"
---

# Plan phase

Goal: a sequence of slices that a fresh implementer subagent can execute one at a time, each
ending green and committed. Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md`, load the brain for
`plan`, plus `spec.md`, `design.md` (start from its Diagrams) and `settled.md`. Code is in the worktree `W`.

Emit `phase phase=plan status=start`.

## Slicing rules

- **Slice 0: contracts.** Interfaces, types, API schemas (for proto APIs: the `.proto` changes,
  `buf generate`, and handler stubs returning `UNIMPLEMENTED`), stubs that compile and return
  "not implemented", and wiring/registration skeletons. No behavior. After slice 0 the acceptance-test
  writer can compile its tests against these contracts (the tests fail, as they should).
- **Extraction slices come next**, if the design has any **Extract** decisions: create the shared
  abstraction and migrate the existing call sites with **no behavior change** (existing tests must stay
  green). Keeping refactors separate from features keeps reviews honest.
- **Slices 1..n: thin vertical slices.** Each delivers one or more ACs end to end and turns specific
  acceptance tests green. Order them by dependency first, then by risk (riskiest early).
- Target ≤ ~400 changed lines per slice (excluding generated code). Split anything bigger.
- Every slice leaves the build green, including lint. Acceptance tests for not-yet-built ACs may fail
  but must compile. Record them as "expected failing" until their slice is done.

## Write `FEATURE/plan.md`

```markdown
# Plan: <Title>
Branch: <slug> · Worktree: (created at build)

## Slice 0 — Contracts
- Goal:
- Files: create `…`, modify `…`
- Done when: <build + lint commands from project.md> pass

## Slice E1 — Extract <abstraction>   (if any)
- Goal / Files / Existing call sites migrated:
- Done when: existing tests green, no behavior change

## Slice 1 — <name>
- ACs: AC-1, AC-3
- Files: …
- Reuse: <abstractions from design's reuse analysis>
- Unit tests to add: …
- Acceptance tests to turn green: <by AC>
- Done when: <commands>
- Depends on: 0

## Expected-failing tracker
| AC | Turned green in slice |
```

## Gate

Emit `gate phase=plan status=waiting`. Summary: number of slices, the order, any extraction slices, the
riskiest slice, and the feature's **mode** (`state.md` → `mode`) with what it means for build and review
(protocol → Modes). In lean mode, recommend switching to full when the plan touches authentication or
authorization, secrets or crypto, infrastructure, public API contracts, or data migrations, and say why.
Options: **Approve**, **Approve in <the other mode>** (switches the mode for build and review),
**Request changes**, **Back to design** (put **Approve in full mode** first when you recommend it).
On approval, set `gates.plan: approved`; for the mode switch, also run
`python3 $F mode <slug> <mode> --reason "plan gate"` and add it to `settled.md`.
The conductor then syncs the worktree with `origin/<default>` and starts the build in the same session.

Slice headings must keep the exact form `## Slice <id> — <name>` and the `- ACs:` line: the dashboard parses them.
