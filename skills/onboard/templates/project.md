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

## Repo map

- `cmd/` — entrypoints
- ...

## Quality bars

- Review dimensions that apply: security, practices, consistency, architecture, <ux, ui if there is a frontend>
- Coverage / testing expectations:
