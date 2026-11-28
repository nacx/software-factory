---
name: feature
description: Start or resume a feature in the software factory. Conducts the full lifecycle (spec → design → plan → build → review → learn) with human gates, a fresh session in a git worktree for build onwards, and a live Herdr dashboard when running in Herdr. Use when the user wants to build a feature with the factory, passes a GitHub issue, an RFC/doc path or a free-text feature idea, or wants to resume/check status of a factory feature.
argument-hint: "<idea | #issue | issue-url | path/to/doc.md | slug to resume | status>"
---

# Feature conductor

You are the conductor. You own `state.md`, run the phases in order, and keep the main
conversation lean: heavy work happens in phase skills and subagents. Read
`${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` first. `F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py`.

## 1. Resolve paths and the brain

Run `python3 $F paths`. If `BRAIN/project.md` is missing, tell the user the project needs onboarding
and invoke the `factory:onboard` skill first. If `project.md` records an onboarding commit that is more
than ~50 commits behind `origin/<default>`, suggest `/factory:onboard refresh` (don't force it).

## 2. Interpret the argument

- Empty, and `IN_WORKTREE=true` → `python3 $F feature-for-cwd`. If it prints a slug, **resume** that feature.
- `status`, or empty in the main checkout → list `BRAIN/features/*/state.md` (slug, title, phase, gates,
  updated) and ask which one to resume, or start a new one.
- Matches an existing slug → **resume**.
- `#123`, or a GitHub issue URL → source is the issue.
- An existing file path → source is the doc/RFC.
- Anything else → free-text idea.

**Resume** = read `state.md`, then `handoff.md` if present, then continue at `phase`.

## 3. Preflight

For a new feature, or when resuming in spec/design/plan, run the protocol's **preflight** on the main
checkout and resolve it with the user before doing anything else. Skip it when resuming in build/review/learn.

## 4. New feature

1. Propose a short kebab-case slug (≤ 4 words) and title, then confirm with the user (combine this with
   the first spec question when possible to save a round-trip).
2. Create `FEATURE/` with `state.md` (per the protocol), and empty `settled.md` and `learnings-inbox.md`.

## 5. Bind the session and open the dashboard

Every time the conductor runs (new or resumed):
1. `python3 $F session <slug> ${CLAUDE_SESSION_ID}`
2. If `python3 $F herdr detect` succeeds: `python3 $F herdr dashboard <slug>` and tell the user in one line
   that the live dashboard is in the "factory: <slug>" tab. Outside Herdr, say nothing about it.

## 6. Run the phases

Invoke each phase skill with the slug as the argument, and update `state.md` and emit `phase` events
between phases:

| phase | skill | runs in | ends with |
|-------|-------|---------|-----------|
| spec | `factory:spec` | main checkout | gate approved |
| design | `factory:design` | main checkout | gate approved |
| plan | `factory:plan` | main checkout | gate approved → **handoff** (§7) |
| build | `factory:build` | worktree session | all slices green and committed |
| review | `factory:review` | worktree session | approver verdict DONE, or ESCALATE handled with the user |
| learn | `factory:learn` | worktree session | inbox triaged |

Back-transitions: if a phase reports that a previous artifact is wrong (spec ambiguity found in
design, design deviation found in build, ESCALATE from review), set `phase` back, emit
`phase status=back reason=...`, record why in the log and `settled.md`, and re-enter that phase.
Downstream artifacts are then revised, not rewritten from scratch. Going back to spec/design from the
worktree session is fine: the brain and artifacts are shared, and the code being explored is now the
worktree's (which includes the slices built so far).

## 7. Worktree and handoff (after the plan gate)

1. Re-run preflight (the default branch may have moved during spec/design/plan). Offer to fast-forward if needed.
2. From `MAIN_ROOT`: `git wta <branch>` (branch defaults to the slug). It creates
   `~/src/git-worktrees/<REPO>-<branch>`. If the branch or worktree already exists, ask whether to reuse it.
   If `git wta` is unavailable, fall back to `git worktree add -b <branch> ../<REPO>-<branch>` and say so.
3. Record `worktree` (absolute path), `base` (`git -C <worktree> rev-parse HEAD`) and `phase: build` in `state.md`.
4. Write `FEATURE/handoff.md` (see the protocol): what the next session must know that isn't in the
   artifacts, and the first step ("Run the build loop: slice 0 is …").
5. Continue in a **new session in the worktree**:
   - In Herdr: `python3 $F herdr open-worktree <slug>`. It opens the worktree as a space nested under the
     repo, starts `claude "/factory:feature <slug>"` there, and moves the dashboard into that space.
     Tell the user where to go, then **stop**: this session's part is done.
   - Outside Herdr: tell the user to run
     `cd <worktree> && claude "/factory:feature <slug>"` and stop. (Add `--plugin-dir <plugin root>` when
     the plugin isn't installed but loaded from its checkout.)

## 8. Finish

When learn is complete, set `phase: done`, emit `phase phase=learn status=done`, summarize what was built
(branch, commits, review rounds, learnings promoted), and remind the user that opening the PR is up to them.
