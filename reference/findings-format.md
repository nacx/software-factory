# Reviewer findings format

Every reviewer returns exactly this shape, so the approver can merge results.

```
## Reviewer: <name>
## Scope checked
<one or two lines: what was examined, and which commands/tools were run>
## Findings
### <R>-1 [blocking|major|minor] <title>
- Where: <path:line>
- Rule: <brain rule / ADR / learning / AC / checklist item / principle, with its location>
- Evidence: <what you observed, with path:line; for bugs, the concrete failure scenario>
- Fix: <concrete suggestion>
### <R>-2 …
## Learnings candidates
- <a missing or wrong brain rule this review exposed, or "none">
```

`<R>` prefixes: ARCH, CONS, PRAC, SEC, INFRA, API, TEST, SPEC, UX, UI, and `SK-<skill>` for injected skills.
The checklist and combined reviewers cover several dimensions and use each dimension's prefix.

## Severity

| Severity | Meaning | Approver default |
|----------|---------|------------------|
| blocking | Bug; security issue; AC not met; violation of a dependency rule / ADR / confirmed convention; duplicates an existing abstraction | must fix |
| major | Clear inconsistency with established patterns; missing important test; poor UX in a primary flow | fix, unless the approver records a reason |
| minor | Polish, naming, small style | goes in the final report; not fixed in the loop |

## Rules for every reviewer

- Review the change (the diff range in your brief), plus whatever context you need to judge it.
- Verify against the code. If the brain is stale, report that as a learnings candidate.
- Don't re-raise anything in `settled.md`, unless you find a concrete failure its reason doesn't cover. If you do, state that failure.
- No speculative findings. If you're unsure, say what would confirm it and mark it `minor`.
- "No findings" is a valid result. Don't invent findings to look useful.
- Read-only: never modify, commit, stash or push.
- Don't ask for the author's reasoning. You were deliberately not given it.
