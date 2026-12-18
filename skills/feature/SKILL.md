---
name: feature
description: Start or resume a feature in the software factory. Creates the feature's git worktree as soon as the slug is agreed and runs the whole lifecycle (spec → design → plan → build → review → learn) in a session there, with human gates and a live Herdr dashboard when running in Herdr, so several features can progress in parallel. Use when the user wants to build a feature with the factory, passes a GitHub issue, an RFC/doc path or a free-text feature idea, or wants to resume/check status of a factory feature.
argument-hint: "<idea | #issue | issue-url | path/to/doc.md | slug to resume | <slug> pr | status> [--lean | --full]"
---

# Feature conductor

You are the conductor. You own `state.md`, run the phases in order, and keep the main
conversation lean: heavy work happens in phase skills and subagents. Read
`${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` first. `F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py`.

## 1. Resolve paths and the brain

Run `python3 $F paths`. If `BRAIN/project.md` is missing, run `python3 $F brain init`: when a teammate
already shares the brain it is checked out in a few seconds (`action: joined`, `project_md: true`), and
you continue. It never creates or publishes a brain on its own (`needs_decision`: onboarding asks). Otherwise tell the user the project needs onboarding (the first step on any project, even
an empty one) and invoke the `factory:onboard` skill first.

When the brain exists, pull the team's latest with `python3 $F brain sync -m "<slug>: resume"` (or
`-m "start"` before the slug is known) and handle its result as protocol → Brain sync describes. If `project.md` records an onboarding commit that is more
than ~50 commits behind `origin/<default>`, suggest `/factory:onboard refresh` (don't force it).

## 2. Interpret the argument

First take out a `--lean` or `--full` flag, if any: it picks the feature's **mode** (protocol → Modes).
Without one, a new feature gets the default from `python3 $F mode --default` (project.md → `mode:`,
default **lean**). On a resumed feature, the flag switches its mode (`python3 $F mode <slug> <mode>
--reason "requested"`), taking effect from the next phase or review round.

- Empty, and `IN_WORKTREE=true` → `python3 $F feature-for-cwd`. If it prints a slug, **resume** that feature.
- `status`, or empty in the main checkout → list `BRAIN/features/*/state.md` (slug, title, mode, phase, gates,
  worktree from `state.local.md` or "not on this machine", updated): several can be in flight at once. Ask which one to resume, or start a new one.
- Matches an existing slug → **resume**.
- `<slug> pr` → run only the PR step of §8 for that feature (it must be in `phase: done`).
- `#123`, or a GitHub issue URL → source is the issue.
- An existing file path → source is the doc/RFC.
- Anything else → free-text idea.

**Resume** = §4 when inside the feature's worktree; from anywhere else, re-open the worktree session (§3 step 5).

## 3. New feature: slug → worktree → hand off

Every feature lives in its own worktree **from the start**, so any number of features can be specced,
designed and built in parallel without touching each other's files or the main checkout. The main
checkout is never read or changed by a feature, so it needs no preflight (only onboarding does).

1. Propose a short kebab-case slug (≤ 4 words) and title, and confirm them with the user. Don't start
   the spec interview yet: it happens in the worktree session.
2. `python3 $F worktree <slug>` (add `--branch <b>` if the user wants another branch name, and
   `--target <t>` if the feature should be cut from and merge into a branch other than the default,
   such as an integration branch). It fetches and runs plain `git worktree add` (no aliases needed) to
   create `<base>/<REPO>-<branch>` on a new branch cut from `origin/<target>`, so the main checkout's
   branch and dirty state don't matter. `<target>` is `--target`, else `git config
   factory.targetBranch`, else the default branch; the output's `target` and `target_source` say
   which. When the target isn't the default branch, tell the user (e.g. "cut from `origin/mobile`; the
   PR will target `mobile`"). An unknown target exits with an error: ask the user to push it or pick
   another.
   `<base>` is `FACTORY_WORKTREE_BASE`, else `git config factory.worktreeBase`, else the main
   checkout's parent directory; the output's `location` says which. Exit 3 means the branch or
   worktree already exists: ask whether to reuse it (`--reuse`) or pick another slug.
   If the user wants the worktree somewhere else, or already made one themselves, pass
   `--path <dir>`: an existing worktree of this repo is adopted as is (its branch is kept).
   Mention it if `fetched` is false (offline: the base is the last fetched state).
3. Create `FEATURE/` with `state.md` (per the protocol: `phase: spec`, `branch`, `target`, `base` from
   the command's output), then record the worktree path locally with `python3 $F local <slug> worktree=<worktree>`
   (it goes to the git-ignored `state.local.md`, never to `state.md`), and create empty `settled.md` and
   `learnings-inbox.md`. Record the mode with `python3 $F mode <slug> <lean|full> --reason "<flag | default>"`
   (it writes `mode:` and the mode's `max_rounds:` to `state.md`). Emit `note text="worktree created"`.
4. Write `FEATURE/handoff.md`: the source (issue/doc/idea verbatim), the mode, and anything the user
   already said about scope, preferences or constraints. First step: "Run the spec phase."
5. Continue in a **new session in the worktree** (don't bind this session to the feature: it stays
   free to start other features):
   - If `python3 $F herdr detect` succeeds (optional integration): `python3 $F herdr open-worktree <slug>`.
     It opens the worktree as a space nested under the repo, starts `claude "/factory:feature <slug>"`
     there, and opens the dashboard in that space.
   - Otherwise (the default): print the command for the user to run in a new terminal:
     `cd <worktree> && claude "/factory:feature <slug>"` (add `--plugin-dir <plugin root>` when the
     plugin isn't installed but loaded from its checkout). A bare `claude` there works too: the
     `SessionStart` hook recognises the feature worktree.

   Tell the user in one line where the feature continues, then **stop**. This session is free to start
   another feature.

If the user runs `/factory:feature <slug>` for an existing feature from the main checkout, don't resume
it there: re-open its worktree session (step 5) instead. If the feature has no worktree on this machine
(it was started by a teammate, so `state.local.md` is missing), first run
`python3 $F worktree <slug> --reuse --branch <branch from state.md>` to check its branch out here.

## 4. Resume in the worktree

When the conductor runs inside the feature's worktree (`IN_WORKTREE=true`, and `feature-for-cwd`
matches the slug), read `state.md`, then `handoff.md`, run `python3 $F status <slug>` (what is really
running, and the next action), then continue at `phase`. `status` → `mode` says how build and review
run; a feature with no `mode:` predates modes and runs **full**.

## 5. Bind the session and open the dashboard

Every time the conductor runs in the worktree session (new or resumed):
1. `python3 $F session <slug> ${CLAUDE_SESSION_ID}`
2. If `python3 $F herdr detect` succeeds: `python3 $F herdr dashboard <slug>` (it reuses an existing
   tab) and tell the user in one line that the live dashboard is in the "factory: <slug>" tab. Outside
   Herdr, say nothing about dashboards: progress is reported in the session, and `/factory:feature status`
   lists every feature's phase.

## 6. Run the phases

Between phases, never end the turn to ask whether to continue: a transition is one action (protocol →
"Never stall between steps"). Before ending any turn, run `python3 $F status <slug>`; end it only when
an agent is running, a question is open with the human, or the feature is done.

Invoke each phase skill with the slug as the argument, and update `state.md` and emit `phase` events
between phases:

All phases run in the worktree session and read/write code only in the worktree `W`.

| phase | skill | ends with |
|-------|-------|-----------|
| spec | `factory:spec` | gate approved |
| design | `factory:design` | gate approved |
| plan | `factory:plan` | gate approved → **sync the base** (§7) |
| build | `factory:build` | all slices green and committed |
| review | `factory:review` | verdict DONE (approver in full mode, the combined reviewer in lean), or ESCALATE handled with the user |
| learn | `factory:learn` | inbox triaged |

Back-transitions: if a phase reports that a previous artifact is wrong (spec ambiguity found in
design, design deviation found in build, ESCALATE from review), set `phase` back, emit
`phase status=back reason=...`, record why in the log and `settled.md`, and re-enter that phase.
Downstream artifacts are then revised, not rewritten from scratch. When going back from build/review, the code
being explored includes the slices built so far.

## 7. Sync the base (after the plan gate, before build)

The branch was cut when the feature started, and `origin/<target>` (the `target` in `state.md`, the
default branch when it's empty) may have moved during spec/design/plan. Nothing is committed on the branch before build, so it can still fast-forward:

1. `python3 $F sync <slug>`. Exit 0: up to date.
2. Exit 3 with `can_ff: true`: run `python3 $F sync <slug> --ff`, record the new `base` in `state.md`,
   and log it. If the incoming commits touch paths the design names (`git diff --stat <old>..<new>`),
   tell the user and ask whether the design still holds before building.
3. Exit 3 with `can_ff: false` (the worktree is dirty or has commits): show it and ask the user. Never
   rebase, reset or stash on their behalf.
4. Exit 3 with `target_missing: true` (e.g. the integration branch was merged and deleted): show the
   `problem` and ask whether to retarget. To retarget, set `target` in `state.md` to the new branch
   (empty for the default), log it, add it to `settled.md`, and run `sync` again.

Then set `phase: build` and continue with the build skill in this same session.

## 8. Finish

When learn is complete, set `phase: done`, emit `phase phase=learn status=done`, and summarize what was built
(branch, commits, review rounds, learnings promoted).

The final step is to **ask** whether to open a PR. Never open one without asking. Use `AskUserQuestion` with these options:
*Open PR*, *Open as draft*, *Show the description first*, *Not now*.

- To open one, write the description from `${CLAUDE_PLUGIN_ROOT}/reference/pr-template.md` to
  `FEATURE/pr.md`. `pr.md` holds **only** the filled template: the source table and the instructions
  around it stay out. Before publishing, check that `pr.md` contains nothing from the source table or the
  instructions, and no `factory`, `.factory`, `spec.md`, `design.md`, `settled.md`, `verdict.md` or slug
  outside the footer's credit line. Fix anything you find, then check again. Then `git -C W push -u origin <branch>` and
  `gh pr create --base <target> --head <branch> --title "<semantic title>" --body-file FEATURE/pr.md`
  (add `--draft` for a draft; `<target>` is `state.md`'s `target`, or the default branch when it's
  empty). Record the PR URL in `state.md` (`pr:`) and the log, run `python3 $F brain sync -m "<slug>: pr"`, and show it.
- *Show the description first*: write `FEATURE/pr.md`, show it, apply the user's edits, then ask again.
- *Not now*: tell the user they can run `/factory:feature <slug> pr` later. That command runs only this step.
