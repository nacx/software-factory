---
name: design
description: Software factory design phase. Maps an approved spec onto the project's established architecture and produces design.md with interfaces, a reuse/extraction analysis, a dependency-rule check, alternatives, and a test strategy, critiqued by a fresh-context architecture reviewer before the human gate. Normally invoked by factory:feature.
argument-hint: "<slug>"
---

# Design phase

Goal: a design that **fits the existing architecture as if the original authors wrote it**:
interface-oriented, reusing what exists, extracting abstractions only where reuse is real.
Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md`, then load the brain for `design`, plus
`FEATURE/spec.md` and `FEATURE/settled.md`.

Emit `phase phase=design status=start`. Give every subagent a short `description` (e.g. `design: reuse hunt`).

## 1. Investigate (parallel `Explore` subagents, "very thorough")

1. **Placement**: "For <feature summary + ACs>, which modules/layers must change, following
   `architecture.md`? Which existing feature is the closest analogue to imitate (the exemplar)?
   Map each AC to the components involved. Evidence `file:line`."
2. **Reuse & duplication hunt**: "Find existing code that already does all or part of: <list of
   capabilities the feature needs>. Check `abstractions.md` entries and search the code for similar
   logic, including near-duplicates under other names. For each hit: location, how close it is, and
   whether it can be reused as-is, extended, or should be extracted into a shared abstraction."
3. *(API features: new/changed RPCs, endpoints or `.proto`)* **API baseline**: the closest existing
   services and their conventions (naming, REST paths, pagination, field masks, errors, protovalidate
   rules, versioning), per `${CLAUDE_PLUGIN_ROOT}/stacks/protobuf.md` → Onboarding.
4. *(UI features)* **UI inventory**: existing components, layouts and patterns to reuse for the new screens/states.

## 2. Decide on reuse and extraction

For every capability the feature needs, choose exactly one:

| Choice | When |
|--------|------|
| **Reuse** | An existing abstraction fits as-is. |
| **Extend** | It almost fits. Extend it without breaking existing callers (new method/option/impl). |
| **Extract** | Similar logic already exists in ≥1 place and this feature would add another copy, so extract a shared abstraction and migrate the existing copies **in this feature** (as its own plan slice). |
| **New** | Nothing similar exists. Define it behind an interface if it crosses a layer boundary or has more than one plausible implementation (incl. fakes for tests). |

Don't add speculative abstractions: no interface with a single implementation that doesn't cross a
boundary and isn't needed for testing.

## 3. Write `FEATURE/design.md`

```markdown
# Design: <Title>
Spec: ./spec.md · Exemplar feature: <commit/feature it imitates>

## Overview
<5–10 lines; a small diagram if it helps>
## Components & placement
| Component | Layer/module | New/changed | Responsibility |
## Interfaces & contracts
<real signatures in the project's language (Go interfaces, TS types, Rust traits, TF variables/outputs),
API schemas, events. These become plan slice 0 and the test writer's contract.>
## API design   (when the feature adds/changes an API)
<the actual `.proto` additions: services/RPCs, messages with field numbers, `google.api.http` bindings,
`buf.validate` rules, field behaviors, doc comments; plus a table RPC → HTTP verb/path → error codes →
required permission; compatibility note (`buf breaking` expected clean, or why not). Follow the
Design checklist in `stacks/protobuf.md`.>
## Data model & migrations
## Reuse analysis
| Capability | Choice (reuse/extend/extract/new) | Abstraction & location | Justification |
## Architecture compliance
| Rule (from architecture.md) | How this design honors it |
## AC → component map
| AC | Components | Test level (unit/integration/e2e) |
## Security considerations
## Alternatives considered
### <Alt 1> — rejected because …
### <Alt 2> — rejected because …
## Risks & open points
## Proposed ADRs
<only if the design changes an architectural rule or introduces a new pattern>
```

## 4. Critique before the gate

Launch the `factory:architecture-reviewer` agent in **design mode**, and, if the design has an
**API design** section, `factory:api-reviewer` in design mode in parallel. Give it the paths to the brain,
`spec.md`, `design.md` and `settled.md`, not your reasoning. Fix the blocking findings yourself. For
any finding you disagree with, keep the design but note it under "Risks & open points" so the human
sees the disagreement. Iterate at most twice.

## 5. Gate

Emit `gate phase=design status=waiting`. Summary: placement, interfaces introduced, reuse/extract decisions (highlight every **Extract**,
since it widens the scope), alternatives rejected, and critic findings still open. Options:
**Approve**, **Request changes**, **Back to spec**. On approval, write any proposed ADRs to
`BRAIN/decisions/` (this is the one brain write allowed mid-feature, because the human approved it),
then set `gates.design: approved` and `phase: plan`.
