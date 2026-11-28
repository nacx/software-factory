---
name: feature
description: Start or resume a feature in the software factory. Conducts the full lifecycle (spec → design → plan → build → review → learn) with human gates. Use when the user wants to build a feature with the factory, passes a GitHub issue, an RFC/doc path or a free-text feature idea, or wants to resume/check status of a factory feature.
argument-hint: "<idea | #issue | issue-url | path/to/doc.md | slug to resume | status>"
---

# Feature conductor

You are the conductor. You own `state.md`, run the phases in order, and keep the main
conversation lean: heavy work happens in phase skills and subagents. Read
`${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` first.

## 1. Resolve paths and the brain

Run `bash ${CLAUDE_PLUGIN_ROOT}/scripts/factory-paths.sh`. If `BRAIN/project.md` is missing, tell
the user the project needs onboarding and invoke the `factory:onboard` skill first. If
`project.md` records an onboarding commit that is more than ~50 commits behind `HEAD` in
`MAIN_ROOT`, suggest `/factory:onboard refresh` (don't force it).

## 2. Interpret the argument

- `status` or empty → list `BRAIN/features/*/state.md` (slug, title, phase, gates, updated)
  and ask which one to resume, or start a new one.
- Matches an existing slug → **resume**: read `state.md` and continue at `phase`.
- `#123`, or a GitHub issue URL → source is the issue.
- An existing file path → source is the doc/RFC.
- Anything else → free-text idea.

## 3. New feature

1. Propose a short kebab-case slug (≤ 4 words) and title, then confirm with the user (combine this with
   the first spec question when possible to save a round-trip).
2. Create `FEATURE/` with `state.md` (per the protocol), and empty `settled.md` and `learnings-inbox.md`.

## 4. Run the phases

Invoke each phase skill with the slug as the argument, and update `state.md` between phases:

| phase | skill | ends with |
|-------|-------|-----------|
| spec | `factory:spec` | gate approved |
| design | `factory:design` | gate approved |
| plan | `factory:plan` | gate approved |
| build | `factory:build` | all slices green and committed |
| review | `factory:review` | approver verdict DONE, or ESCALATE handled with the user |
| learn | `factory:learn` | inbox triaged |

Back-transitions: if a phase reports that a previous artifact is wrong (spec ambiguity found in
design, design deviation found in build, ESCALATE from review), set `phase` back, record why in the
log and `settled.md`, and re-enter that phase. Downstream artifacts are then revised, not
rewritten from scratch.

## 5. Worktree (before build)

When the plan gate is approved and `worktree` is empty, run from `MAIN_ROOT`:
`git wta <branch>` (the branch defaults to the slug). It creates
`~/src/git-worktrees/<REPO>-<branch>`. Store the absolute path in `state.md`. If the branch or
worktree already exists, ask the user whether to reuse it. All code work happens there from then on.
If `git wta` is not available, fall back to `git worktree add -b <branch> ../<REPO>-<branch>` and
tell the user.

## 6. Finish

When learn is complete, set `phase: done`, summarize what was built (branch, commits, review
rounds, learnings promoted), and remind the user that opening the PR is up to them.
