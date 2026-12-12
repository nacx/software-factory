---
name: learn
description: Software factory learn phase. Triages a feature's learnings inbox and review history with the user, promoting lessons into the project brain (architecture, conventions, abstractions, learnings) or the global cross-project brain. Normally invoked by factory:feature after review; can be run on any finished feature.
argument-hint: "<slug>"
---

# Learn phase

This is the only phase that writes the brain freely, and only with the human's approval. The brain
is what makes the next feature better, so promote lessons that **change future behavior**, and drop
trivia.

Read `${CLAUDE_PLUGIN_ROOT}/reference/protocol.md`. `F=${CLAUDE_PLUGIN_ROOT}/scripts/factory.py`. Inputs: `learnings-inbox.md`, all
`review/round-*/verdict.md` and `review/summary.md`, `settled.md`, `implementation-notes.md`,
`state.md` log, and the current brain files.

Emit `phase phase=learn status=start`.

## 1. Mine the feature

Besides the inbox, look for:
- **Recurring review findings**: the same kind of finding in several rounds, or raised by several
  reviewers. The brain should have prevented them, so a rule is missing.
- **Human corrections** at gates and escalations (`settled.md`): rules that would generalize beyond this feature.
- **New abstractions** created or extracted in this feature, which go into `abstractions.md`.
- **New extension recipes**: if this feature is a clean example of "how to add X", add a recipe that cites its commits.
- **Brain errors**: rules that turned out wrong or stale.
- **Process lessons**: phases that went badly (e.g. many rounds caused by a vague spec).

## 2. Propose

Group the candidates and give each one a target:

| Target | For |
|--------|-----|
| `architecture.md` / `conventions.md` / `abstractions.md` | facts about how this codebase works |
| project `learnings.md` | lessons about building features in this project (tagged by phase) |
| global `learnings.md` | lessons that hold across projects (tagged by stack and phase) |
| plugin feedback | the factory itself misbehaved; write to `GLOBAL/factory-feedback.md` |
| drop | trivia, or too specific to this one feature |

Present them with `AskUserQuestion` (`multiSelect`, ≤4 per question; batch them). Each option names the
lesson, the target, and why. Recommend.

## 3. Write

Other features, and teammates, may be promoting learnings at the same time: first pull the team's
latest with `python3 $F brain sync -m "<slug>: before learn"`, re-read each brain file right before
editing it, and make targeted edits.

Apply the approved items in each file's format. Keep the files under their size budget (~300 lines):
merge with existing entries, and remove anything the new lesson supersedes. Mark human-approved rules
`<!-- confirmed -->`.

## 4. Close

Set `phase: done` and emit `phase phase=learn status=done` (this turns the dashboard's "promote
learnings" step green; `python3 $F status <slug>` must then say the feature is done). Share what was
promoted with `python3 $F brain sync -m "<slug>: learnings"` (protocol → Brain sync; resolve a conflict
before reporting). Then report what was promoted and where, plus the branch, the commits and the review
summary. The conductor then asks whether to open a PR (feature §8). The worktree can be removed once the branch is merged with `git worktree remove <worktree>` (and `git branch -d <branch>`).
