# Factory protocol (shared by all phases)

Every factory skill and agent follows these rules. Read this file before starting any phase.
`F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py` (run with `python3`).

## Paths

`python3 $F paths` prints `BRAIN`, `GLOBAL`, `MAIN_ROOT`, `WORKTREE_ROOT`, `IN_WORKTREE`, `REPO`.
A feature lives in `FEATURE=$BRAIN/features/<slug>/`. The brain always lives in the **main checkout**
(git-excluded) and is shared by every worktree; `factory.py` finds it from any worktree.

| Phases | Code is read/written in |
|--------|-------------------------|
| onboard, spec, design, plan | `MAIN_ROOT` (read-only), which must pass preflight |
| build, review, learn | the feature worktree (`state.md` → `worktree`), never `MAIN_ROOT` |

## Preflight (main checkout freshness)

Onboarding, spec, design and plan read the main checkout, and `git wta` branches from its HEAD, so it
must be on the default branch, clean, and up to date with `origin`.
Run `python3 $F preflight` (it fetches first). Exit 0 means OK. Exit 3 prints the problems as JSON:

- If **only "behind"** is reported and `can_ff` is true, offer to fast-forward (`python3 $F preflight --ff`).
- Otherwise show the problems and ask the user to fix them (stash/commit, switch to the default branch),
  or to explicitly **proceed anyway**. If they proceed, record it in `settled.md` (or in `project.md`
  when onboarding), because the analysis then reflects a non-default state.
- Never stash, switch branches or reset on the user's behalf.

Skip preflight when resuming a feature that is already in build/review/learn: those phases use the worktree.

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
base: <default-branch commit the worktree was created from>
worktree: <absolute path or empty>
slice: <current slice id or empty>
review_round: 0
max_rounds: 10
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
---
## Log
- <date> <phase>: <one-line event>
```

Keep the front matter flat (one line per key; `gates` stays an inline map), because the dashboard parses it.
Update `phase`, `updated` and append to `## Log` at every transition.

## Events (`FEATURE/events.jsonl`): feed the live dashboard

Emit milestone events with `python3 $F event <slug> <type> k=v ...` (values may be JSON).
Subagent launches and completions are recorded **automatically** by the plugin hooks for sessions
bound to the feature, so don't emit those yourself. Always pass a short, specific `description`
to the Agent tool (e.g. `review r2: security`, `slice 3: write manifests`): it's the label the dashboard shows.

| When | Event |
|------|-------|
| a phase starts / ends | `phase phase=<p> status=start\|done\|back reason="..."` |
| you are about to ask for a gate decision | `gate phase=<p> status=waiting` (then `approved` / `changes` once answered) |
| a slice starts / finishes / deviates | `slice id=<id> status=start\|done\|failed\|deviation name="..." sha=<sha> note="..."` |
| a review round starts | `round n=<N> status=start reviewers='["security",...]'` |
| the approver decides | `verdict n=<N> decision=DONE\|FIX\|ESCALATE` |
| anything else notable | `note text="..."` |

Event emission is best-effort: never let a failing `event` call stop the phase.

## Sessions, handoff and resuming

- **Bind** the current session to the feature as soon as the slug is known:
  `python3 $F session <slug> ${CLAUDE_SESSION_ID}`. This turns on the hooks that record agent activity.
- **Handoff to the worktree.** After the plan gate, the conductor creates the worktree and writes
  `FEATURE/handoff.md`: the context a fresh session needs that is *not* already in the artifacts,
  i.e. the user's preferences and tone, decisions still in flight, anything surprising seen so far,
  and what to do first. Then it continues in a **new session started in the worktree**.
- **Resuming from a worktree.** A session that starts inside a feature worktree is detected by the
  `SessionStart` hook, which binds it and injects the slug. `/factory:feature` with no arguments inside a
  worktree resumes that feature. Read `handoff.md` before anything else when resuming.

## Herdr integration (optional)

`python3 $F herdr detect` exits 0 when running inside Herdr. When it does:
- `python3 $F herdr dashboard <slug>` opens (or reuses) the live dashboard tab for the feature in the
  current space, without stealing focus.
- `python3 $F herdr open-worktree <slug>` opens the feature worktree as a Herdr space (nested under the
  repo's space), starts `claude "/factory:feature <slug>"` there, and moves the dashboard into that space.

Outside Herdr, skip all of this silently and print the equivalent commands for the user instead.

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

A gate is: emit `gate status=waiting`, present a short summary (≤15 lines) plus the artifact path, then
`AskUserQuestion` with **Approve**, **Request changes** (free text via Other) and, where relevant,
**Back to <previous phase>**. Never advance past a gate without explicit approval. Record approval in
`state.md`, any changes in `settled.md`, and emit `gate status=approved|changes`.

## Evidence and honesty

- Cite `path:line` for claims about the codebase.
- If the brain contradicts the code, trust the code, flag it, and add an inbox entry.
- Report command results faithfully. "Green" means the project's CI commands pass, as listed in
  `project.md` → Toolchain.
