# Software Factory (`factory` plugin)

A Claude Code plugin that drives a feature end-to-end on a codebase with an established architecture:
**spec → design → plan → build → review → learn**, with human gates on spec, design and plan, an
autonomous build/review/fix loop, and a per-project "brain" that accumulates architecture knowledge and
learnings across features.

## Install

```
/plugin marketplace add ~/src/software-factory
/plugin install factory@software-factory
```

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
