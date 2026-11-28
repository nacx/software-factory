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

Inside Herdr the factory opens a live dashboard tab per feature, and opens the feature worktree as a
nested space running the build session. Try the dashboard with mock data:

```
python3 scripts/demo.py /tmp/factory-demo   # prints the feature dir
herdr-app do tab.new '{"mod":"factory-dashboard","name":"factory demo","props":{"feature":"<feature dir>","plugin":"'$PWD'"}}'
```

See [docs/DESIGN.md](docs/DESIGN.md) for the design and decision log.
