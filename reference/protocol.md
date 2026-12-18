# Factory protocol (shared by all phases)

Every factory skill and agent follows these rules. Read this file before starting any phase.
`F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py` (run with `python3`).

## Paths

`python3 $F paths` prints `BRAIN`, `GLOBAL`, `MAIN_ROOT`, `WORKTREE_ROOT`, `IN_WORKTREE`, `REPO`.
A feature lives in `FEATURE=$BRAIN/features/<slug>/`. The brain always lives in the **main checkout**
(git-excluded) and is shared by every worktree; `factory.py` finds it from any worktree. It is a worktree
of the orphan `factory` branch (set up by `python3 $F brain init` during onboarding), pushed to `origin`
as the custom ref `refs/factory/brain`, which is how the team shares it without committing it to the code
branches or showing a branch on GitHub, unless the user chose a **private** brain
(`git config factory.brain private`): then it is a plain directory and is never synced.

| Phases | Code is read/written in |
|--------|-------------------------|
| onboard | `MAIN_ROOT` (read-only), which must pass preflight |
| every feature phase (spec → learn) | the feature worktree `W` (`state.local.md` → `worktree`), never `MAIN_ROOT` |

The worktree is created as soon as the slug is agreed, so every feature phase runs in a session inside
`W`. Point every `Explore`/reviewer subagent at `W` explicitly (absolute path) as the code root.

**Parallel features.** Several features can be in flight at once, each in its own worktree and session.
Feature files are per slug, so they never collide. The few shared brain files a feature may write
(`decisions/` at the design gate, the brain files the learn phase promotes into) can be written by
another feature's session at the same time: name ADRs `<slug>-<short-title>.md` (no global numbering),
and re-read a brain file right before editing it, with small targeted edits rather than whole-file rewrites.

## Preflight (main checkout freshness, onboarding only)

Onboarding analyzes the main checkout, so it must be on the default branch, clean, and up to date with
`origin`. Features don't need this: `factory.py worktree` branches from `origin/<target>` after a
fetch, whatever state the main checkout is in. The brain always describes the default branch, even
for features that target another branch.
Run `python3 $F preflight` (it fetches first). Exit 0 means OK. Exit 3 prints the problems as JSON:

- If **only "behind"** is reported and `can_ff` is true, offer to fast-forward (`python3 $F preflight --ff`).
- Otherwise show the problems and ask the user to fix them (stash/commit, switch to the default branch),
  or to explicitly **proceed anyway**. If they proceed, record it in `settled.md` (or in `project.md`
  when onboarding), because the analysis then reflects a non-default state.
- Never stash, switch branches or reset on the user's behalf.

The feature equivalent is `python3 $F sync <slug> [--ff]`, run after the plan gate: it checks whether
the worktree branch is behind `origin/<target>` and fast-forwards it when that's safe (no commits of
its own yet, clean).

**Target branch.** A feature is cut from, synced with, reviewed against and merged into its `target`:
`factory.py worktree --target <t>`, else `git config factory.targetBranch` (a per-clone default, e.g.
in a clone used for an integration branch), else the default branch. It is recorded in `state.md`
when the worktree is created, so a later config change doesn't move a feature in flight. Wherever
the skills say `<target>`, read `state.md`'s `target`, or the default branch when it's empty (features
started before targets existed).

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
mode: lean | full   # set by `python3 $F mode`, never by hand (see Modes)
phase: spec | design | plan | build | review | learn | done
gates: { spec: pending, design: pending, plan: pending }   # pending | approved
branch: <slug>
target: <branch the feature is cut from and its PR targets: the worktree command's `target`>
base: <origin/<target> commit the worktree was created from (updated by sync before build)>
slice: <current slice id or empty>
review_round: 0
max_rounds: <5 in lean, 10 in full: written by `python3 $F mode`>
pr: <PR URL once opened, else empty>
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
---
## Log
- <date> <phase>: <one-line event>
```

Keep the front matter flat (one line per key; `gates` stays an inline map), because the dashboard parses it.
Update `phase`, `updated` and append to `## Log` at every transition.

`state.md` is shared with the team (the brain can live on a shared branch), so it holds nothing
machine-specific. The worktree's absolute path lives in **`FEATURE/state.local.md`**, which is
git-ignored: write it with `python3 $F local <slug> worktree=<abs path>` (`factory.py worktree`
records it for an existing feature by itself). `factory.py` merges both files when it reads the state.
Other machine-local files in the brain, never shared: `sessions/`, `events.jsonl`, `agents/`,
`herdr.json`, `.usage-cache.json` (see the brain's `.gitignore`, written by `python3 $F brain gitignore`).

**A feature started on another machine** (a teammate's) has no `state.local.md` here. Pick it up with
`python3 $F worktree <slug> --reuse --branch <state.md branch>`: it checks out the feature branch
(fetched from `origin`) as a worktree and records it locally. A session started in a worktree on the
feature's branch is also recognised by the branch and recorded.

## Modes (`state.md` → `mode`)

Every feature runs in one of two modes. Spec, design and plan are the same in both (human gates, the
architecture reviewer's design critique); they differ in how build and review spend agents.

| | **lean** (default) | **full** |
|---|---|---|
| Build | the conductor implements every slice **in its own session** (`agents/implementer.md` is its procedure), so context carries from slice to slice | a fresh `factory:implementer` per slice |
| Acceptance tests | isolated `factory:test-writer` | same |
| Reviewers | one fresh-context `factory:combined-reviewer`, plus a specialist (security, API, UX, UI, infra) only when `review-round` triggers it | scaled by diff size and risk (`review-round` → `reviewers`); consistency, tests and spec are one `factory:checklist-reviewer` |
| Verdict | the combined reviewer (it merges the specialists' findings) | `factory:approver` |
| Fixes | the conductor, in its session | an implementer in fix mode |
| Rounds | 5 (`review.lean_max_rounds`) | 10 (`review.max_rounds`) |
| Context pack | yes | yes |

- **Choosing**: `/factory:feature <idea> --lean | --full`, else `python3 $F mode --default` (project.md →
  `mode:`, or `git config factory.mode` for one person; default lean). Old features without `mode:` are full.
- **Switching**: at the plan gate (**Approve in <other mode>**), or when the user asks during review for a
  full review (`/factory:review <slug> --full`, or in words). Always through `python3 $F mode <slug>
  <mode> --reason "..."`: it updates `mode` and `max_rounds`, logs it, and emits a `mode` event. A switch
  during review takes effect at the next round; asked after a lean DONE, it runs one more round in full
  mode before learn.
- **In lean mode the conductor never dismisses a finding.** It wrote the code, so its judgment of a finding
  is exactly the anchored one the independent reviewer exists to avoid. Every item in the fix brief is
  fixed, or, if the conductor believes it is wrong, put to the user with `AskUserQuestion` (with its
  evidence), and the answer is recorded in `settled.md`.
- Every event carries the mode, and `usage`, `cost` and `compare` split tokens and time by mode, so lean
  and full features can be compared on real numbers.

## Events (`FEATURE/events.jsonl`): feed the live dashboard

Emit milestone events with `python3 $F event <slug> <type> k=v ...` (values may be JSON).
Subagent launches and completions, and the time the feature waits on the person (turn ends, prompts,
question dialogs: `turn_end`, `prompt`, `ask`), are recorded **automatically** by the plugin hooks for
sessions bound to the feature, so don't emit those yourself. Always pass a short, specific `description`
to the Agent tool (e.g. `review r2: security`, `slice 3: write manifests`): it's the label the dashboard shows.

| When | Event |
|------|-------|
| a phase starts / ends | `phase phase=<p> status=start\|done\|back reason="..."` |
| you are about to ask for a gate decision | `gate phase=<p> status=waiting` (then `approved` / `changes` once answered) |
| a slice starts / finishes / deviates | `slice id=<id> status=start\|done\|failed\|deviation name="..." sha=<sha> note="..."` |
| a review round starts | `round n=<N> status=start reviewers='["security",...]'` (the `reviewers` list `review-round` printed) |
| lean: the conductor fixes a round's brief | `fix n=<N> status=start\|done sha=<sha>` |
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

Herdr is never required. Everything the factory does works in a plain terminal; Herdr only adds the
nested worktree spaces and the live dashboard. `python3 $F herdr detect` exits 0 when running inside
Herdr. When it does:
- `python3 $F herdr dashboard <slug>` opens (or reuses) the live dashboard tab for the feature in the
  current space, without stealing focus.
- `python3 $F herdr open-worktree <slug>` opens the feature worktree as a Herdr space (nested under the
  repo's space), starts `claude "/factory:feature <slug>"` there, and opens the dashboard in that space.
  One space per feature, so parallel features sit side by side under the repo.

Outside Herdr, skip all of this silently and print the equivalent commands for the user instead.

## Agent state is read, never remembered

The conductor has repeatedly told the user agents were "still running" after they had finished, and
stalled a review round waiting for them. Agent hand-backs arrive as messages that are easy to batch,
skim or lose (especially across a context summary). So:

- **Never say an agent is running, or that you are waiting for one, without first running
  `python3 $F status <slug>`** in this turn. It reads the hook-recorded events and the files on disk,
  lists what is actually running, and prints the `next` action. Quote what it says, not your memory.
- **After every agent hand-back or task notification, run `status` and act on `next` in the same turn.**
  When several hand-backs arrive together, handle all of them before replying.
- If `status` shows nothing running and work is pending, don't wait: do the next step. If a report you
  expected is missing, run `python3 $F collect <slug>` (it re-saves every finished agent's report from
  its transcript) before concluding an agent is still working.
- Hand-backs that arrived before a context summary are not lost: they're in `FEATURE/agents/<id>.md`.
- **Questions about progress** ("is it running?", "anything left?", "why is the dashboard yellow?")
  are answered from `status`, run in that turn, never from memory.

## Never stall between steps

Seen in practice: the conductor finished a phase and ended its turn with "say if you want to start the
next one"; set `phase: learn` without invoking the learn skill (the dashboard sat yellow at "promote
learnings"); and went quiet while slice hand-backs piled up. The rules:

- **A phase transition is one action**: update `state.md`, emit the events, and invoke the next phase's
  skill in the same turn. The only places the conductor hands control to the human are gates,
  approver escalations, deviations, and the questions inside the learn phase, and each is asked with
  `AskUserQuestion`, never left as an open "let me know".
- **End a turn only when** an agent is running (say which, per `status`), or a question to the human is
  open, or the feature is `done`. Otherwise, do the `next` action from `status`.
- The plugin's `Stop` hook enforces this: if the feature has a pending `next` and nothing is running or
  waiting on the human, it blocks the end of the turn once and shows `next`. Do it, or state explicitly
  why control goes to the user.
- When a long agent finishes, tell the user the outcome in a line or two before launching the next one,
  so they are never left without news.


## Continuing an agent instead of launching a new one

(Full mode. In lean mode slices and fixes are done in the conductor's session, so there is no
implementer to continue.) A new agent re-reads the brain, design and plan before doing anything. To retry a failed slice or to
apply a small fix brief, continue the implementer that already holds that context with `SendMessage`
(`status` → `last_implementer` gives its id; the hooks record the continuation, and the dashboard shows
it as running again). Reviewers and the approver are **never** continued into a later round: they need
fresh context. The one exception is within a round: in lean mode, the round's combined reviewer is
continued once to fold the specialists' reports into its verdict (it is still fresh to the code's author).

`python3 $F usage <slug>` prints input/cache/output tokens and the model per agent and for the
conductor sessions (read from the transcripts); the dashboard's Agents view shows the same.

## Brain sync (shared brain)

The brain is shared with the team through `origin`'s `refs/factory/brain` (`BRAIN` is a worktree of the local `factory` branch). Syncing is the
factory's job, never the user's: run `python3 $F brain sync -m "<slug>: <what>"` at these checkpoints:

| When | Message |
|------|---------|
| the conductor starts or resumes a feature (feature §1) | `<slug>: resume` |
| right after a gate is approved (spec, design, plan) | `<slug>: <phase> approved` |
| after the learn phase writes the brain, and when the feature is done | `<slug>: learnings` / `<slug>: done` |
| after onboarding writes the brain | `onboard` / `onboard refresh` |

It commits the brain (never the machine-local files), rebases onto the team's latest brain, and pushes,
retrying when a teammate pushed in between. It is a no-op when the brain isn't shared (`skipped`).
Act on `sync`:

- `ok`, `skipped`: say nothing.
- `pending` with `push: offline` or `no_remote`: say nothing now; the next checkpoint pushes.
- `pending` with `push: awaiting_confirmation` (`brain.sync: ask`): at the gate, ask the user whether to
  push the brain (`unpushed` commits), and run `brain sync --confirmed` if they agree.
- `conflict` (exit 3): a teammate changed the same lines. Resolve it yourself: read each file in `files`,
  keep the intent of both sides (both lessons, both rules; for `state.md`, the newer phase), remove the
  markers, then `brain sync --continue`. Ask the user only when the two sides contradict each other
  (one says "use X", the other "never X"). `brain sync --abort` keeps the local commits unsynced.
  Don't leave a conflict open: other sessions read the brain.
- `failed` with `push: rejected` (exit 3): permissions or branch rules. Never retry with force. Tell the
  user once, with `push_error`, that the brain commits stay local until someone with access pushes the
  brain (`git -C <BRAIN> push origin HEAD:refs/factory/brain`), and continue the feature.

A sync never blocks the feature. `python3 $F status <slug>` shows `brain_sync` while commits are unpushed
or the last sync failed: mention it at the next gate.

The setting is `project.md` → Factory settings → `brain.sync: auto | ask | off` (default `auto`);
`git config factory.brainSync <value>` overrides it for one person.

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
`state.md`, any changes in `settled.md`, emit `gate status=approved|changes`, and on approval run the
brain sync (`brain sync -m "<slug>: <phase> approved"`, see Brain sync).

## Evidence and honesty

- Cite `path:line` for claims about the codebase.
- If the brain contradicts the code, trust the code, flag it, and add an inbox entry.
- Report command results faithfully. "Green" means the project's CI commands pass, as listed in
  `project.md` → Toolchain.
