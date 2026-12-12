---
name: onboard
description: Build or refresh the software factory's project brain (.factory/) by analyzing the codebase's architecture, conventions, reusable abstractions and toolchain, then confirming with the user. Use when starting to use the factory on a project, when the brain is missing, or when asked to refresh/re-learn the architecture.
argument-hint: "[refresh] [focus area]"
---

# Onboard a project into the software factory

You are building the **project brain**: the source of truth every later phase (spec, design,
build, review) reads, so that features honor the established architecture. Quality here
determines quality everywhere downstream. **Every claim must be backed by evidence**
(`path/to/file.go:42`), and conventions must name **exemplar files** that are worth imitating.

## 0. Resolve paths

Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/factory.py paths` and keep `BRAIN`, `GLOBAL`,
`MAIN_ROOT`, `EXCLUDE_FILE`. Analyze the code at `MAIN_ROOT`, never in a worktree: the brain describes
the default branch.

**Preflight**: run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/factory.py preflight` and handle the result as
`${CLAUDE_PLUGIN_ROOT}/reference/protocol.md` → Preflight describes (offer a fast-forward when only behind;
otherwise ask the user to fix it or explicitly proceed). The brain must describe the up-to-date default
branch, not a feature branch or local edits.

- If `BRAIN/project.md` exists → **refresh mode**: read the existing brain first, then only
  report and apply *differences*. Never drop human-confirmed content (marked `<!-- confirmed -->`)
  without asking.
- Otherwise → **fresh mode**.

## 1. Make the brain private and create the layout

1. If `EXCLUDE_FILE` doesn't already contain a line `.factory/`, append it. Do **not** touch `.gitignore`.
2. Create `BRAIN/{decisions,features}` and `GLOBAL/` if missing.
   Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/factory.py brain gitignore`: it writes `BRAIN/.gitignore`, which
   keeps machine-local files (sessions, events, `*.local.md`) out of the brain if it is ever shared.
3. If `GLOBAL/learnings.md` doesn't exist, copy `templates/global-learnings.md` from this skill's directory.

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

Show what was written (paths and line counts) and the 3–5 most important rules the factory will
enforce, and suggest `/factory:feature` as the next step.
