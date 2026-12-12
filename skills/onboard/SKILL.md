---
name: onboard
description: Set up the team's shared project brain (.factory/, pushed to origin as refs/factory/brain; joins it when a teammate already shares one), then build or refresh it by analyzing the codebase's architecture, conventions, reusable abstractions and toolchain, then confirming with the user. Use when starting to use the factory on a project (even an empty repository), when the brain is missing, or when asked to refresh/re-learn the architecture.
argument-hint: "[refresh] [share | private] [focus area]"
---

# Onboard a project into the software factory

You are building the **project brain**: the source of truth every later phase (spec, design,
build, review) reads, so that features honor the established architecture. Quality here
determines quality everywhere downstream. **Every claim must be backed by evidence**
(`path/to/file.go:42`), and conventions must name **exemplar files** that are worth imitating.

## 0. Resolve paths

`F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py`. Run `python3 $F paths` and keep `BRAIN`, `GLOBAL`,
`MAIN_ROOT`. Analyze the code at `MAIN_ROOT`, never in a worktree: the brain describes the default branch.

## 1. Set up the brain: shared or private

The brain is either **shared** with the team, as an orphan history pushed to `origin` under the custom ref
`refs/factory/brain` (not a branch, so the Git host shows no branch, pull-request banner or CI run for it)
and checked out as a worktree of a local `factory` branch at `BRAIN`, or **private**: a plain directory at `BRAIN`
that is never committed or pushed. Either way it is excluded from the main checkout, so it never appears
in the code branches. The choice is per clone (`git config factory.brain shared|private`), asked once.
Onboarding is the first step on every project, even an empty one.

Run `python3 $F brain init` (add `--shared` or `--private` if the user already said which they want, e.g.
`/factory:onboard private`) and act on `action`:

| `action` | Meaning | Next |
|----------|---------|------|
| `joined` | a teammate already shares a brain: it is now checked out at `BRAIN` | if `project_md` is true, tell the user they joined the team's brain and **stop here**, unless they asked for `refresh` or `project.md`'s onboarding commit is more than ~50 commits behind `origin/<default>` (then offer a refresh). Otherwise continue in fresh mode |
| `ready` | already shared and set up | continue (refresh mode if `project.md` exists) |
| `private` | private brain, by the user's choice | continue (refresh mode if `project.md` exists); never sync |
| `created` | the shared branch was created with the `.gitignore` | continue in fresh mode (or bootstrap mode, below) |
| `migrated` | a private `.factory/` was moved onto the new shared branch (worktree paths moved to `state.local.md`) | tell the user it is now shared; continue in refresh mode |
| `replaced` | the private brain was backed up and the team's one joined | merge, as described below |
| `needs_decision` (exit 3, nothing changed) | the user must choose (`decision`) | ask (below), then run `brain init` again with the answer |
| `error` (exit 3) | show `error` and stop | |

**`decision: share_or_private`**: no shared brain exists yet. Ask with `AskUserQuestion`:
- **Share with the team (Recommended)**: `python3 $F brain init --shared`. Creates the brain's history
  and pushes it to `origin` (`refs/factory/brain`), so teammates who onboard join it. If `private_brain` is true, say that the
  existing brain and its features (`local_features`) will be published.
- **Keep it private**: `python3 $F brain init --private`. The brain stays on this machine only; nothing
  is committed or pushed. It can be shared later with `/factory:onboard share` (`brain init --shared`
  migrates it onto the branch).

**`decision: join_or_private`**: a private brain here, and the team already shares one. Ask:
- **Join the team's brain (Recommended)**: `python3 $F brain init --shared`. The private brain is kept as
  a backup, its features that the shared brain doesn't have (`local_features`) are imported and pushed,
  and its machine-local files are restored. Then compare the backup's `project.md`, `architecture.md`,
  `conventions.md`, `abstractions.md`, `learnings.md` and `decisions/` with the shared ones, propose what
  is worth merging (in batches, as in the learn phase), apply what the user approves, and tell them the
  backup path to delete.
- **Keep my private brain**: `python3 $F brain init --private`. The team's brain is ignored on this clone.

`push` in the output says whether the branch reached `origin`: `ok`; `no_remote` (it is pushed once
`origin` exists); `offline` (pushed at the next sync); `rejected` (permissions or branch rules: show
`push_error`, and tell the user the brain stays local until someone with access pushes it; if the host
rejects custom refs, suggest `git config factory.brainRef refs/heads/factory`, which stores it as a branch
and must then be set by the whole team). Never let a push failure stop onboarding.

Tell the user once not to run `git push --all` in this repository: it would also push the local
`factory` branch as a regular branch.

Then:
1. If `GLOBAL/` is missing create it, and if `GLOBAL/learnings.md` doesn't exist, copy
   `templates/global-learnings.md` from this skill's directory.
2. Create `BRAIN/{decisions,features}` if missing.
3. **Preflight** (not in bootstrap mode): run `python3 $F preflight` and handle the result as
   `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` → Preflight describes (offer a fast-forward when only
   behind; otherwise ask the user to fix it or explicitly proceed). The brain must describe the up-to-date
   default branch, not a feature branch or local edits.

Modes:
- `BRAIN/project.md` exists → **refresh mode**: read the existing brain first, then only report and
  apply *differences*. Never drop human-confirmed content (marked `<!-- confirmed -->`) without asking.
- `empty_repo` is true, or the repository has no source code yet → **bootstrap mode** (below).
- Otherwise → **fresh mode**.

### Bootstrap mode (empty or new repository)

There is no code to analyze, so the brain records **intent** and is refreshed once code exists.
Skip §2–§4. Interview the user (`AskUserQuestion`, batches of up to 4, recommending answers): what the
system does, the stacks and their versions, the intended layout and layers with their dependency rules,
the toolchain (build, lint, format, test commands and CI), conventions to adopt (error handling,
logging, testing style, API style), and the quality bars. Read the stack packs in
`${CLAUDE_PLUGIN_ROOT}/stacks/` for the questions worth asking. Then write the brain as in §6, marking
every rule `<!-- intended -->` instead of citing evidence, and `project.md` → `Onboarded: bootstrap
(no code yet)`. In §7, suggest `/factory:onboard refresh` after the first features land.

If the repository has **no commits** at all, feature worktrees have nothing to branch from: ask the user
whether to create an initial commit on the default branch (`git commit --allow-empty -m "Initial
commit"`, pushed if `origin` exists). Never create it without asking.

## 2. Detect stacks and toolchain

Look for `go.mod`, `Cargo.toml`, `*.tf`, `package.json` + `tsconfig.json`, `*.proto` +
`buf.yaml`/`buf.gen.yaml`/`buf.work.yaml` (the API stack), and monorepo layouts
(multiple modules/packages). For each stack, find the **real** commands for build, lint, format,
test (unit / integration / e2e), and code generation. Prefer, in this order:
CI workflows (`.github/workflows/*`) → `Makefile`/`justfile`/`Taskfile` → `package.json` scripts → defaults.
CI defines what "green" means, so record exactly what CI runs.

For each detected stack, read the matching pack in `${CLAUDE_PLUGIN_ROOT}/stacks/<stack>.md`
(if present) for what to look for.

## 3. Analyze the architecture (parallel)

Launch these **in parallel** as `Explore` subagents (thoroughness "very thorough"). Each must
return conclusions with `file:line` evidence and 1–3 **exemplar** files, not file dumps:

1. **Structure & boundaries** — modules/layers, what depends on what, dependency direction rules
   (e.g. `api → service → store`, no `store → api`), entrypoints, how wiring/DI is done,
   public vs internal packages.
2. **Abstractions catalogue** — interfaces, base components, shared utilities, middleware,
   clients, test helpers/fixtures, UI components/design-system pieces, Terraform modules. For each:
   location, purpose, when to use it, known implementations.
3. **Conventions** — error handling, logging, config, context/cancellation, validation,
   naming, package layout, API style (REST/gRPC/GraphQL), persistence patterns, concurrency,
   frontend state/data-fetching/styling, Terraform module/variable/naming conventions.
   If there are protos: package/versioning scheme, REST mapping (`google.api.http`), validation
   (`buf.validate`/protovalidate), pagination/field-mask/error conventions, how generated code is
   produced and consumed (buf generate, plugins, committed or not), breaking-change policy. Read
   `${CLAUDE_PLUGIN_ROOT}/stacks/protobuf.md` for the full list.
4. **Testing** — frameworks, test layout, table-driven style, mocks/fakes strategy, fixtures,
   integration/e2e setup, what a good test here looks like (exemplars).
5. **Extension recipes** — find 2–3 recent, representative features (use `git log --stat` on
   `MAIN_ROOT`) and derive "to add an X, you touch A, B, C in this order". These are the most
   valuable thing in the brain.

Add a focus-area agent if the user passed one in the arguments.

## 4. Find the ambiguities

Code shows what *is*, not what *should be*. Before writing anything, list where the evidence is
**inconsistent** (two error-handling styles, two HTTP clients, old and new UI components...).
For each, figure out which side is newer (git blame/log dates) and which is more prevalent.

## 5. Interview the user

Present a concise summary (stacks, layers, top abstractions, key conventions, extension recipes),
then use `AskUserQuestion` to resolve what the code can't tell you, in batches of up to 4:

- each inconsistency: which pattern is canonical and which is legacy to avoid,
- dependency rules that must never be broken,
- areas that are off-limits or fragile,
- quality bars (coverage expectations, required review dimensions, e.g. whether there is a UI at all).

Recommend an answer for each (newer + prevalent usually wins) and say why.

## 6. Write the brain

Fill the templates in this skill's `templates/` directory into `BRAIN/`:
`project.md`, `architecture.md`, `conventions.md`, `abstractions.md`, `learnings.md`
(keep an existing `learnings.md` as is in refresh mode). Rules:

- Concise and scannable. Later phases load these files into context, so keep **each file under ~300 lines**.
  Link to code; don't paste it.
- Every rule cites evidence or exemplars. Mark user-confirmed rules with `<!-- confirmed -->`.
- Put legacy patterns under "Do NOT imitate" with the canonical replacement.
- Record the onboarding date and the `MAIN_ROOT` HEAD commit in `project.md` so refresh can diff from it.
  If the user chose to proceed despite a preflight problem, record that too.

Record significant architectural facts the user confirmed as ADRs in `BRAIN/decisions/`
(`NNNN-title.md`: context, decision, consequences) only when they are real decisions,
not just observations.

## 7. Report

Share the brain: `python3 $F brain sync -m "onboard"` (`"onboard refresh"` in refresh mode) and handle
the result as `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` → Brain sync describes.

Show what was written (paths and line counts) and the 3–5 most important rules the factory will
enforce, and suggest `/factory:feature` as the next step.
