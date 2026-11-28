# Factory protocol (shared by all phases)

Every factory skill and agent follows these rules. Read this file before starting any phase.
`F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py` (run with `python3`).

## Paths

`python3 $F paths` prints `BRAIN`, `GLOBAL`, `MAIN_ROOT`, `WORKTREE_ROOT`, `IN_WORKTREE`, `REPO`.
A feature lives in `FEATURE=$BRAIN/features/<slug>/`. The brain always lives in the **main checkout**
(git-excluded) and is shared by every worktree; `factory.py` finds it from any worktree.

| Phases | Code is read/written in |
|--------|-------------------------|
| onboard | `MAIN_ROOT` (read-only), which must pass preflight |
| every feature phase (spec → learn) | the feature worktree `W` (`state.md` → `worktree`), never `MAIN_ROOT` |

The worktree is created as soon as the slug is agreed, so every feature phase runs in a session inside
`W`. Point every `Explore`/reviewer subagent at `W` explicitly (absolute path) as the code root.

**Parallel features.** Several features can be in flight at once, each in its own worktree and session.
Feature files are per slug, so they never collide. The few shared brain files a feature may write
(`decisions/` at the design gate, the brain files the learn phase promotes into) can be written by
another feature's session at the same time: name ADRs `<slug>-<short-title>.md` (no global numbering),
and re-read a brain file right before editing it, with small targeted edits rather than whole-file rewrites.

## Preflight (main checkout freshness, onboarding only)

Onboarding analyzes the main checkout, so it must be on the default branch, clean, and up to date with
`origin`. Features don't need this: `factory.py worktree` branches from `origin/<default>` after a
fetch, whatever state the main checkout is in.
Run `python3 $F preflight` (it fetches first). Exit 0 means OK. Exit 3 prints the problems as JSON:

- If **only "behind"** is reported and `can_ff` is true, offer to fast-forward (`python3 $F preflight --ff`).
- Otherwise show the problems and ask the user to fix them (stash/commit, switch to the default branch),
  or to explicitly **proceed anyway**. If they proceed, record it in `settled.md` (or in `project.md`
  when onboarding), because the analysis then reflects a non-default state.
- Never stash, switch branches or reset on the user's behalf.

The feature equivalent is `python3 $F sync <slug> [--ff]`, run after the plan gate: it checks whether
the worktree branch is behind `origin/<default>` and fast-forwards it when that's safe (no commits of
its own yet, clean).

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
base: <origin/<default> commit the worktree was created from (updated by sync before build)>
worktree: <absolute path; set when the feature is created>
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
- **Handoff to the worktree.** As soon as the slug is agreed, the conductor creates the worktree,
  writes `FEATURE/handoff.md` (the source, and anything the user already said that isn't in an
  artifact yet: preferences, constraints, tone, what to do first), and continues in a **new session
  started in the worktree**. Keep `handoff.md` current whenever a session ends mid-feature, so the
  next session (after a crash, a `/clear` or a context reset) can pick up from it.
- **Resuming from a worktree.** A session that starts inside a feature worktree is detected by the
  `SessionStart` hook, which binds it and injects the slug. `/factory:feature` with no arguments inside a
  worktree resumes that feature. Read `handoff.md` before anything else when resuming.

## Herdr integration (optional)

`python3 $F herdr detect` exits 0 when running inside Herdr. When it does:
- `python3 $F herdr dashboard <slug>` opens (or reuses) the live dashboard tab for the feature in the
  current space, without stealing focus.
- `python3 $F herdr open-worktree <slug>` opens the feature worktree as a Herdr space (nested under the
  repo's space), starts `claude "/factory:feature <slug>"` there, and opens the dashboard in that space.
  One space per feature, so parallel features sit side by side under the repo.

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
