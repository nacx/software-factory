#!/usr/bin/env python3
"""Creates a mock factory feature (a fake repo + brain + artifacts + events) for trying the dashboard.

  python3 scripts/demo.py <dir>      → prints the feature dir; then:
  herdr-app do tab.new '{"mod":"factory-dashboard","name":"factory demo","props":{"feature":"<feature dir>","plugin":"<plugin root>"}}'
"""
import json
import random
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

root = Path(sys.argv[1]).resolve()
root.mkdir(parents=True, exist_ok=True)
if not (root / ".git").exists():
    subprocess.run(["git", "init", "-q"], cwd=root)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "init"], cwd=root)
F = root / ".factory/features/gitops-connect"
for d in ("review/round-1", "review/round-2", "review/round-3", "agents"):
    (F / d).mkdir(parents=True, exist_ok=True)
w = lambda p, s: (F / p).write_text(s.lstrip("\n"))

w("state.md", """
---
slug: gitops-connect
title: Connect your own GitOps repo from the CLI
source: free text
size: medium
phase: review
gates: { spec: approved, design: approved, plan: approved }
branch: gitops-connect
base: 4f2a9c1
worktree: /home/dev/src/patch-service-gitops-connect
slice:
review_round: 3
max_rounds: 10
created: 2026-11-28
updated: 2026-11-28
---
## Log
- 2026-11-28 spec: approved (6 ACs)
- 2026-11-28 design: approved (extract gitutil.RepoWriter)
- 2026-11-28 plan: approved (5 slices)
- 2026-11-28 build: all slices green
- 2026-11-28 review: round 1 FIX, round 2 FIX, round 3 running
""")
w("spec.md", """
# Connect your own GitOps repo from the CLI
Source: free text · Size: medium · Format: lean

## Problem
Users who bring their own GitOps repo follow a manual guide with gaps and must hand-edit their files.

## Goals
- `patch gitops connect` detects the repo layout, writes/patches the right files, and prints exact next steps.

## Non-goals
- Pushing to the remote on the user's behalf.

## Acceptance criteria
- **AC-1** Detect layout — Given a Flux repo, When I run connect, Then it reports "flux" with the cluster path.
- **AC-2** Detect layout (Argo) — Given an Argo CD repo, When I run connect, Then it reports "argocd".
- **AC-3** Write manifests — Given a detected layout, When I confirm, Then the manifests are written and a diff is shown.
- **AC-4** Idempotent — Given it already ran, When I run it again, Then nothing changes and it says so.
- **AC-5** Next steps — Then it prints the manual steps that couldn't be automated, with exact commands.
- **AC-6** Non-interactive — Given `--yes`, Then no prompts are shown.
""")
w("design.md", """# Design: Connect your own GitOps repo
Spec: ./spec.md · Exemplar feature: `cmd/cli/agent.go`

## Overview
A new `connect` CLI command detects the layout of the user's GitOps repo, writes the manifests
through an extracted `RepoWriter`, and prints the manual steps it can't do itself.

## Diagrams

Architecture and placement (new in blue, changed dashed):

```mermaid
flowchart LR
  subgraph cli[cmd/cli]
    connect[connect command]:::new
  end
  subgraph internal[internal]
    detector[gitops.Detector]:::new
    writer[gitutil.RepoWriter]:::new
    gitutil[gitutil.Clone]:::existing
  end
  repo[(user's GitOps repo)]
  connect --> detector
  connect --> writer
  detector --> gitutil
  writer --> repo
  gitutil --> repo
  classDef new fill:#2d6cdf,stroke:#2d6cdf,color:#fff
  classDef existing fill:#555,stroke:#777,color:#fff
```

Interfaces and implementations:

```mermaid
classDiagram
  class Detector {
    <<interface>>
    +Detect(ctx, dir) Layout
  }
  class RepoWriter {
    <<interface>>
    +Write(ctx, files) error
  }
  class fluxDetector
  class argoDetector
  class fsWriter
  Detector <|.. fluxDetector
  Detector <|.. argoDetector
  RepoWriter <|.. fsWriter
  ConnectCmd --> Detector
  ConnectCmd --> RepoWriter
```

Main flow:

```mermaid
sequenceDiagram
  actor U as User
  participant C as connect
  participant D as Detector
  participant W as RepoWriter
  U->>C: patch connect --repo ./gitops
  C->>D: Detect(ctx, dir)
  alt layout found
    D-->>C: Layout{Flux, clusters/}
    C->>W: Write(ctx, manifests)
    W-->>C: ok
    C-->>U: files written + next steps
  else unknown layout
    D-->>C: ErrUnknownLayout
    C-->>U: explain and exit 2
  end
```

## Interfaces & contracts

```go
// Detector finds how a GitOps repo is laid out.
type Detector interface {
	Detect(ctx context.Context, dir string) (Layout, error)
}

// RepoWriter writes files into a repo atomically.
type RepoWriter interface {
	Write(ctx context.Context, files []File) error
}

var ErrUnknownLayout = errors.New("unknown gitops layout")
```

```protobuf
message ConnectRequest {
  // Absolute path of the user's GitOps checkout.
  string repo_dir = 1 [(buf.validate.field).string.min_len = 1];
  bool yes = 2;
}
```

## Reuse analysis
| Capability | Choice | Abstraction |
|--|--|--|
| clone/inspect repo | reuse | `internal/gitutil` |
| write files atomically | **extract** | `gitutil.RepoWriter` |
""")
w("plan.md", """
# Plan: Connect your own GitOps repo
## Slice 0 — Contracts
- Goal: command skeleton, Detector/Writer interfaces
## Slice E1 — Extract RepoWriter
- ACs:
## Slice 1 — Detect repo layout
- ACs: AC-1, AC-2
## Slice 2 — Write manifests
- ACs: AC-3, AC-4
## Slice 3 — Next steps and --yes
- ACs: AC-5, AC-6
## Expected-failing tracker
""")
w("settled.md", "- [spec] Never push to the remote — user owns their repo.\n- [design] Flux and Argo only in v1.\n")
w("handoff.md", "# Handoff\nSource: free-text idea. The user prefers terse CLI output. Run the spec phase.\n")
w("implementation-notes.md", "- [slice 1] Detector checks `clusters/` before `apps/` — Flux repos often have both.\n")
w("learnings-inbox.md", "- [review] [project] CLI commands must support --yes — evidence: UX-1 raised in round 1\n")

w("review/round-1/security-reviewer.md", """
## Reviewer: security
## Scope checked
CLI input handling, file writes, token handling.
## Findings
### SEC-1 [blocking] Deploy token written with mode 0644
- Where: cmd/cli/gitops/connect.go:142
- Evidence: os.WriteFile(path, tok, 0o644)
- Fix: 0o600
### SEC-2 [minor] Error message includes absolute home path
""")
w("review/round-1/consistency-reviewer.md", "## Reviewer: consistency\n## Findings\n### CONS-1 [major] Re-implements gitutil.Clone in connect.go\n### CONS-2 [minor] Flag name --repo-url vs --repository elsewhere\n")
w("review/round-1/ux-reviewer.md", "## Reviewer: ux\n## Findings\n### UX-1 [blocking] No --yes flag: command hangs in CI\n### UX-2 [major] Next steps printed before the diff, easy to miss\n")
w("review/round-1/practices-reviewer.md", "## Reviewer: practices\n## Findings\n### PRAC-1 [major] Ignored error from filepath.Walk\n")
w("review/round-1/spec-reviewer.md", "## Reviewer: spec\n| AC | verdict |\n|--|--|\n| AC-6 | not met |\n## Findings\n### SPEC-1 [blocking] AC-6 not met: prompts shown with --yes\n")
w("review/round-1/test-reviewer.md", "## Reviewer: test\n## Findings\nNo findings\n")
w("review/round-1/architecture-reviewer.md", "## Reviewer: architecture\n## Findings\nNo findings\n")
w("review/round-1/checks.md", "| command | exit |\n|--|--|\n| make build | 0 |\n| make lint | 1 |\n| make test | 0 |\n")
w("review/round-1/verdict.md", """
# Round 1 verdict: FIX
Three blocking issues, all verified.
## Fix brief
### FX-1 (from SEC-1) Write the deploy token with 0600
### FX-2 (from UX-1, SPEC-1) Add --yes and skip prompts
### FX-3 (from CONS-1) Use gitutil.Clone
### FX-4 (from PRAC-1) Handle filepath.Walk error
## Deferred
| ID | Severity | Title | Reason |
|----|----|----|----|
| SEC-2 | minor | home path in error | cosmetic |
| CONS-2 | minor | flag name | settled later |
## Rejected
| ID | Reason |
|---|---|
| UX-2 | spec says next steps come last; already the case |
""")
w("review/round-2/ux-reviewer.md", "## Reviewer: ux\n## Findings\n### UX-3 [major] --yes overwrites files without a backup\n")
w("review/round-2/consistency-reviewer.md", "## Reviewer: consistency\n## Findings\nNo findings\n")
w("review/round-2/practices-reviewer.md", "## Reviewer: practices\n## Findings\n### PRAC-2 [minor] Shadowed err\n")
w("review/round-2/security-reviewer.md", "## Reviewer: security\n## Findings\nNo findings\n")
w("review/round-2/checks.md", "| command | exit |\n|--|--|\n| make build | 0 |\n| make lint | 0 |\n| make test | 0 |\n")
w("review/round-2/verdict.md", "# Round 2 verdict: FIX\n## Fix brief\n### FX-1 (from UX-3) Write a .bak before overwriting with --yes\n## Deferred\n| ID | Severity | Title | Reason |\n|--|--|--|--|\n| PRAC-2 | minor | shadowed err | style |\n## Rejected\n| ID | Reason |\n|--|--|\n")
w("review/round-3/practices-reviewer.md", "## Reviewer: practices\n## Findings\nNo findings\n")
w("agents/demo-report.md", "## Reviewer: security\n## Scope checked\nFile writes and token handling.\n## Findings\nNo findings\n")

# Fake transcripts: the same short conversation, then assistant turns carrying token usage spread over
# the agent's run, so the Run, Agents and Cost views have numbers to show.
CONVO = [
    {"type": "user", "message": {"role": "user", "content": "Review the diff 4f2a9c1..HEAD in the worktree for security."}},
    {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Mapping trust boundaries first."},
        {"type": "tool_use", "name": "Grep", "input": {"pattern": "WriteFile", "path": "cmd/cli"}}]}},
    {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "cmd/cli/gitops/connect.go:142: os.WriteFile(path, tok, 0o600)"}]}},
    {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "## Reviewer: security\nNo findings"}]}},
]
MODELS = {"Explore": "claude-haiku-5-5", "factory:implementer": "claude-opus-5-5", "factory:test-writer": "claude-opus-5-5",
          "factory:approver": "claude-opus-5-5", "conductor": "claude-opus-5-5",
          # D19: judgment-heavy reviewers run on Opus; the rest fall through to Sonnet.
          "factory:architecture-reviewer": "claude-opus-5-5", "factory:security-reviewer": "claude-opus-5-5",
          "factory:api-reviewer": "claude-opus-5-5", "factory:practices-reviewer": "claude-opus-5-5"}
rng = random.Random(7)


def fake_transcript(path, start, end, kind, ctx0, turns_per_min):
    model = MODELS.get(kind, "claude-sonnet-5-5")
    lines, ctx = [], ctx0
    for m in range(start, end):
        for k in range(turns_per_min):
            ts = (t0 + timedelta(minutes=m, seconds=k * 60 // turns_per_min)).isoformat(timespec="seconds")
            grow = rng.randint(1500, 6000)
            u = {"input_tokens": rng.randint(2, 40), "cache_creation_input_tokens": grow,
                 "cache_read_input_tokens": ctx, "output_tokens": rng.randint(150, 1800)}
            ctx += grow
            lines.append({"type": "assistant", "timestamp": ts, "uuid": f"{path.stem}-{m}-{k}",
                          "message": {"id": f"msg_{path.stem}_{m}_{k}", "role": "assistant", "model": model,
                                      "content": [{"type": "text", "text": "…"}], "usage": u}})
    path.write_text("\n".join(json.dumps(x) for x in CONVO + lines) + "\n")
    return str(path)


t0 = datetime.now(timezone.utc) - timedelta(minutes=95)
evs, n = [], [0]


def ev(mins, type_, **kw):
    evs.append({"ts": (t0 + timedelta(minutes=mins)).isoformat(timespec="seconds"), "type": type_, **kw})


def agent(start, end, role, typ, report=True, transcript=True):
    n[0] += 1
    aid = f"a{n[0]}"
    ev(start, "agent_launch", tool_use_id=f"tu{n[0]}", role=role, agent_type=typ)
    ev(start, "agent_start", agent_id=aid, agent_type=typ, transcript=str(F / f"agents/{aid}.jsonl"))
    ev(start, "agent_link", tool_use_id=f"tu{n[0]}", agent_id=aid)
    if end is not None:
        ev(end, "agent_stop", agent_id=aid, agent_type=typ,
           report=str(F / "agents/demo-report.md") if report else None,
           transcript=fake_transcript(F / f"agents/{aid}.jsonl", start, end, typ, rng.randint(18000, 30000), 2)
           if transcript else None)
    else:  # still running: usage so far
        fake_transcript(F / f"agents/{aid}.jsonl", start, 95, typ, rng.randint(18000, 30000), 2)


ev(0, "note", text="worktree created")
ev(0, "handoff", to="worktree")
ev(0, "session", session_id="demo", terminal=None, source="startup",
   transcript=fake_transcript(F / "agents/conductor.jsonl", 0, 95, "conductor", 40000, 1))
ev(0, "phase", phase="spec", status="start")
agent(1, 3, "spec: explore touched areas", "Explore")
ev(8, "gate", phase="spec", status="waiting"); ev(12, "gate", phase="spec", status="approved")
ev(12, "phase", phase="design", status="start")
agent(13, 18, "design: placement", "Explore"); agent(13, 20, "design: reuse hunt", "Explore")
agent(21, 24, "design critique: architecture", "factory:architecture-reviewer")
ev(25, "gate", phase="design", status="waiting"); ev(30, "gate", phase="design", status="approved")
ev(30, "phase", phase="plan", status="start")
ev(33, "gate", phase="plan", status="waiting"); ev(35, "gate", phase="plan", status="approved")
ev(36, "note", text="base synced with origin/main")
ev(37, "phase", phase="build", status="start")
for i, (sid, name, a, b) in enumerate([("0", "Contracts", 37, 41), ("E1", "Extract RepoWriter", 47, 52),
                                       ("1", "Detect repo layout", 52, 58), ("2", "Write manifests", 58, 64),
                                       ("3", "Next steps and --yes", 64, 69)]):
    ev(a, "slice", id=sid, status="start", name=name)
    agent(a, b, f"slice {sid}: {name.lower()}", "factory:implementer")
    ev(b, "slice", id=sid, status="done", sha=f"{(i + 7) * 1234567:x}"[:7])
    if sid == "0":
        agent(41, 47, "acceptance tests", "factory:test-writer")
ev(70, "phase", phase="review", status="start")
r1 = ["architecture", "consistency", "practices", "security", "test", "spec", "ux"]
ev(70, "round", n=1, status="start", reviewers=r1)
for r in r1:
    agent(70, 76, f"review r1: {r}", f"factory:{r}-reviewer")
agent(76, 78, "approver r1", "factory:approver"); ev(78, "verdict", n=1, decision="FIX")
agent(78, 83, "fix: review round 1", "factory:implementer")
r2 = ["ux", "consistency", "practices", "security"]
ev(83, "round", n=2, status="start", reviewers=r2)
for r in r2:
    agent(83, 87, f"review r2: {r}", f"factory:{r}-reviewer")
agent(87, 88, "approver r2", "factory:approver"); ev(88, "verdict", n=2, decision="FIX")
agent(88, 91, "fix: review round 2", "factory:implementer")
ev(92, "round", n=3, status="start", reviewers=["ux", "consistency", "practices", "spec"])
agent(92, 94, "review r3: practices", "factory:practices-reviewer")
agent(92, None, "review r3: ux", "factory:ux-reviewer")
agent(92, None, "review r3: consistency", "factory:consistency-reviewer")
agent(92, None, "review r3: spec (full range)", "factory:spec-reviewer")
evs.sort(key=lambda e: e["ts"])
(F / "events.jsonl").write_text("\n".join(json.dumps(e) for e in evs) + "\n")
print(F)
