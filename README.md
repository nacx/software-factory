# Software Factory (`factory` plugin)

A Claude Code plugin that drives a feature end-to-end on a codebase with an established architecture:
**spec → design → plan → build → review → learn**, with human gates on spec, design and plan, an
autonomous build/review/fix loop, and a per-project "brain" that accumulates architecture knowledge and
learnings across features.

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
/factory:onboard                 # once per project: learn the architecture → .factory/ (private, git-excluded)
/factory:feature <idea | #123 | path/to/rfc.md>
/factory:feature status          # list / resume features
/factory:onboard refresh         # re-learn after the codebase moved on
```

Inject extra review skills for a round: `/factory:review <slug> +code-review:medium`.

## Herdr

Each feature gets its own git worktree (`~/src/git-worktrees/<repo>-<slug>`, branched from
`origin/<default>`) as soon as its slug is agreed, and every phase runs in a session there, so you can
run several features in parallel. Inside Herdr each feature worktree opens as a space nested under the
repo, with a live dashboard tab. Try the dashboard with mock data:

```
python3 scripts/demo.py /tmp/factory-demo   # prints the feature dir
herdr-app do tab.new '{"mod":"factory-dashboard","name":"factory demo","props":{"feature":"<feature dir>","plugin":"'$PWD'"}}'
```

See [docs/DESIGN.md](docs/DESIGN.md) for the design and decision log.

## License

Copyright 2026 Ignasi Barrera. Licensed under the [Apache License, Version 2.0](LICENSE).
