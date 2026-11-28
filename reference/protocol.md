# Factory protocol (shared by all phases)

Every factory skill and agent follows these rules. Read this file before starting any phase.

## Paths

`bash ${CLAUDE_PLUGIN_ROOT}/scripts/factory-paths.sh` prints `BRAIN`, `GLOBAL`, `MAIN_ROOT`,
`WORKTREE_ROOT`, `REPO`. A feature lives in `FEATURE=$BRAIN/features/<slug>/`. The brain always lives
in the main checkout. Code changes for a feature always happen in the feature worktree
(`state.md` → `worktree`), never in `MAIN_ROOT`.

## Loading the brain (what each phase reads)

Load only what the phase needs, to keep context lean:

| Phase | project | architecture | conventions | abstractions | learnings (project + global) | decisions/ |
|-------|:-:|:-:|:-:|:-:|:-:|:-:|
| spec | ✓ | skim | – | – | entries tagged `spec` | – |
| design | ✓ | ✓ | ✓ | ✓ | tagged `design` | ✓ |
| plan | ✓ | ✓ | skim | ✓ | tagged `plan` | – |
| test-writer | ✓ | – | testing section | test helpers | tagged `build` | – |
| implementer | ✓ | ✓ | ✓ | ✓ | tagged `build` | – |
| reviewers | ✓ | ✓ | ✓ | ✓ | tagged `review` + their dimension | ✓ |

Filter global learnings to the stacks in `project.md` (plus `any`).

## Feature state (`FEATURE/state.md`)

```yaml
---
slug: <slug>
title: <title>
source: <free text | gh issue URL | doc path>
size: small | medium | large
phase: spec | design | plan | build | review | learn | done
gates: { spec: pending, design: pending, plan: pending }   # pending | approved
branch: <slug>
worktree: <absolute path or empty>
slice: <current slice number or empty>
review_round: 0
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
---
## Log
- <date> <phase>: <one-line event>
```

Update `phase`, `updated` and append to `## Log` at every transition. This file is what makes a
feature resumable from any session.

## Settled decisions (`FEATURE/settled.md`)

Every time the human answers a question or approves a gate with a change, append the decision
(`- [phase] <decision> — <reason>`). Reviewers receive this file and must not re-raise settled
points, unless the implementation contradicts them.

## Learnings inbox (`FEATURE/learnings-inbox.md`)

The brain is **read-only** during a feature. When a phase discovers something worth remembering
(a brain rule that was wrong or missing, a recurring review finding, a human correction), append:

```
- [phase] [project|global] <lesson> — evidence: <what happened>
```

The learn phase lets the human decide what gets promoted.

## Gates

A gate is: present a short summary (≤15 lines) plus the artifact path, then `AskUserQuestion` with
**Approve**, **Request changes** (free text via Other) and, where relevant, **Back to <previous phase>**.
Never advance past a gate without explicit approval. Record approval in `state.md` and any changes
in `settled.md`.

## Evidence and honesty

- Cite `path:line` for claims about the codebase.
- If the brain contradicts the code, trust the code, flag it, and add an inbox entry.
- Report command results faithfully. "Green" means the project's CI commands pass, as listed in
  `project.md` → Toolchain.
