# Project: <name>

- Onboarded: <YYYY-MM-DD> at commit `<sha>` · Last refresh: <YYYY-MM-DD> at `<sha>`
- Purpose: <one or two lines on what the system does>

## Stacks & layout

| Stack | Root(s) | Notes |
|-------|---------|-------|
| Go | `./` (`go.mod`) | |

## Toolchain (what CI runs = definition of green)

| Action | Command | Source |
|--------|---------|--------|
| build | `make build` | `Makefile:12` |
| lint | | |
| format | | |
| unit test | | |
| integration test | | |
| e2e | | |
| codegen | | |
| api lint/breaking | `buf lint` / `buf breaking --against ...` | |

## Repo map

- `cmd/` — entrypoints
- ...

## Quality bars

- Review dimensions that apply: security, practices, consistency, architecture, <ux, ui if there is a frontend>
- Coverage / testing expectations:

## Factory settings

- mode: lean   # lean | full: how features build and review by default (/factory:feature --lean | --full per feature)
- review.max_rounds: 10   # full mode
- review.lean_max_rounds: 5
- review.extra_skills: []   # e.g. ["code-review:medium"]
- pr.credit_line: default   # default | off | <custom line>: footer line crediting the factory in PRs
- brain.sync: auto   # auto | ask | off: push the shared brain at checkpoints (git config factory.brainSync overrides)
