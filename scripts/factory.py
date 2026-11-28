#!/usr/bin/env python3
"""Software factory helper (stdlib only).

  paths [brain|global|all]             storage locations (brain is shared by all worktrees)
  preflight [--ff]                     main checkout: on default branch, clean, up to date with origin (onboarding)
  worktree <slug> [--branch b] [--reuse]  fetch, then create the feature worktree from origin/<default>
  sync <slug> [--ff]                   is the feature worktree behind origin/<default>? fast-forward if safe
  event <slug> <type> [k=v ...]        append an event to the feature's events.jsonl
  session <slug> <session_id>          bind a Claude session (and its Herdr terminal) to a feature
  feature-for-cwd                      print the slug whose worktree is the current worktree
  hook                                 Claude Code hook entrypoint (JSON on stdin)
  snapshot <slug|feature_dir>          JSON view of a feature for the dashboard
  transcript <jsonl> <out.md>          render a subagent transcript as markdown
  herdr detect | install-mod | dashboard <slug> | open-worktree <slug>
"""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PHASES = ["spec", "design", "plan", "build", "review", "learn"]
ARTIFACTS = {"spec": "spec.md", "design": "design.md", "plan": "plan.md",
             "build": "implementation-notes.md", "review": "review/summary.md", "learn": "learnings-inbox.md"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git(*args, cwd=None, check=False):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


# ---------------------------------------------------------------- paths

def paths(cwd=None):
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd)
    if common.returncode != 0:
        return None
    common = Path(common.stdout.strip())
    main_root = common.parent
    top = git("rev-parse", "--show-toplevel", cwd=cwd).stdout.strip()
    return {
        "BRAIN": str(main_root / ".factory"),
        "GLOBAL": os.environ.get("SOFTWARE_FACTORY_HOME", str(Path.home() / ".software-factory")),
        "MAIN_ROOT": str(main_root),
        "WORKTREE_ROOT": top,
        "IN_WORKTREE": str(Path(top).resolve() != main_root.resolve()).lower(),
        "EXCLUDE_FILE": str(common / "info" / "exclude"),
        "REPO": main_root.name,
    }


def need_paths():
    p = paths()
    if not p:
        sys.exit("error: not inside a git repository")
    return p


def feature_dir(slug_or_dir):
    d = Path(slug_or_dir)
    if d.is_dir() and (d / "state.md").exists():
        return d
    return Path(need_paths()["BRAIN"]) / "features" / slug_or_dir


def cmd_paths(args):
    p = need_paths()
    which = args[0] if args else "all"
    if which == "brain":
        print(p["BRAIN"])
    elif which == "global":
        print(p["GLOBAL"])
    else:
        for k, v in p.items():
            print(f"{k}={v}")


# ---------------------------------------------------------------- preflight

def default_branch(main):
    r = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", cwd=main)
    if r.returncode == 0:
        return r.stdout.strip().split("/", 1)[1]
    for b in ("main", "master"):
        if git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{b}", cwd=main).returncode == 0:
            return b
    return None


def cmd_preflight(args):
    """Checks the MAIN checkout, which onboarding analyzes. Features don't need it: they
    branch from origin/<default> in their own worktree. Exit 0 = ok, 3 = problems (see JSON)."""
    p = need_paths()
    main = p["MAIN_ROOT"]
    out = {"main_root": main, "problems": []}
    has_origin = git("remote", "get-url", "origin", cwd=main).returncode == 0
    out["fetched"] = has_origin and git("fetch", "--quiet", "origin", cwd=main).returncode == 0
    if has_origin and not out["fetched"]:
        out["problems"].append("git fetch origin failed (offline?) — up-to-date check uses the last fetch")
    db = default_branch(main) if has_origin else None
    out["default_branch"] = db
    out["branch"] = git("rev-parse", "--abbrev-ref", "HEAD", cwd=main).stdout.strip()
    dirty = [l for l in git("status", "--porcelain", cwd=main).stdout.splitlines() if l.strip()]
    out["dirty"] = dirty[:20]
    if not db:
        out["problems"].append("could not determine the default branch (no origin/HEAD, main or master)")
    elif out["branch"] != db:
        out["problems"].append(f"main checkout is on '{out['branch']}', not the default branch '{db}'")
    if dirty:
        out["problems"].append(f"main checkout has {len(dirty)} uncommitted change(s)")
    if db:
        r = git("rev-list", "--left-right", "--count", f"HEAD...origin/{db}", cwd=main)
        ahead, behind = (int(x) for x in r.stdout.split()) if r.returncode == 0 else (0, 0)
        out["ahead"], out["behind"] = ahead, behind
        if ahead:
            out["problems"].append(f"main checkout has {ahead} local commit(s) not on origin/{db}")
        if behind:
            out["problems"].append(f"main checkout is {behind} commit(s) behind origin/{db}")
        out["can_ff"] = out["branch"] == db and not dirty and ahead == 0 and behind > 0
        if "--ff" in args and out["can_ff"]:
            r = git("merge", "--ff-only", f"origin/{db}", cwd=main)
            out["fast_forwarded"] = r.returncode == 0
            if r.returncode == 0:
                out["problems"] = [x for x in out["problems"] if "behind" not in x]
                out["behind"] = 0
                out["can_ff"] = False
            else:
                out["ff_error"] = r.stderr.strip()
    out["head"] = git("rev-parse", "--short", "HEAD", cwd=main).stdout.strip()
    out["ok"] = not [x for x in out["problems"] if not x.startswith("git fetch")]
    print(json.dumps(out, indent=2))
    sys.exit(0 if out["ok"] else 3)


# ---------------------------------------------------------------- worktrees

def worktree_base():
    return Path(os.environ.get("FACTORY_WORKTREE_BASE", Path.home() / "src" / "git-worktrees"))


def base_ref(main):
    """origin/<default> after a fetch; the local default branch (or HEAD) without a remote."""
    if git("remote", "get-url", "origin", cwd=main).returncode == 0:
        fetched = git("fetch", "--quiet", "origin", cwd=main).returncode == 0
        db = default_branch(main)
        if db:
            return f"origin/{db}", db, fetched
    for b in ("main", "master"):
        if git("rev-parse", "--verify", "--quiet", f"refs/heads/{b}", cwd=main).returncode == 0:
            return b, b, False
    return "HEAD", None, False


def cmd_worktree(args):
    """Creates the feature worktree as soon as the slug is known, at the `git wta` location
    (<base>/<repo>-<branch>), branched from origin/<default> rather than the main checkout's
    HEAD: features run in parallel and the main checkout can be in any state."""
    p = need_paths()
    main, slug = p["MAIN_ROOT"], args[0]
    branch = args[args.index("--branch") + 1] if "--branch" in args else slug
    wt = worktree_base() / f"{p['REPO']}-{branch}"
    ref, db, fetched = base_ref(main)
    out = {"branch": branch, "worktree": str(wt), "base_ref": ref, "default_branch": db, "fetched": fetched}
    listed = git("worktree", "list", "--porcelain", cwd=main).stdout
    wt_exists = f"worktree {wt}\n" in listed + "\n" or wt.exists()
    br_exists = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=main).returncode == 0
    if wt_exists or br_exists:
        out["exists"] = {"worktree": wt_exists, "branch": br_exists}
        if "--reuse" not in args:
            print(json.dumps(out, indent=2))
            sys.exit(3)
        if not wt_exists:
            r = git("worktree", "add", str(wt), branch, cwd=main)
            if r.returncode != 0:
                sys.exit(f"error: git worktree add: {r.stderr.strip()}")
        out["reused"] = True
    else:
        wt.parent.mkdir(parents=True, exist_ok=True)
        r = git("worktree", "add", "--no-track", "-b", branch, str(wt), ref, cwd=main)
        if r.returncode != 0:
            sys.exit(f"error: git worktree add: {r.stderr.strip()}")
    out["base"] = git("rev-parse", "HEAD", cwd=str(wt)).stdout.strip()
    print(json.dumps(out, indent=2))


def cmd_sync(args):
    """Before build: the worktree branch was cut when the feature started and origin may have
    moved during spec/design/plan. Fast-forwards only when the branch has no commits of its own
    and the worktree is clean. Exit 0 = up to date (or fast-forwarded), 3 = behind (see JSON)."""
    fdir = feature_dir(args[0])
    wt = read_state(fdir).get("worktree")
    if not wt or not Path(wt).is_dir():
        sys.exit("error: state.md has no existing worktree")
    ref, _db, fetched = base_ref(wt)
    r = git("rev-list", "--left-right", "--count", f"HEAD...{ref}", cwd=wt)
    ahead, behind = (int(x) for x in r.stdout.split()) if r.returncode == 0 else (0, 0)
    dirty = [l for l in git("status", "--porcelain", cwd=wt).stdout.splitlines() if l.strip()]
    out = {"worktree": wt, "base_ref": ref, "fetched": fetched, "ahead": ahead, "behind": behind,
           "dirty": len(dirty), "can_ff": behind > 0 and ahead == 0 and not dirty}
    if "--ff" in args and out["can_ff"]:
        m = git("merge", "--ff-only", ref, cwd=wt)
        out["fast_forwarded"] = m.returncode == 0
        if m.returncode == 0:
            out["behind"] = 0
            out["base"] = git("rev-parse", "HEAD", cwd=wt).stdout.strip()
        else:
            out["ff_error"] = m.stderr.strip()
    print(json.dumps(out, indent=2))
    sys.exit(0 if out["behind"] == 0 else 3)


# ---------------------------------------------------------------- events

def parse_value(v):
    try:
        return json.loads(v)
    except (ValueError, TypeError):
        return v


def emit(fdir, etype, **fields):
    fdir = Path(fdir)
    if not fdir.is_dir():
        return
    rec = {"ts": now(), "type": etype, **{k: v for k, v in fields.items() if v is not None}}
    with open(fdir / "events.jsonl", "a") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")


def cmd_event(args):
    if len(args) < 2:
        sys.exit("usage: event <slug> <type> [k=v ...]")
    fdir = feature_dir(args[0])
    if not fdir.is_dir():
        sys.exit(f"error: no feature at {fdir}")
    fields = {}
    for kv in args[2:]:
        k, _, v = kv.partition("=")
        fields[k] = parse_value(v)
    emit(fdir, args[1], **fields)


def bind_session(brain, slug, sid, cwd):
    sdir = Path(brain) / "sessions"
    sdir.mkdir(parents=True, exist_ok=True)
    rec = {"slug": slug, "session_id": sid, "terminal": os.environ.get("HC_TERMINAL_ID"),
           "cwd": cwd, "ts": now()}
    (sdir / f"{sid}.json").write_text(json.dumps(rec))
    emit(Path(brain) / "features" / slug, "session", session_id=sid, terminal=rec["terminal"], cwd=cwd)


def cmd_session(args):
    if len(args) < 2 or not args[1] or "CLAUDE_SESSION_ID" in args[1]:
        sys.exit("usage: session <slug> <session_id>")
    p = need_paths()
    bind_session(p["BRAIN"], args[0], args[1], os.getcwd())


def read_state(fdir):
    """Parses the YAML-ish front matter of state.md (flat keys + one-line inline maps)."""
    st = {}
    try:
        text = (Path(fdir) / "state.md").read_text()
    except OSError:
        return st
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    for line in (m.group(1) if m else "").splitlines():
        k, sep, v = line.partition(":")
        if not sep or line.startswith(" "):
            continue
        v = v.split(" #")[0].strip()
        if v.startswith("{") and v.endswith("}"):
            st[k.strip()] = {a.strip(): b.strip() for a, _, b in
                             (x.partition(":") for x in v[1:-1].split(",")) if a.strip()}
        else:
            st[k.strip()] = v
    return st


def feature_for_worktree(brain, top):
    top = os.path.realpath(top)
    for sf in sorted(Path(brain, "features").glob("*/state.md")):
        wt = read_state(sf.parent).get("worktree")
        if wt and os.path.realpath(wt) == top:
            return sf.parent.name
    return None


def cmd_feature_for_cwd(_args):
    p = need_paths()
    slug = feature_for_worktree(p["BRAIN"], p["WORKTREE_ROOT"])
    if slug:
        print(slug)
    else:
        sys.exit(1)


# ---------------------------------------------------------------- hooks

def cmd_hook(_args):
    try:
        data = json.load(sys.stdin)
        _hook(data)
    except Exception as e:  # never break the session
        print(f"factory hook: {e}", file=sys.stderr)
    sys.exit(0)


def _hook(data):
    ev = data.get("hook_event_name")
    sid = data.get("session_id") or ""
    cwd = data.get("cwd") or os.getcwd()
    p = paths(cwd)
    if not p or not Path(p["BRAIN"]).is_dir():
        return
    brain = Path(p["BRAIN"])
    sess = brain / "sessions" / f"{sid}.json"
    slug = json.loads(sess.read_text()).get("slug") if sess.exists() else None

    if ev == "SessionStart":
        if not slug:
            slug = feature_for_worktree(brain, p["WORKTREE_ROOT"])
            if not slug:
                return
            bind_session(brain, slug, sid, cwd)
        else:
            emit(brain / "features" / slug, "session", session_id=sid,
                 terminal=os.environ.get("HC_TERMINAL_ID"), cwd=cwd, source=data.get("source"))
        st = read_state(brain / "features" / slug)
        ctx = (f"This session is bound to software-factory feature '{slug}' "
               f"(\"{st.get('title', '')}\", phase: {st.get('phase', '?')}). Its artifacts are in "
               f"{brain}/features/{slug}/ (handoff.md has the context transferred from earlier sessions). "
               f"To continue it, run /factory:feature {slug}.")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}))
        return

    if not slug:
        return
    fdir = brain / "features" / slug
    ti = data.get("tool_input") or {}
    if ev == "PreToolUse":
        emit(fdir, "agent_launch", tool_use_id=data.get("tool_use_id"), role=ti.get("description"),
             agent_type=ti.get("subagent_type") or "general-purpose",
             background=ti.get("run_in_background"))
    elif ev == "PostToolUse":
        tr = data.get("tool_response")
        if isinstance(tr, str):
            try:
                tr = json.loads(tr)
            except ValueError:
                tr = {"text": tr}
        tr = tr if isinstance(tr, dict) else {}
        aid = tr.get("agentId") or tr.get("agent_id")
        if not aid:
            m = re.search(r"agentId:\s*([A-Za-z0-9_-]+)", json.dumps(tr))
            aid = m.group(1) if m else None
        emit(fdir, "agent_link", tool_use_id=data.get("tool_use_id"), agent_id=aid, status=tr.get("status"))
    elif ev == "SubagentStart":
        emit(fdir, "agent_start", agent_id=data.get("agent_id"), agent_type=data.get("agent_type"))
    elif ev == "SubagentStop":
        aid = data.get("agent_id") or "unknown"
        report = None
        msg = data.get("last_assistant_message")
        if msg:
            adir = fdir / "agents"
            adir.mkdir(exist_ok=True)
            report = adir / f"{aid}.md"
            report.write_text(msg if isinstance(msg, str) else json.dumps(msg, indent=2))
        emit(fdir, "agent_stop", agent_id=aid, agent_type=data.get("agent_type"),
             transcript=data.get("agent_transcript_path"), report=str(report) if report else None)


# ---------------------------------------------------------------- snapshot

SEV_RE = re.compile(r"^###\s+\S+?-\d+\s*\[(blocking|major|minor)\]\s*(.*)$", re.M)


def parse_slices(fdir):
    try:
        text = (Path(fdir) / "plan.md").read_text()
    except OSError:
        return []
    out = []
    for m in re.finditer(r"^##\s+Slice\s+(\S+)\s*[—–-]+\s*(.+)$", text, re.M):
        body = text[m.end(): text.find("\n## ", m.end()) if "\n## " in text[m.end():] else len(text)]
        acs = re.search(r"^-\s*ACs?:\s*(.+)$", body, re.M)
        out.append({"id": m.group(1), "name": m.group(2).strip(), "acs": acs.group(1).strip() if acs else "",
                    "status": "pending"})
    return out


def parse_rounds(fdir):
    rdir = Path(fdir) / "review"
    rounds = []
    for d in sorted(rdir.glob("round-*"), key=lambda x: int(re.sub(r"\D", "", x.name) or 0)):
        n = int(re.sub(r"\D", "", d.name) or 0)
        reviewers = []
        for f in sorted(d.glob("*.md")):
            if f.name in ("verdict.md", "checks.md"):
                continue
            text = f.read_text(errors="replace")
            counts = {"blocking": 0, "major": 0, "minor": 0}
            findings = []
            for sm in SEV_RE.finditer(text):
                counts[sm.group(1)] += 1
                findings.append({"severity": sm.group(1), "title": sm.group(2).strip()})
            reviewers.append({"name": f.stem, "file": str(f), "counts": counts, "findings": findings[:30]})
        r = {"n": n, "reviewers": reviewers, "decision": None, "fix": [], "deferred": 0, "rejected": 0,
             "checks": str(d / "checks.md") if (d / "checks.md").exists() else None}
        vf = d / "verdict.md"
        if vf.exists():
            vt = vf.read_text(errors="replace")
            m = re.search(r"verdict:\s*(DONE|FIX|ESCALATE)", vt)
            r["decision"] = m.group(1) if m else "?"
            r["verdict"] = str(vf)
            r["fix"] = [x.strip() for x in re.findall(r"^###\s+FX-\d+[^\n]*?\)\s*(.+)$", vt, re.M)] or \
                       re.findall(r"^###\s+(FX-\d+.*)$", vt, re.M)

            def table_rows(section):
                sm = re.search(rf"^##\s+{section}\s*\n(.*?)(?=^##\s|\Z)", vt, re.M | re.S)
                if not sm:
                    return 0
                rows = [l for l in sm.group(1).splitlines() if l.startswith("|")]
                return max(0, len([l for l in rows if not re.match(r"^\|\s*-", l)]) - 1)
            r["deferred"], r["rejected"] = table_rows("Deferred"), table_rows("Rejected")
        rounds.append(r)
    return rounds


def read_events(fdir):
    evs = []
    try:
        with open(Path(fdir) / "events.jsonl") as f:
            for line in f:
                try:
                    evs.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return evs


def build_agents(evs):
    """One entry per subagent. agent_link (tool_use_id -> agent_id) is authoritative;
    start/stop events are matched by agent_id, in whatever order they arrive. Only a launch
    still unlinked (a foreground agent, linked when its tool call returns) is paired with an
    unclaimed agent_start of the same type, oldest first."""
    ctx = {"phase": "spec", "round": 0, "after_verdict": False}
    launches, links, starts, stops = [], {}, {}, {}
    for e in evs:
        t = e["type"]
        if t == "phase" and e.get("status") in ("start", "back"):
            ctx = {"phase": e.get("phase") or ctx["phase"], "round": ctx["round"], "after_verdict": False}
        elif t == "round" and e.get("status") == "start":
            ctx = {"phase": "review", "round": int(e.get("n") or 0), "after_verdict": False}
        elif t == "verdict":
            ctx = {**ctx, "after_verdict": True}
        if t == "agent_launch":
            launches.append({"tool": e.get("tool_use_id"), "role": e.get("role") or "",
                             "type": e.get("agent_type"), "started": e["ts"], "ctx": dict(ctx)})
        elif t == "agent_link" and e.get("agent_id"):
            links[e.get("tool_use_id")] = e["agent_id"]
        elif t == "agent_start" and e.get("agent_id"):
            starts.setdefault(e["agent_id"], {"ts": e["ts"], "type": e.get("agent_type"), "ctx": dict(ctx)})
        elif t == "agent_stop" and e.get("agent_id"):
            stops[e["agent_id"]] = {**e, "ctx": dict(ctx)}

    claimed = {links[l["tool"]] for l in launches if l["tool"] in links}
    out = []
    for l in launches:
        aid = links.get(l["tool"])
        if aid is None:  # not linked yet: pair with the oldest unclaimed start of its type
            aid = next((a for a, st in starts.items() if a not in claimed and st["type"] == l["type"]), None)
            if aid:
                claimed.add(aid)
        stop = stops.get(aid) if aid else None
        out.append({"id": aid, "role": l["role"], "type": l["type"],
                    "status": "done" if stop else "running", "started": l["started"],
                    "ended": stop["ts"] if stop else None, "report": stop.get("report") if stop else None,
                    "transcript": stop.get("transcript") if stop else None, "ctx": l["ctx"]})
    # Agents with no launch in this feature's log (e.g. started before the session was bound).
    for aid in [a for a in list(starts) + list(stops) if a not in claimed]:
        if aid in claimed:
            continue
        claimed.add(aid)
        st, stop = starts.get(aid), stops.get(aid)
        typ = (st or {}).get("type") or (stop or {}).get("agent_type")
        out.append({"id": aid, "role": typ, "type": typ, "status": "done" if stop else "running",
                    "started": st["ts"] if st else None, "ended": stop["ts"] if stop else None,
                    "report": stop.get("report") if stop else None,
                    "transcript": stop.get("transcript") if stop else None,
                    "ctx": (st or stop)["ctx"]})
    return out


# ---------------------------------------------------------------- graph

def _short(a):
    r = a.get("role") or a.get("type") or "agent"
    r = re.sub(r"^(review r\d+|design critique|design|spec|plan|learn):\s*", "", r)
    return r


def build_graph(phases, agents, slices, rounds, evs, st):
    """Columns of nodes (left → right) and the edges between them: who hands what to whom."""
    pstat = {p["id"]: p["status"] for p in phases}
    cols, edges = [], []

    lane = {"id": "plan", "label": "Spec · Design · Plan"}

    def col(cid, label):
        c = {"id": cid, "label": label, "nodes": [], "lane": lane["id"], "lane_label": lane["label"]}
        cols.append(c)
        return c

    def node(c, nid, label, kind, status, agent=None, sub=None):
        n = {"id": nid, "label": label, "kind": kind, "status": status, "sub": sub, "stage": c["lane_label"]}
        if agent:
            n.update(type=agent.get("type"), role=agent.get("role"), report=agent.get("report"),
                     transcript=agent.get("transcript"), started=agent.get("started"), ended=agent.get("ended"))
        c["nodes"].append(n)
        return nid

    def link(srcs, dsts, label=None):
        if not srcs or not dsts:
            return
        for a in ([srcs] if isinstance(srcs, str) else srcs):
            for b in ([dsts] if isinstance(dsts, str) else dsts):
                if a and b:
                    edges.append({"from": a, "to": b, "label": label})

    def ag_status(a):
        return "running" if a["status"] == "running" else "done"

    def gate_status(ph):
        s = pstat.get(ph)
        return {"done": "approved", "waiting": "waiting", "active": "active"}.get(s, "pending")

    by_phase = {}
    for i, a in enumerate(agents):
        a["_i"] = i
        by_phase.setdefault((a.get("ctx") or {}).get("phase", "spec"), []).append(a)
    prev = None  # node ids feeding the next stage

    # spec / design / plan
    for ph, out in (("spec", "spec.md"), ("design", "design.md"), ("plan", "plan.md")):
        if pstat.get(ph) == "pending" and not by_phase.get(ph):
            continue
        ags = by_phase.get(ph, [])
        crit = [a for a in ags if ph == "design" and "reviewer" in (a.get("type") or "")]
        inv = [a for a in ags if a not in crit]
        cur = prev
        if inv:
            c = col(f"{ph}-work", f"{ph} · research")
            ids = [node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a) for a in inv]
            link(cur, ids, "context")
            cur = ids
        if crit:
            c = col(f"{ph}-crit", "design · critique")
            ids = [node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a) for a in crit]
            link(cur, ids, "draft design")
            cur = ids
        c = col(f"{ph}-gate", f"{ph} · gate")
        g = node(c, f"gate-{ph}", "You", "gate", gate_status(ph), sub=f"approve {out}")
        link(cur, g, "findings" if inv or crit else None)
        prev = [g]

    # build: a chain, with pending slices from the plan
    b_ags = by_phase.get("build", [])
    if b_ags or pstat.get("build") != "pending":
        lane.update(id="build", label=f"Build · {sum(1 for x in slices if x['status'] == 'done')}/{len(slices)} slices")
        chain = []
        used = set()
        for k, a in enumerate(b_ags):
            c = col(f"build-{k}", "tests" if "test-writer" in (a.get("type") or "") else "implementer")
            nid = node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a)
            chain.append((nid, a))
            m = re.search(r"slice\s+(\S+?):", a.get("role") or "")
            if m:
                used.add(m.group(1))
        for sl in slices:
            if sl["id"] not in used and sl["status"] != "done":
                c = col(f"build-p{sl['id']}", "next")
                chain.append((node(c, f"slice-{sl['id']}", f"slice {sl['id']}: {sl['name'].lower()}", "agent", "pending",
                                   sub="next"), None))
        for i, (nid, a) in enumerate(chain):
            if i == 0:
                link(prev, nid, "plan.md")
            else:
                pa = chain[i - 1][1]
                lab = "contracts" if a and "test-writer" in (a.get("type") or "") else \
                    "acceptance tests" if pa and "test-writer" in (pa.get("type") or "") else "notes"
                link(chain[i - 1][0], nid, lab)
        if chain:
            prev = [chain[-1][0]]

    # review rounds: reviewers fan out, approver fans in, fixer feeds the next round
    r_ags = by_phase.get("review", [])
    n_max = max([r["n"] for r in rounds] + [(a.get("ctx") or {}).get("round", 0) for a in r_ags] + [0])
    verdicts = {r["n"]: r.get("decision") for r in rounds}
    for n in range(1, n_max + 1):
        ra = [a for a in r_ags if (a.get("ctx") or {}).get("round") == n]
        revs = [a for a in ra if "approver" not in (a.get("type") or "") and "implementer" not in (a.get("type") or "")
                and not a["ctx"].get("after_verdict")]
        appr = [a for a in ra if "approver" in (a.get("type") or "")]
        fix = [a for a in ra if "implementer" in (a.get("type") or "")]
        lane.update(id=f"r{n}", label=f"Review round {n}" + (f" · {verdicts[n]}" if verdicts.get(n) else ""))
        c = col(f"r{n}-rev", "reviewers")
        ids = [node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a) for a in revs]
        link(prev, ids, "diff" if n == 1 else "fixes")
        c2 = col(f"r{n}-dec", "decision")
        if appr:
            aid = node(c2, f"a{appr[-1]['_i']}", "approver", "agent", ag_status(appr[-1]), appr[-1],
                       sub=verdicts.get(n))
        else:
            aid = node(c2, f"appr-{n}", "approver", "agent", "pending", sub="next")
        link(ids, aid, "findings")
        prev = [aid]
        v = verdicts.get(n)
        if v == "ESCALATE":
            hid = node(c2, f"esc-{n}", "You", "gate", "waiting", sub="escalation")
            link(aid, hid, "questions")
        for f in fix:
            c3 = col(f"r{n}-fix", "fix")
            fid = node(c3, f"a{f['_i']}", "fixer", "agent", ag_status(f), f, sub="implementer")
            link(aid, fid, "fix brief")
            prev = [fid]

    # learn
    if pstat.get("learn") in ("active", "waiting", "done") or any(v == "DONE" for v in verdicts.values()):
        lane.update(id="learn", label="Learn")
        c = col("learn", "Learn")
        ids = [node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a) for a in by_phase.get("learn", [])]
        g = node(c, "gate-learn", "You", "gate", gate_status("learn"), sub="promote learnings")
        link(prev, ids or g, "verdicts + inbox")
        link(ids, g, "candidates")
    for a in agents:
        a.pop("_i", None)
    return {"columns": [c for c in cols if c["nodes"]], "edges": edges}


def cmd_snapshot(args):
    fdir = feature_dir(args[0])
    st = read_state(fdir)
    evs = read_events(fdir)
    phase = st.get("phase", "spec")
    gates = st.get("gates") or {}
    idx = PHASES.index(phase) if phase in PHASES else (len(PHASES) if phase == "done" else 0)

    waiting = {}
    for e in evs:
        if e["type"] == "gate":
            waiting[e.get("phase")] = e.get("status") == "waiting"
    phases = []
    for i, ph in enumerate(PHASES):
        status = "done" if i < idx else "active" if i == idx else "pending"
        if status == "active" and waiting.get(ph):
            status = "waiting"
        art = Path(fdir) / ARTIFACTS[ph]
        phases.append({"id": ph, "status": status, "gate": gates.get(ph),
                       "artifact": str(art) if art.exists() else None})

    slices = parse_slices(fdir)
    sl = {s["id"]: s for s in slices}
    for e in evs:
        if e["type"] == "slice":
            sid = str(e.get("id"))
            s = sl.setdefault(sid, {"id": sid, "name": e.get("name", ""), "acs": "", "status": "pending"})
            slices = slices if sid in [x["id"] for x in slices] else slices + [s]
            s["status"] = e.get("status", s["status"])
            if e.get("sha"):
                s["sha"] = e["sha"]
            if e.get("note"):
                s["note"] = e["note"]

    rounds = parse_rounds(fdir)
    agents = build_agents(evs)
    session = next((e for e in reversed(evs) if e["type"] == "session"), None)

    running = [a for a in agents if a["status"] == "running"]
    done_slices = [s for s in slices if s["status"] == "done"]
    if phase == "done":
        nxt = "Feature complete. Open the PR when ready."
    elif waiting.get(phase):
        nxt = f"Waiting for you: approve the {phase} gate in the session."
    elif phase == "build":
        todo = [s for s in slices if s["status"] != "done"]
        nxt = f"Slice {todo[0]['id']}: {todo[0]['name']}" if todo else "Full toolchain run, then review."
    elif phase == "review":
        last = rounds[-1] if rounds else None
        if last and last.get("decision") == "FIX":
            nxt = f"Fixing {len(last['fix'])} item(s) from round {last['n']}, then round {last['n'] + 1}."
        elif last and not last.get("decision"):
            nxt = f"Round {last['n']}: reviewers, then the approver."
        else:
            nxt = "Round 1 reviewers."
    else:
        nxt = {"spec": "Spec interview → spec gate", "design": "Investigation → design → architecture critique → gate",
               "plan": "Slicing → plan gate → sync base → build", "learn": "Triage learnings with you"}.get(phase, "")

    artifacts = [{"name": n, "path": str(Path(fdir) / n)} for n in
                 ("state.md", "handoff.md", "spec.md", "design.md", "plan.md", "settled.md",
                  "implementation-notes.md", "learnings-inbox.md", "review/summary.md")
                 if (Path(fdir) / n).exists()]
    print(json.dumps({
        "feature": str(fdir), "state": st, "phases": phases, "slices": slices,
        "slices_done": len(done_slices), "rounds": rounds,
        "max_rounds": int(st.get("max_rounds") or 10), "agents": agents[-60:], "running": len(running),
        "graph": build_graph(phases, agents, slices, rounds, evs, st),
        "session": session, "next": nxt, "artifacts": artifacts, "events": evs[-80:],
    }))


# ---------------------------------------------------------------- transcript

def cmd_transcript(args):
    src, out = Path(args[0]), Path(args[1])
    lines = [f"# Transcript\n\n`{src}`\n"]

    def clip(s, n=3000):
        s = s if isinstance(s, str) else json.dumps(s, indent=2)
        return s if len(s) <= n else s[:n] + f"\n… ({len(s) - n} more chars)"
    with open(src) as f:
        for raw in f:
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            msg = rec.get("message") or {}
            role = msg.get("role") or rec.get("type")
            content = msg.get("content")
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            for b in content or []:
                bt = b.get("type")
                if bt == "text" and b.get("text", "").strip():
                    lines.append(f"### {role}\n\n{clip(b['text'], 8000)}\n")
                elif bt == "tool_use":
                    lines.append(f"**→ {b.get('name')}**\n\n```json\n{clip(b.get('input'), 1500)}\n```\n")
                elif bt == "tool_result":
                    c = b.get("content")
                    if isinstance(c, list):
                        c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
                    lines.append(f"<details><summary>result</summary>\n\n```\n{clip(c or '', 2000)}\n```\n</details>\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    print(out)


# ---------------------------------------------------------------- herdr

def plugin_installed():
    try:
        return '"factory@' in (Path.home() / ".claude/plugins/installed_plugins.json").read_text()
    except OSError:
        return False


def herdr_bin():
    return shutil.which("herdr-app") or (str(Path.home() / ".local/bin/herdr-app")
                                         if (Path.home() / ".local/bin/herdr-app").exists() else None)


def herdr_home():
    return Path(os.environ.get("HERDR_APP_HOME", Path.home() / ".config/herdr-app"))


def herdr(*args):
    r = subprocess.run([herdr_bin(), *args], capture_output=True, text=True)
    try:
        return json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        return {"error": r.stdout.strip() or r.stderr.strip()}


def herdr_do(cmd, **kw):
    return herdr("do", cmd, json.dumps({k: v for k, v in kw.items() if v is not None}))


def herdr_space_of(terminal):
    for s in herdr("ls").get("spaces", []):
        for t in s.get("tabs", []):
            if any(x.get("terminal") == terminal for x in t.get("terminals", [])):
                return s["id"]
    return None


def herdr_tab_exists(tab):
    return any(t["id"] == tab for s in herdr("ls").get("spaces", []) for t in s.get("tabs", []))


def in_herdr():
    return bool(os.environ.get("HC_TERMINAL_ID") and herdr_bin()) and \
        subprocess.run([herdr_bin(), "status"], capture_output=True).returncode == 0


MOD = "factory-dashboard"


def install_mod():
    src, dst = PLUGIN_ROOT / "herdr" / MOD, herdr_home() / "mods" / MOD
    changed = False
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        if f.is_file() and (not (dst / f.name).exists() or (dst / f.name).read_bytes() != f.read_bytes()):
            shutil.copy2(f, dst / f.name)
            changed = True
    res = {"installed": str(dst), "changed": changed}
    if changed:
        r = subprocess.run([herdr_bin(), "check", str(dst)], capture_output=True, text=True)
        res["check"] = "ok" if r.returncode == 0 else (r.stdout + r.stderr).strip()
    return res


def herdr_meta(fdir):
    f = Path(fdir) / "herdr.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return {}


def open_dashboard(fdir, space):
    meta = herdr_meta(fdir)
    if meta.get("dashboard_tab") and herdr_tab_exists(meta["dashboard_tab"]):
        return {"tab": meta["dashboard_tab"], "reused": True}
    r = herdr_do("tab.new", space=space, mod=MOD, name=f"factory: {Path(fdir).name}",
                 props={"feature": str(fdir), "plugin": str(PLUGIN_ROOT)}, focus=False)
    meta.update(dashboard_tab=r.get("tab"), dashboard_space=space)
    (Path(fdir) / "herdr.json").write_text(json.dumps(meta))
    return r


def cmd_herdr(args):
    sub = args[0] if args else "detect"
    if sub == "detect":
        ok = in_herdr()
        out = {"herdr": ok}
        if ok:
            out.update(terminal=os.environ["HC_TERMINAL_ID"], space=herdr_space_of(os.environ["HC_TERMINAL_ID"]))
        print(json.dumps(out))
        sys.exit(0 if ok else 1)
    if not in_herdr():
        print(json.dumps({"herdr": False}))
        sys.exit(1)
    if sub == "install-mod":
        print(json.dumps(install_mod()))
    elif sub == "dashboard":
        fdir = feature_dir(args[1])
        res = install_mod()
        space = herdr_space_of(os.environ["HC_TERMINAL_ID"])
        print(json.dumps({"mod": res, "dashboard": open_dashboard(fdir, space)}))
    elif sub == "open-worktree":
        fdir = feature_dir(args[1])
        st = read_state(fdir)
        wt = st.get("worktree")
        if not wt or not Path(wt).is_dir():
            sys.exit("error: state.md has no existing worktree")
        install_mod()
        meta = herdr_meta(fdir)
        # Retire the dashboard in the starting space; it reopens in the worktree's space.
        if meta.get("dashboard_tab") and herdr_tab_exists(meta["dashboard_tab"]):
            herdr_do("tab.close", id=meta["dashboard_tab"], confirmed=True)
        meta.pop("dashboard_tab", None)
        (fdir / "herdr.json").write_text(json.dumps(meta))
        claude = json.loads(os.environ.get("FACTORY_CLAUDE_ARGV", '["claude"]'))
        if not plugin_installed() and "--plugin-dir" not in claude:
            claude += ["--plugin-dir", str(PLUGIN_ROOT)]  # dev mode: plugin loaded from its checkout
        # Unnamed space in the worktree folder → Herdr nests it under the repo's space.
        sp = herdr_do("space.new", folder=wt, argv=claude, task=f"/factory:feature {fdir.name}")
        if sp.get("error"):
            print(json.dumps(sp))
            sys.exit(1)
        dash = open_dashboard(fdir, sp.get("space"))
        meta = herdr_meta(fdir)
        meta.update(worktree_space=sp.get("space"), worktree_terminal=sp.get("terminal"))
        (fdir / "herdr.json").write_text(json.dumps(meta))
        emit(fdir, "handoff", to="worktree", space=sp.get("space"), terminal=sp.get("terminal"))
        print(json.dumps({"space": sp, "dashboard": dash}))
    else:
        sys.exit(f"unknown herdr subcommand {sub}")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    fn = {"paths": cmd_paths, "preflight": cmd_preflight, "worktree": cmd_worktree,
          "sync": cmd_sync, "event": cmd_event, "session": cmd_session,
          "feature-for-cwd": cmd_feature_for_cwd, "hook": cmd_hook, "snapshot": cmd_snapshot,
          "transcript": cmd_transcript, "herdr": cmd_herdr}.get(cmd)
    if not fn:
        sys.exit(__doc__)
    fn(args)


if __name__ == "__main__":
    main()
