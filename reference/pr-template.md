# Pull request description

Used by `factory:feature` (§8) when the user chooses to open a PR. Keep it short: reviewers skip
long descriptions. One line per table row, no prose beyond what each section asks for.

**The PR body is only the content of the fenced template below.** Everything else in this file is
instructions for you, and never goes into the PR. That includes this paragraph and the
"Where each section comes from" table.

**The PR credits the factory once, in the footer, and shows none of its internals.** Don't mention
its phases, skills or agents (`factory:*`), slugs, the brain, or the feature's files (`spec.md`,
`design.md`, `settled.md`, `verdict.md`, `FEATURE/…`). Name reviewers by plain type (Architecture,
Security…), an injected skill by its plain name (e.g. "Code review"), and findings without the factory's IDs.

**Footer**: the credit line, then the Claude Code attribution line. The credit line comes from
`project.md → pr.credit_line`: when it's missing or `default`, use
`🧑‍💻 Designed and developed with the [Software Factory](https://github.com/nacx/software-factory)`; when it's `off`, leave the
line out; any other value is the line to use, verbatim.

## Title

Use a semantic commit message (Conventional Commits): `<type>(<scope>): <summary>`.
- `type`: `feat` for a new capability, `fix` for a bug, or `refactor`, `perf`, `docs`, `test`, `build`, `ci`,
  `chore` when one of those describes the change better. Add `!` after the type or scope when the
  change breaks compatibility (e.g. `feat(api)!: …`).
- `scope`: the main area of the code that changes (a package, module or component), not the
  feature's slug. Leave it out if the change is spread across the code.
- `summary`: imperative, lowercase, no trailing period, ≤ 72 characters in total.

If the project's merged PR titles (`gh pr list --state merged --limit 20`) or its conventions set different
types or scopes, follow those. Example: `feat(delivery): rate-limit webhook deliveries per endpoint`.

## Template

````markdown
## Summary

<2–4 sentences: the problem and why it matters now>

**How:**
- <2–4 bullets: main components touched, the key design decision, anything reused or extracted>

<`Closes #<issue>` when the feature came from a GitHub issue>

## Review

<N> review round(s); <F> findings raised, <X> fixed, <D> deferred, <R> rejected.

| Reviewer | Model | Rounds | What it checked | Findings (fixed / deferred / rejected) |
|---|---|---|---|---|
| <type> | <model> | <rounds it ran in> | <one line: what it checked in this diff> | <x / d / r> |

### Approver verdict: **<DONE | ESCALATE → resolved>** (round <N>, <model>)

> <the approver's 2–3 line rationale>

<details><summary>Deferred items (<D>)</summary>

| Severity | Title | Reason |
|---|---|---|
| <severity> | <title> | <reason> |

</details>

## Acceptance tests

| AC | What it checks |
|---|---|
| [AC-<n>](<link to the test>) | <one line, in plain terms> |

<optional line: edge-case tests, or any AC without an automated test and why>

---
<credit line, unless `pr.credit_line: off`>
🤖 Generated with [Claude Code](https://claude.com/claude-code)
````

## Where each section comes from

| Section | Source |
|---------|--------|
| Summary | `spec.md` (problem, goal, issue link) and `design.md` (approach, reuse/extraction) |
| Review counts and table | `review/summary.md` and each `review/round-N/<reviewer>.md`. **Model**: `python3 $F usage <slug>` (the model each reviewer actually ran on), falling back to the agent's `model:` frontmatter. **What it checked**: condense the reviewer's `## Scope checked` to one line about *this* diff, never the agent's generic description. Injected skills (`SK-<skill>`) get a row too. |
| Approver verdict | the last `review/round-N/verdict.md`: verdict, round, rationale, and its Deferred table. Omit the `<details>` block when nothing was deferred. If the review ended on ESCALATE, write `ESCALATE → resolved` and add one line on what the human decided (from `settled.md`). |
| Acceptance tests | the tests committed by `test(<slug>): acceptance tests …` (find the commit with `git -C W log --grep`). One row per AC in `spec.md`, in AC order. Find each test's line with `grep -n` in the head commit. Link to `https://github.com/<owner>/<repo>/blob/<head-sha>/<path>#L<line>`, pinned to the head SHA so the link survives later edits. "What it checks" is the AC's Then clause in plain words. |

Every number and verdict must come from those files. If a source is missing, say so in that
section instead of making something up.
