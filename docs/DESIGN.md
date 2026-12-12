# Software Factory — Design

Living record of how the factory works and why. Update it whenever a decision changes.

## Goals

Drive a feature end-to-end — spec → design → plan → build → test → review → learn — on a
codebase with an established architecture, so that every change:

- honors the existing architecture and dependency rules,
- follows the project's conventions and best practices,
- is interface-oriented, reuses existing abstractions, and extracts new ones where reuse pays off,
- avoids duplication,
- and feeds what was learned back into a brain that the next feature reads.

## Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| D1 | Packaged as a Claude Code **plugin** named `factory` (skills are `/factory:<skill>`). | Install once per project, versioned, updated centrally. |
| D2 | **Two brains**: project brain at `<main-checkout>/.factory/` (shared with the team, D36), global brain at `~/.software-factory/` (override with `SOFTWARE_FACTORY_HOME`; personal). | Project knowledge stays with the project; cross-project lessons carry over. |
| D3 | ~~Project brain is private (excluded via `.git/info/exclude`).~~ **Superseded by D36**: the brain is still excluded from the main checkout via `.git/info/exclude` (never `.gitignore`), but it is shared on its own branch. | Teams want to share the brain without committing it to the code branches. |
| D4 | Brain path is resolved from `git rev-parse --git-common-dir` (`scripts/factory.py paths`). | Features are built in their own worktrees, where an ignored `.factory/` does not exist. The brain worktree (D36) sits exactly at that path, so resolution didn't change. |
| D5 | **Gates**: the human approves spec, design and plan. Build → test → review → fix runs autonomously. | Humans decide *what* and *how*; the factory executes. |
| D6 | **Acceptance tests are written by a separate agent from the spec and design interfaces, before implementation**, and that agent never sees the implementation. The implementer adds unit tests. | Tests must encode the spec, not mirror the code. |
| D7 | **Review = fresh-context reviewers + a single arbiter** that dedupes and classifies findings and returns DONE / FIX / ESCALATE: the approver in full mode, the combined reviewer in lean mode (D40). | Independent reads avoid anchoring; a single arbiter avoids endless nitpicking. |
| D8 | Up to **10** review→fix rounds in full mode, **3** in lean mode (D39), before escalating. The approver **escalates early on oscillation** (the same finding reappears after being "fixed" twice). | Lets the loop run on its own while catching fixes that go in circles. |
| D9 | Git: one worktree per feature (plain `git worktree add`, see D28), with one commit per plan slice. The factory never opens a PR on its own (see D34). | Isolation, and a reviewable history. |
| D10 | Spec inputs: free text (interview), GitHub issues (`gh`), existing docs/RFCs (path). | Matches how features arrive. |
| D11 | Stack packs ship with the plugin: Go, Rust, Terraform, TypeScript, Protobuf. | Stack-specific conventions, review checklists and toolchain commands. |
| D13 | Spec format is **adaptive**: lean (problem, goals and non-goals, behavior, Given/When/Then ACs, edge cases) for small and medium features, full PRD for large ones. | Effort scales with risk. |
| D14 | Design = **one recommendation + rejected alternatives**, with a mandatory reuse analysis (reuse/extend/extract/new) and an architecture-compliance table. A fresh-context `architecture-reviewer` critiques it before the gate. | Catches architecture violations before any code exists. |
| D15 | Plan = **slice 0 contracts → extraction slices (no behavior change) → thin vertical slices**, ≤ ~400 lines each, one commit per slice. | The test writer compiles against slice 0; refactors stay separate from features. |
| D16 | Feature branch defaults to the slug; the worktree is created as soon as the slug is agreed (see D28). | |
| D17 | Reviewers are **factory agents by default**, selected per round by `factory.py review-round` (D41, D40): lean runs the combined reviewer; full runs checklist (consistency/duplication, tests, spec) and practices always, architecture and security by size and risk; both add UX for any user-facing surface (CLI, API, UI), UI for frontend diffs, API for contracts and infra for Terraform, Helm, k8s and CI when the diff triggers them. External review skills can be injected on demand (`+code-review:medium` or `project.md → review.extra_skills`) via the experimental `skill-reviewer` adapter. | Self-contained and predictable; skills stay optional. |
| D18 | All reviewers emit one **findings format** (blocking/major/minor + where/rule/evidence/fix): `reference/findings-format.md`. | So the approver can merge, dedupe and verify findings. |
| D19 | Agents pin a model in their frontmatter. **Opus**: approver, implementer, test-writer, and the combined, architecture, security, API and practices reviewers (judgment, and errors that spread downstream). **Sonnet**: checklist, UX, UI and infra reviewers (checklist-driven; infra is raised to Opus per call when the diff touches IAM, policies, network rules or secrets). **Inherit**: skill-reviewer. Spec/design/plan run in the main session, which should start on Opus. Aliases, not versioned IDs, so agents follow the latest model. | Keeps quality where mistakes are costly and saves on high-volume review; independent of the session model. Revisit with rounds-to-DONE and the approver's verified/dismissed counts. |
| D20 | Build deviations: **minor** ones are logged to `implementation-notes.md` and the build continues; **major** ones (contract, placement, reuse, acceptance tests, user-visible behavior) stop the build and go back to the human. | Autonomy for local adjustments; humans own design changes. |
| D21 | Spec compliance is judged **before** reading `design.md`: the checklist and combined reviewers write their AC table from the spec and the code, then open the design (D41). | Judges against what was asked, not what was planned. Weaker than a reviewer that never sees the design, traded for one pass instead of three. |
| D22 | **Preflight** (onboarding only, after `brain init`, skipped in bootstrap mode and when joining a teammate's brain): onboarding analyzes the main checkout, so `factory.py preflight` checks it is on the default branch, clean, and not behind `origin` (after a fetch). It offers a fast-forward when the only problem is being behind; otherwise the user fixes it or explicitly proceeds, which is recorded. The factory never stashes, switches or resets. Features use `factory.py sync` on their worktree instead (D28). | The brain must describe current `main`. |
| D23 | **Worktree handoff**: once the worktree exists the conductor writes `handoff.md` (context not in the artifacts) and continues in a **new Claude session in the worktree**, where every phase then runs. A `SessionStart` hook binds any session started in a feature worktree to its feature, so `/factory:feature` with no argument resumes it there. | Clean context per feature; resumable from the worktree itself. |
| D24 | **Herdr integration** (auto-detected via `HC_TERMINAL_ID` + `herdr-app status`): the worktree opens as an unnamed space in its folder (so Herdr nests it under the repo) running the worktree session, and a live **factory dashboard** mod (`herdr/factory-dashboard`, installed into `~/.config/herdr-app/mods`) opens as a tab in the feature worktree's space, so parallel features each have their own space and dashboard. | Visual picture of the live run without leaving Herdr. |
| D25 | Dashboard data = `events.jsonl` (milestones emitted by skills via `factory.py event`; agent launch/start/stop recorded **automatically by plugin hooks** for factory-bound sessions) + the artifacts (`state.md`, `plan.md`, `review/round-*`). The mod polls `factory.py snapshot` every 2s. Interactive: open artifacts, drill into review rounds (reviewer findings, approver decisions), jump to the session, open agent reports and transcripts. | One source of truth: the files; hooks avoid relying on the model to log agents. |
| D26 | **Protobuf-first APIs**: a `protobuf` stack pack (buf lint/breaking, `google.api.http` REST bindings, protovalidate, AIP-style resource design, pagination/field masks/errors, evolution rules); design gets an **API design** section with real proto; a dedicated `api-reviewer` runs in design critique and in review whenever protos/API code change. | APIs are contracts; they need their own expertise and compat checks. |
| D27 | Dashboard **Graph** view with three switchable layouts: **Flow** (default; one horizontal, scrollable flow with labelled stage bands, following the live end), **Swimlanes** (one row per role, execution order left → right), and **Loop** (the factory as a fixed diagram with run counters and the FIX loop). Built from the same graph model. Nodes are agents and your gates; edges are the hand-offs (findings, draft design, contracts, acceptance tests, notes, diff, fix brief). Fan-outs into a parallel column use one trunk and a bracket. Clicking a node highlights its hand-offs and opens its report; clicking again opens its transcript. The model is computed in `factory.py snapshot` → `graph` from the events, using phase/round context to place each agent. | See who talks to whom, and where the loops are. |
| D28 | **Worktree first, for parallel features.** `factory.py worktree <slug>` creates the worktree as soon as the slug is agreed, on a new branch cut from `origin/<default>` after a fetch (not the main checkout's HEAD, so its branch and dirty state don't matter). Spec, design and plan explore the worktree's code. After the plan gate `factory.py sync` fast-forwards the still-empty branch to the latest `origin/<default>` (when clean and without commits) and flags incoming changes to paths the design touches. Shared brain writes are made collision-safe: slug-prefixed ADR names, re-read before targeted edits in learn. | Several features can be specced, designed and built at once without touching the same files; the main checkout stays free. |
| D29 | **Design diagrams**: `design.md` has a Diagrams section right after the overview with Mermaid diagrams: architecture/placement (layers as subgraphs, new/changed/existing classes), interfaces and implementations (`classDiagram`), and interactions (`sequenceDiagram` for the main happy and failure paths); plus data model, state machine, API surface or infra diagrams when relevant. The architecture reviewer checks that they exist, are valid and agree with the text. | A visual overview makes the rest of the design readable and exposes dependency-rule violations. |
| D30 | **Document preview** in the dashboard (side viewer and "Open in tab", for every artifact, agent report and transcript): Markdown runs via `TextView`, fenced code as read-only syntax-coloured code views (theme ANSI colours; languages the Herdr editor knows, others plain), and ` ```mermaid ` blocks rendered to PNG by `factory.py render-md` (mermaid-cli, cached by content+theme under `~/.config/herdr-app/factory-diagrams/`, shown at 1x with horizontal scroll and "Open full size"). Without `mmdc` the source is shown with the install hint. | Herdr mods can't run a web view, so diagrams are pre-rendered to images. |
| D31 | **No personal tooling required.** Worktrees use plain `git worktree` at `<base>/<repo>-<branch>` (base: `FACTORY_WORKTREE_BASE` → `git config factory.worktreeBase` → the main checkout's parent), and `--path` places or adopts a user-made worktree. Herdr, mermaid-cli and `gh` are optional and detected: without Herdr the user opens the worktree session from a printed command and gets no dashboard. The README lists what each optional tool adds. | The factory should work in any terminal setup; integrations only add convenience. |
| D32 | **Token-aware agent reuse** (full mode; lean builds in the conductor's session, D40). A new implementer per slice stays (fresh context is cheaper than one agent carrying every earlier slice's context on every turn), but a failed slice's retry and a small fix brief **continue the existing implementer** with `SendMessage` instead of starting a new one. Reviewers and the approver are never continued into a later round (lean's combined reviewer is continued once within its round for the verdict). Hooks record `agent_resume`; `status` exposes `last_implementer`. | Saves the start-up reading (brain, design, plan, exemplars) where the context is still valid, without anchoring reviewers. |
| D33 | **Tokens and model per agent.** `factory.py usage` and the dashboard (Agents view, Now card, graph nodes) show each agent's model and input / cache-write / cache-read / output tokens, plus the conductor sessions and the totals, read from the transcripts (deduplicated per message id, cached by file size and mtime). | Measure where tokens go before tuning slicing or models (D19). |
| D34 | **The PR is offered, never opened by default.** The last step of a feature asks whether to open a PR (or a draft). The title is a semantic commit message (`feat(scope): …`). The description follows `reference/pr-template.md`: summary (why and how), a review table (reviewer, model, rounds, what it checked, findings), the approver's final verdict, and an AC → linked test table. Every number comes from the feature's files, but the PR never shows that the factory was used: no factory names, files or phases, and none of the template's instructions. | Keeps the human in charge of what gets published, and gives PR reviewers the factory's evidence in a short form they will actually read. |
| D35 | **Cost and plan limits in the dashboard.** A Cost tab shows a feature's tokens and API-list-price cost by phase (each minute of spend goes to the phase active then, with spend after learn as "After done"), model, token kind, agent type and agent, switchable between $ and tokens. An optional plan-limits row shows the account's current 5-hour and weekly windows across every local Claude Code session, from readings recorded by the factory status line (`scripts/statusline.py`, the only place Claude Code exposes limit percentages). Without that status line the row is hidden. Limits are estimated as usage ÷ reported percentage, since Anthropic publishes no token figures, only multiples of Pro. | Subscription limits, not dollars, are what stop the work. Seeing which projects, agents and phases fill them shows where to cut. |
| D36 | **The brain is shared on an orphan history pushed to a custom ref**, `refs/factory/brain` on `origin` (`git config factory.brainRef`; `refs/heads/<name>` stores it as a branch instead), and checked out locally as a worktree of an orphan `factory` branch (`git config factory.brainBranch`) at `<main-checkout>/.factory/`, kept out of the main checkout by `.git/info/exclude`. It is fetched into `refs/factory-origin/…`, outside `refs/remotes/origin/`, so `git fetch --prune` keeps it. `factory.py brain init`, run first by onboarding, **joins** it when it exists on `origin` (a teammate onboarded), **creates** it as a root commit with an empty tree (git plumbing: any git version, and repositories with no commits), **migrates** a private `.factory/` onto it, or keeps it **private** (a plain excluded directory, never committed or pushed). Shared or private is the user's choice, asked once by onboarding and stored per clone (`git config factory.brain`): `brain init` only joins an existing shared brain on its own, and stops for a decision before creating or publishing one, or when a private brain meets an existing shared one (join: the private one is backed up, its own features imported, the rest merged with the user). Onboarding is the first step on every project; an empty repository gets a **bootstrap mode** that records intent (`<!-- intended -->`) from an interview instead of evidence. The feature conductor joins a shared brain before falling back to onboarding. | Sharing without committing the brain to the code branches or creating another repository: same remote, same credentials, same permissions as the code. A custom ref instead of a remote branch because a pushed branch is noise on GitHub (a "recent pushes, compare & pull request" banner after every sync, the branch list, CI runs, branch rules); hosts ignore custom refs and clones don't fetch them. The cost: the brain can't be browsed on the web and no branch rule protects it (the factory never force-pushes). |
| D37 | **Machine-local state stays in `.factory/` but is never shared.** The brain's committed `.gitignore` (written by `factory.py`) lists `sessions/`, `events.jsonl`, `agents/`, `herdr.json`, `.usage-cache.json` and `*.local.*`. The worktree path moved from `state.md` to `state.local.md` (`factory.py local`), merged on read, so `state.md` holds only team state. Commits unstage local files even if the `.gitignore` was edited. A feature started on another machine is picked up by its branch (`worktree --reuse`, or a session started in a worktree on that branch), which records it locally. | Absolute paths, session ids and dashboard events are per person; keeping them next to the feature avoids a second layout. |
| D38 | **Sync is the factory's job.** `factory.py brain sync` commits (local files excluded), rebases onto the fetched remote brain and pushes, retrying when someone pushed in between, at fixed checkpoints: feature start/resume, gate approvals, learn, done, PR, and the end of onboarding. Offline and no-remote keep the commits for the next checkpoint; a rejected push (permissions, branch rules) is reported once and never forced; a conflict leaves the rebase open for Claude to merge the markdown, asking the user only when both sides contradict. Nothing ever blocks the feature. A lock file in the git common dir serializes parallel sessions on one machine. The last result lives in `sync.local.json`; `status` shows `brain_sync` while commits are unpushed. `brain.sync: auto \| ask \| off` (project.md; `git config factory.brainSync` per person). | No manual pull/push to forget; short windows between syncs and per-feature files keep conflicts rare. |
| D39 | **Two modes per feature: lean (default) and full.** Chosen with `/factory:feature … --lean \| --full`, else project.md → `mode:` (`git config factory.mode` per person). `factory.py mode` records `mode` and the mode's `max_rounds` in `state.md`, logs the change and emits a `mode` event; every event is tagged with the mode it ran in. The plan gate offers to approve in the other mode (recommending full for auth, secrets, infra, public APIs, migrations); a full review can be asked for mid-review or after a lean DONE (takes effect at the next round). Features from before modes run full. Spec, design and plan are identical in both. | Anthropic's guidance and our own token numbers say multi-agent setups pay off when the agents buy independence, not when they split work that needs shared context. Lean keeps the independent agents and drops the rest; full stays for risky work. Tagging events makes the comparison measurable (`factory.py compare`). |
| D40 | **Lean mode.** The conductor implements every slice and every fix in its own session, with `agents/implementer.md` as its procedure, so context carries across slices. The acceptance-test writer stays an isolated agent. Each round runs one fresh-context `combined-reviewer` (spec first, then architecture, consistency, practices and tests, applying the full-mode reviewers' check lists by reference) plus the specialists the diff triggers. The combined reviewer is also the arbiter, using the approver's method: its report ends with the verdict, or, when specialists ran, it is continued once within the round to verify and merge their findings. The hook splits its output into `combined.md` and `verdict.md`. The conductor **cannot dismiss** a finding: it fixes each item or asks the user, recording the answer in `settled.md`. Up to 3 rounds. | Independence matters for tests and review, not for building: fresh implementers per slice re-read everything and lose context at each hand-off. The no-dismissal rule keeps the author from overruling its own reviewer. |
| D41 | **Full mode, scaled.** Consistency, tests and spec compliance are one `checklist-reviewer` (Sonnet), whose spec pass runs before it reads the design. `review-round` sizes the diff (generated files excluded; small ≤ 150 lines and ≤ 8 files, medium ≤ 600, large) and detects risk from paths and added lines: checklist and practices always; architecture for medium/large diffs or new files; security when triggered or large; API, UX, UI, infra when triggered (infra on Opus for IAM, policies, network rules, secrets). From round 2: the previous verdict's re-review scope, plus checklist and practices, plus specialists the fixes trigger. The conductor may add a reviewer the heuristics missed, never drop one. The approver stays. Up to 10 rounds. | Six to nine reviewers per round on a small diff mostly duplicated each other's reading; the approver then spent its time deduping. Scaling by size and risk keeps depth where it pays. |
| D42 | **Shared context pack per round** (both modes). `factory.py review-round` writes `review/round-N/context.md` (ranges, commits, changed files, files referencing the changed files, brain paths, review learnings filtered to the project's stacks, risk triggers), `diff.patch` and `round.json` (the round's head, which sets the next round's range). Every reviewer and the arbiter start from it. | Each reviewer used to rebuild the same picture of the change from scratch; most of a review round's tokens were that duplicated reading. |
| D12 | **The brain is read-only during a feature.** Phases append *candidate* learnings to the feature's `learnings-inbox.md`; the human promotes them in the learn phase. | Keeps one session's quirks out of the brain. |

## Phase flow

Build and review run differently in lean and full mode (D39–D41); the shape is the same.

```
[1 SPEC] → [2 DESIGN] → [3 PLAN] → [4 BUILD LOOP] → [5 REVIEW LOOP] → [6 LEARN]
   gate        gate        gate     per slice:          reviewers ∥         human
                  ▲                 impl → tests        → approver          promotes
                  │                 → green → commit       │                learnings
                  └── design deviation (escalate) ─┘   FIX ─┘ back to build
                                                       ESCALATE → human
```

## Roles and context boundaries

| Role | Runs as | Sees | Does NOT see |
|------|---------|------|--------------|
| Spec / Design / Plan | main session | human, brain, codebase | — |
| Acceptance-test writer | subagent | spec, design (interfaces), brain, test conventions | implementation |
| Implementer | full: subagent, one per slice; lean: the conductor's session | design, its plan slice, brain, `implementation-notes.md`, the tests it must turn green | full: other slices' reasoning |
| Combined reviewer (lean) | one fresh-context subagent per round, also the arbiter | context pack, spec (first), design, diff, brain, checklists, settled decisions, specialists' reports | implementer reasoning |
| Reviewers (full: checklist, practices, architecture, security; both: api, ux, ui, infra when triggered) | parallel subagents with fresh context | context pack, spec, design, diff, brain, their stack checklist, settled decisions | implementer reasoning, other reviewers |
| Approver (full) | subagent | acceptance criteria, all findings, test/lint results, prior rounds' verdicts | — |
| Fixer | full: implementer subagent; lean: the conductor, which may not dismiss items | the verdict's fix brief, design, brain | non-blocking noise |

Re-review rounds review the diff since the previous round: lean runs the combined reviewer again; full
runs the reviewers the approver names, plus checklist and practices; both add specialists the fixes trigger.

## Storage layout

```
<main-checkout>/.factory/              project brain: worktree of the local `factory` branch, shared via origin's refs/factory/brain
  .gitignore                           machine-local files below (never shared)
  sessions/                            [local] Claude session ↔ feature bindings
  sync.local.json                      [local] last brain sync result
  project.md                           stacks, toolchain commands, CI checks, repo map
  architecture.md                      layers, boundaries, dependency rules, extension recipes
  conventions.md                       how code is written here, with exemplar files; legacy to NOT imitate
  abstractions.md                      catalogue of reusable interfaces/components
  learnings.md                         promoted lessons from past features
  decisions/NNNN-*.md                  ADRs
  features/<slug>/
    state.md                           phase, gate status, round, branch (resume point)
    state.local.md                     [local] worktree path on this machine
    events.jsonl  agents/  herdr.json  [local] dashboard events, raw agent reports, Herdr tab ids
    spec.md  design.md  plan.md
    implementation-notes.md            decisions/deviations carried between slices
    review/round-N/context.md          shared context pack (+ diff.patch, round.json)
    review/round-N/<reviewer>.md       raw findings (lean: combined.md + specialists)
    review/round-N/verdict.md          the arbiter's output (approver, or lean's combined reviewer)
    learnings-inbox.md                 candidate learnings

~/.software-factory/                   global brain
  learnings.md                         cross-project lessons, tagged by stack
```

## Components

| Kind | Name | Purpose |
|------|------|---------|
| skill | `onboard` | build/refresh the project brain |
| skill | `feature` | conductor: start/resume a feature, owns state.md, creates the worktree |
| skill | `spec`, `design`, `plan` | the gated phases |
| skill | `build` | slice 0 → test-writer → slices, one commit each |
| skill | `review` | context pack → reviewers → verdict → fix loop (lean ≤ 3 rounds, full ≤ 10) |
| skill | `learn` | promote learnings to the project/global brain |
| agent | `test-writer`, `implementer` | build workers |
| agent | `combined-reviewer` | lean mode: one-pass reviewer and arbiter |
| agent | `checklist-`, `architecture-`, `practices-`, `security-`, `infra-`, `ux-`, `ui-reviewer` | reviewers (checklist = consistency, tests and spec) |
| agent | `api-reviewer` | protobuf/gRPC/REST API design + buf lint/breaking (design and code mode) |
| agent | `skill-reviewer` | adapter for injected skills (experimental) |
| agent | `approver` | full mode: verdict DONE / FIX / ESCALATE |
| ref | `reference/protocol.md`, `reference/findings-format.md` | shared rules |
| ref | `stacks/{go,rust,typescript,terraform,protobuf}.md` | stack packs |
| script | `scripts/factory.py` | paths, preflight, shared brain (init, sync), modes, review rounds (context pack, reviewer selection), events, session binding, hooks, dashboard snapshot, usage/cost/compare, Herdr ops |
| hooks | `hooks/hooks.json` | SessionStart (resume in worktree), Agent/SendMessage Pre/PostToolUse, SubagentStart/Stop → events |
| herdr | `herdr/factory-dashboard/` | live dashboard mod |

Status: v0.1, all drafted, not yet dogfooded.
