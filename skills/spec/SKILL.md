---
name: spec
description: Software factory spec phase. Interviews the user and writes spec.md (adaptive lean/full) with testable Given/When/Then acceptance criteria for a factory feature. Normally invoked by factory:feature; can be run directly with a feature slug.
argument-hint: "<slug>"
---

# Spec phase

Goal: a spec precise enough that a separate agent can write acceptance tests from it **without
seeing any code**, and a designer can't misread the scope. Read
`${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` first, and load the brain as the protocol says for `spec`.

## 1. Ingest the source

- GitHub issue: `gh issue view <n> --comments` (pass `--repo` if it's a URL for another repo). Also
  read linked issues/PRs if they're referenced as requirements.
- Doc/RFC: read it in full.
- Free text: the user's description.

If a spec already exists (revision after a back-transition), start from it and the reason in `state.md`.

Emit `phase phase=spec status=start` (see the protocol's Events).

## 2. Ground it in the code (lightly)

Launch one `Explore` subagent (medium), rooted at the feature worktree `W` (`state.local.md` → `worktree`): "Which existing areas does <feature> touch? Is there any
existing behavior that overlaps it or that it changes? Return conclusions and `file:line` evidence."
This is just enough to ask informed questions and catch "this already half exists". Design happens later.

## 3. Size the feature → choose the format

| size | signals | format |
|------|---------|--------|
| small | one component, no new public API, no data model change | **lean** |
| medium | a few components or a new API/UI surface | **lean** |
| large | cross-cutting, data migration, new subsystem, rollout risk, multiple personas | **full** |

Tell the user the size and the format you picked in one line. They can override it. Record the size in `state.md`.

## 4. Interview

Use `AskUserQuestion` in batches of ≤4. Each question gets a recommended option and states what it
changes. Ask about what the source leaves **ambiguous**:
behavior on errors and edge cases, permissions/authz, limits (pagination, sizes, rate),
compatibility/migration, UX states (empty/loading/error) if there is a UI, observability, and
explicit non-goals. Don't ask about implementation; that belongs to design. Stop when every
acceptance criterion can be written unambiguously. Usually 1–3 batches.
Record every answer in `settled.md`.

## 5. Write `FEATURE/spec.md`

```markdown
# <Title>
Source: <link/path> · Size: <size> · Format: lean|full

## Problem
## Goals
## Non-goals
## Behavior
<user/caller-visible behavior; API shapes only when they are part of the requirement>
## Acceptance criteria
- **AC-1** <name>
  Given … When … Then …
- **AC-2** …
## Edge cases & errors
<each one maps to an AC or is explicitly out of scope>
## Open questions
<should be empty at the gate, or each one explicitly deferred with an owner>
<!-- full format only -->
## Users & scenarios
## Rollout & migration
## Observability & success metrics
## Security & privacy considerations
```

Rules for ACs: each is independently testable, observable from outside (API/UI/CLI/state),
numbered stably (never renumber; deprecate with ~~strikethrough~~), and free of implementation details.

## 6. Gate

Follow the protocol's gate (emit `gate phase=spec status=waiting` first). Summary: goals, non-goals, number of ACs, notable decisions. On
**Request changes**, revise and re-gate. On approval, set `gates.spec: approved` and
`phase: design`.
