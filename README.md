# Software Factory (`factory` plugin)

[![Claude Code plugin](https://img.shields.io/badge/Claude_Code-plugin-D97757)](https://code.claude.com)
[![Herdr dashboard (optional)](https://img.shields.io/badge/Herdr-live_dashboard_(optional)-8957e5)](https://herdr.dev)
![Python 3.9+ (stdlib only)](https://img.shields.io/badge/python-3.9%2B_%C2%B7_stdlib_only-2ea44f?logo=python&logoColor=white)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-8A2F83)](LICENSE)

A Claude Code plugin that drives a feature end-to-end on a codebase with an established architecture:
**spec → design → plan → build → review → learn**, with human gates on spec, design and plan, an
autonomous build/review/fix loop, and a per-project "brain" that accumulates architecture knowledge and
learnings across features.

![The factory's live dashboard: the Loop graph](docs/images/dashboard-loop.png)

## Install

From a terminal (installs for your user, so it works in every project and its feature worktrees):

```
claude plugin marketplace add nacx/software-factory
claude plugin install factory@software-factory
```

Or from inside Claude Code:

```
/plugin marketplace add nacx/software-factory
/plugin install factory@software-factory
```

## Update

```
claude plugin marketplace update software-factory
claude plugin update factory@software-factory
```

Then restart open Claude sessions (including the ones in feature worktrees): a running session keeps the
version it started with. The Herdr dashboard mod is reinstalled automatically when it changes. Your
project brains (`.factory/`) are not touched by updates.

Onboarding asks whether the project brain is shared or private. Shared, it is pushed to the project's own
repository under `refs/factory/brain`: a custom ref, not a branch, so GitHub doesn't list it, suggest pull
requests for it or run CI on it, and plain clones don't download it. Locally it is a worktree of a
`factory` branch at `.factory/`, never committed to the code branches; teammates who onboard join it.
Private, `.factory/` stays on your machine and is never pushed. The factory pulls and pushes the shared
brain at its checkpoints (`brain.sync: auto | ask | off` in `.factory/project.md`). If your Git host
rejects custom refs, set `git config factory.brainRef refs/heads/factory` (the whole team) to store it as
a branch.

## Requirements

Required:

- [Claude Code](https://code.claude.com)
- `git` and `python3` (3.9+; the helper script uses the standard library only)

Optional, each one adds something but nothing breaks without it:

| Tool | What it adds | Without it |
|------|--------------|------------|
| [`gh`](https://cli.github.com) (authenticated) | Start a feature from a GitHub issue (`/factory:feature #123`) | Pass the idea as text or a doc path |
| [Herdr](https://herdr.dev) | Each feature's worktree opens automatically as a space nested under the repo, running its session; a live dashboard tab per feature (phases, agents, review rounds, graph, document preview with rendered diagrams) | You open the feature's session yourself with the printed `cd <worktree> && claude …`; progress is reported in the session and by `/factory:feature status`; no dashboard |
| [mermaid-cli](https://github.com/mermaid-js/mermaid-cli) (`mmdc`) | Mermaid diagrams in `design.md` render as images in the dashboard's document preview, and the design phase checks they render | Diagrams show as source in the dashboard; read them in any Mermaid-aware viewer (GitHub, VS Code, etc.) |
| The factory status line | The dashboard's Cost view shows your plan's 5-hour and weekly limits and what fills them ([setup](#plan-limits-optional)) | The plan-limits row is hidden; costs and tokens per feature still show |
| Your stacks' toolchains (`go`, `cargo`, `npm`, `terraform`, `buf`, …) | Build, tests, lint and `buf breaking` checks | The factory reports which checks couldn't run |

### Installing mermaid-cli

It needs Node.js 18+ and a headless Chrome, which Puppeteer downloads:

```
npm install -g @mermaid-js/mermaid-cli
npx puppeteer browsers install chrome-headless-shell   # only if npm skipped Puppeteer's install script
mmdc --version
```

Recent npm versions don't run install scripts unless allowed, so the browser download can be skipped
(`npm warn install-scripts … puppeteer`). Either run the `npx puppeteer browsers install` line above, or
install with `npm install -g --allow-scripts=puppeteer @mermaid-js/mermaid-cli`. Check it works:

```
printf 'flowchart LR\n  a --> b\n' > /tmp/t.mmd && mmdc -i /tmp/t.mmd -o /tmp/t.png && echo ok
```

The dashboard finds `mmdc` on `PATH` (or `FACTORY_MMDC=/path/to/mmdc`). Rendered diagrams are cached
in `~/.config/herdr-app/factory-diagrams/`.

## Develop

To work on the factory itself, clone it and load it from the checkout instead of the installed copy, so
edits apply on the next session without updating:

```
git clone git@github.com:nacx/software-factory.git
claude --plugin-dir ./software-factory
```

The worktree handoff detects this and passes `--plugin-dir` to the worktree session too.

## Use

```
/factory:onboard                 # first step on any project: set up the brain (.factory/, shared on the `factory`
                                 # branch or private) and learn the architecture; joins a teammate's shared brain
/factory:feature <idea | #123 | path/to/rfc.md>
/factory:feature status          # list / resume features
/factory:onboard refresh         # re-learn after the codebase moved on
```

Inject extra review skills for a round: `/factory:review <slug> +code-review:medium`.

See where the tokens went, per agent and model: `python3 <plugin>/scripts/factory.py usage <slug>` (the
dashboard's Agents view shows the same).

## Lean and full modes

Every feature runs in one of two modes. Spec, design and plan are the same in both; the modes differ in
how many agents build and review the code.

| | **lean** (default) | **full** |
|---|---|---|
| Build | the feature's session implements every slice itself | a fresh implementer agent per slice |
| Acceptance tests | an isolated test-writer agent | same |
| Review | one combined reviewer, plus security / API / UX / UI / infra specialists when the diff calls for them; it also gives the verdict | reviewers scaled by diff size and risk (checklist, practices, architecture, security, specialists) and an approver |
| Rounds | up to 5 | up to 10 |

Both modes give every round's reviewers one shared context pack (the diff, changed files, callers, the
relevant brain), so reviewers don't each re-explore the code.

```
/factory:feature <idea> --full   # or --lean; the default is project.md → mode: (lean)
/factory:review <slug> --full    # switch a lean feature to full review from the next round
```

The plan gate also offers to approve in the other mode, and recommends full when a plan touches
authentication, secrets, infrastructure, public APIs or data migrations. To compare the modes on real
numbers (tokens, cost, rounds, findings fixed, and active time, which leaves out the time the feature
waited on you): `python3 <plugin>/scripts/factory.py compare`.

## Worktrees

Each feature gets its own git worktree, branched from `origin/<target>`, as soon as its slug is agreed,
and every phase runs in a session there, so you can run several features in parallel. The factory
creates it with plain `git worktree add`; no aliases or extra tools. It goes in
`<base>/<repo>-<branch>`, where `<base>` is the first of:

1. `FACTORY_WORKTREE_BASE` (environment variable)
2. `git config factory.worktreeBase` (e.g. `git config --global factory.worktreeBase ~/src/git-worktrees`)
3. the directory containing your main checkout (so `~/src/myrepo` → `~/src/myrepo-<branch>`)

To place a feature's worktree yourself, or use one you already created, tell the factory the path when
it asks for the slug (it runs `factory.py worktree <slug> --path <dir>`, adopting an existing worktree
of the repo as is). When the feature is merged, remove it with `git worktree remove <path>`.

### Target branch

By default a feature is cut from the default branch and its PR targets it. To develop against an
integration branch instead (say `mobile`, collecting a larger effort before it reaches `main`), ask
for it when the feature starts (the factory runs `factory.py worktree <slug> --target mobile`), or
set it once per clone:

```sh
git config factory.targetBranch mobile
```

The target is recorded in the feature's `state.md`, and the sync before build, the review diff and
the PR all use it. The brain keeps describing the default branch, so onboard from a checkout of it.

Then open the feature's session: the factory prints `cd <worktree> && claude "/factory:feature <slug>"`
(in Herdr it does this for you). Any `claude` session started in a feature worktree is recognised and
can resume it with `/factory:feature`.

## Herdr dashboard (optional)

Inside Herdr each feature worktree opens as a space nested under the repo, with a live dashboard tab.
Nothing needs configuring: the factory detects Herdr and installs its dashboard mod itself. Outside Herdr
all of this is skipped.

The **Graph → Loop** view (the screenshot at the top) shows the factory as one diagram, with live
counters and the FIX loop between the approver and the implementer (in lean mode, the combined reviewer's
verdict and the conductor); Flow and Swimlanes show every agent
and hand-off over time.

The **Run** view shows where the feature is in the lifecycle, what is running now and what comes next,
every review round with its verdict and findings, and how long each phase took, split into active time
(the factory working) and your time (answering, approving, away). Click any phase or artifact to read it beside the
run, with Mermaid diagrams rendered and code coloured. See the [dashboard tour](#dashboard-tour) below.

The **Cost** view shows where a feature's tokens and money go: totals, cumulative usage over time, and
splits by phase, model, token kind, agent type and agent, with the peak context each one reached. Switch
it between **$ Cost** (API list prices; on a subscription, read it as API-equivalent value) and
**Tokens**.

### Plan limits (optional)

On a Claude subscription (Pro, Max, Ultra or Team), the Cost view can also show how close you are to your
**5-hour and weekly limits**, and what fills them. Each window leads with the share of the limit this
feature used (its share of the window's usage times the percentage Claude Code reports), next to the
account-wide percentage. Below it, usage in the current window across every local Claude Code session,
split by project, agent type and model, with your estimated limit and the Pro, Max and Ultra levels drawn
as lines.

Claude Code only passes the limit percentages to a [status line](https://code.claude.com/docs/en/statusline)
script, so this needs the factory's status line. It shows `5h 23% (resets 18:40) · week 41% (resets Sat
21:00)` under the prompt and records each reading to `~/.software-factory/limits.jsonl`. Without it the
plan-limits row isn't shown, and everything else works the same.

If you have no status line yet, install it with:

```
python3 ~/.claude/plugins/marketplaces/software-factory/scripts/factory.py limits install
```

That copies the script to `~/.software-factory/statusline.py` (so plugin updates don't break your status
line) and adds this to `~/.claude/settings.json`, which you can also do by hand:

```json
"statusLine": { "type": "command", "command": "python3 ~/.software-factory/statusline.py" }
```

If you already have a status line, the command leaves it alone. Copy the script yourself
(`cp ~/.claude/plugins/marketplaces/software-factory/scripts/statusline.py ~/.software-factory/`) and
feed it the same input from yours with `--record-only`, which records without printing, for example:

```bash
#!/bin/bash
input=$(cat)
echo "$input" | python3 ~/.software-factory/statusline.py --record-only
echo "$input" | your-existing-status-line
```

Readings start with the next response in any session. Anthropic publishes no token figures for plan
limits, only multiples of Pro (Max 5×; Ultra 10× weekly, with no 5-hour limit), so the limits are
estimated: tokens used in a window ÷ the percentage Claude Code reported for it. The estimates settle
after a few windows. The Pro, Max and Ultra lines assume your plan is Max; if it isn't, set it in
`~/.software-factory/limits.json`, for example `{"seat_as": "pro"}` (`pro`, `max` or `ultra`).
Usage on claude.ai or other machines counts toward your limits but isn't in the local transcripts, so
the dashboard can't see it.

Try the dashboard with mock data:

```
python3 scripts/demo.py /tmp/factory-demo   # prints the feature dir
herdr-app do tab.new '{"mod":"factory-dashboard","name":"factory demo","props":{"feature":"<feature dir>","plugin":"'$PWD'"}}'
```

### Dashboard tour

A 30-second walkthrough of the dashboard on the demo feature: the Run view, the design preview, the
three graph layouts, agents and timeline (it predates the Cost view).

https://github.com/user-attachments/assets/46a7504f-9995-435e-a6d8-2bfea6f5586e

## Design

See [docs/DESIGN.md](docs/DESIGN.md) for the design and decision log.

## License

Copyright 2026 Ignasi Barrera. Licensed under the [Apache License, Version 2.0](LICENSE).
