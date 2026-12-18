#!/usr/bin/env python3
"""Software factory helper (stdlib only).

  paths [brain|global|all]             storage locations (brain is shared by all worktrees)
  preflight [--ff]                     main checkout: on default branch, clean, up to date with origin (onboarding)
  worktree <slug> [--branch b] [--target t] [--path dir] [--reuse]
                                       create (or adopt) the feature worktree from origin/<target>; the target
                                       is --target, else `git config factory.targetBranch`, else the default branch
  sync <slug> [--ff]                   is the feature worktree behind origin/<target>? fast-forward if safe
  event <slug> <type> [k=v ...]        append an event to the feature's events.jsonl
  session <slug> <session_id>          bind a Claude session (and its Herdr terminal) to a feature
  local <slug> key=value ...           record machine-local feature state in state.local.md (worktree=<path>)
  mode --default | mode <slug> [lean|full] [--reason r]
                                       the default mode for new features, or a feature's mode; setting it
                                       records mode + max_rounds in state.md and emits a `mode` event
  brain status [--no-fetch]            how the brain is stored (none|plain|worktree) and shared (branch, ahead/behind)
  brain init [--shared|--private]      set the brain up: join the team's brain (origin refs/factory/brain), create it, migrate a
                                       private brain onto it, or keep it private (exit 3: the user must choose)
  brain sync [-m msg] [--confirmed] [--continue|--abort]
                                       commit the brain, rebase onto the team's latest, push (retries); honors
                                       brain.sync auto|ask|off; exit 3 = conflict or rejected push
  brain gitignore                      write the brain's .gitignore (machine-local files never shared)
  feature-for-cwd                      print the slug whose worktree is the current worktree
  review-round <slug> [N]              start review round N: write the shared context pack (context.md,
                                       diff.patch, round.json) and print the reviewers for the feature's mode
  hook                                 Claude Code hook entrypoint (JSON on stdin)
  snapshot <slug|feature_dir>          JSON view of a feature for the dashboard
  collect <slug>                       re-save reports of finished agents from their transcripts
                                       (and file review reports into review/round-N/)
  status <slug>                        ground truth for the conductor: running agents, who is waiting on
                                       the human, review round progress and the next action (any phase)
  usage <slug>                         tokens and model per agent and for the conductor sessions
  cost <slug>                          cost (API list prices), tokens and context, by model/phase/mode/agent (JSON)
  compare [--json]                     every feature with mode, size, rounds, review outcome, tokens, cost,
                                       active time, your time and wall time, and per-mode averages of finished
                                       features (compared on active time)
  limits [<slug>] | limits install     account-wide usage in the current 5-hour and weekly windows, the plan
                                       usage recorded by the factory status line, and estimated limits (JSON);
                                       `install` sets up that status line
  transcript <jsonl> <out.md>          render a subagent transcript as markdown
  render-md <file.md> [--theme dark|light]  split markdown into text + rendered Mermaid PNGs (dashboard)
  herdr detect | install-mod | dashboard <slug> | open-worktree <slug>   (optional; no-ops outside Herdr)
"""
import json
import math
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


# ---------------------------------------------------------------- brain (shared on a branch)

# Machine-local files inside the brain: sessions, dashboard events, raw agent reports, Herdr tab ids,
# caches and `*.local.*` (state.local.md holds the worktree path). Never committed or pushed.
LOCAL_PATTERNS = ["sessions/", "features/*/events.jsonl", "features/*/agents/", "features/*/herdr.json",
                  "features/*/.usage-cache.json", "*.local.md", "*.local.json"]
GITIGNORE_HEADER = "# software factory: machine-local state, never shared (managed by factory.py)\n"


def ensure_brain_gitignore(brain):
    """Makes sure BRAIN/.gitignore lists every local pattern (adds missing lines, keeps the rest).
    Returns True when the file changed."""
    f = Path(brain) / ".gitignore"
    text = f.read_text() if f.exists() else ""
    have = {l.strip() for l in text.splitlines()}
    missing = [x for x in LOCAL_PATTERNS if x not in have]
    if not missing:
        return False
    if not text:
        text = GITIGNORE_HEADER
    elif not text.endswith("\n"):
        text += "\n"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text + "".join(x + "\n" for x in missing))
    return True


def brain_branch(main):
    """The branch that holds the shared brain: `git config factory.brainBranch`, else `factory`."""
    return git("config", "--get", "factory.brainBranch", cwd=main).stdout.strip() or "factory"


def brain_remote_ref(main):
    """Where the brain lives on origin: `git config factory.brainRef`, else `refs/factory/brain`. A custom
    ref, not a branch, so hosts don't list it, offer pull requests for it, run CI on it or apply branch
    rules to it, and plain clones don't fetch it. `refs/heads/<name>` stores it as a branch instead (for
    hosts that reject custom refs, or to browse it on the web). The whole team must use the same value."""
    return git("config", "--get", "factory.brainRef", cwd=main).stdout.strip() or "refs/factory/brain"


def brain_tracking_ref(main):
    """Local copy of the remote brain ref. Outside refs/remotes/origin/ for a custom ref, where
    `git fetch --prune` would delete it (origin has no such branch)."""
    remote = brain_remote_ref(main)
    if remote.startswith("refs/heads/"):
        return f"refs/remotes/origin/{remote[len('refs/heads/'):]}"
    return f"refs/factory-origin/{remote[len('refs/'):]}"


def has_origin(cwd):
    return git("remote", "get-url", "origin", cwd=cwd).returncode == 0


def fetch_brain(main):
    """Fetches the remote brain ref into its tracking ref. Returns (online, remote_exists); offline
    falls back to the last fetch."""
    if not has_origin(main):
        return False, False
    remote, tracking = brain_remote_ref(main), brain_tracking_ref(main)
    r = git("fetch", "--quiet", "origin", f"+{remote}:{tracking}", cwd=main)
    if r.returncode == 0:
        return True, True
    if "couldn't find remote ref" in r.stderr.lower():
        git("update-ref", "-d", tracking, cwd=main)  # deleted upstream
        return True, False
    return False, ref_exists(main, tracking)


def ref_exists(cwd, ref):
    return git("rev-parse", "--verify", "--quiet", ref, cwd=cwd).returncode == 0


def brain_mode(brain, br):
    """none | plain (a private directory) | worktree (on the brain branch) | other (a worktree on
    another branch, or a git repo of its own)."""
    brain = Path(brain)
    if not brain.exists():
        return "none"
    if not (brain / ".git").exists():
        return "plain"
    top = git("rev-parse", "--show-toplevel", cwd=brain).stdout.strip()
    cur = git("symbolic-ref", "--quiet", "--short", "HEAD", cwd=brain).stdout.strip()
    if not cur:  # detached by a sync that stopped on a conflict: the rebase knows the branch
        for d in ("rebase-merge", "rebase-apply"):
            hn = Path(git("rev-parse", "--path-format=absolute", "--git-path", f"{d}/head-name",
                          cwd=brain).stdout.strip())
            if hn.is_file():
                cur = hn.read_text().strip().removeprefix("refs/heads/")
    if top and os.path.realpath(top) == os.path.realpath(brain) and cur == br:
        return "worktree"
    return "other"


def ensure_excluded(p):
    """`.factory/` stays out of the main checkout: the brain is never committed to the code branches."""
    f = Path(p["EXCLUDE_FILE"])
    text = f.read_text() if f.exists() else ""
    if ".factory/" not in {l.strip() for l in text.splitlines()}:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text + ("" if not text or text.endswith("\n") else "\n") + ".factory/\n")
        return True
    return False


def brain_info(p, fetch=True):
    main, brain = p["MAIN_ROOT"], p["BRAIN"]
    br = brain_branch(main)
    tracking = brain_tracking_ref(main)
    online, remote = fetch_brain(main) if fetch else (None, ref_exists(main, tracking))
    mode = brain_mode(brain, br)
    out = {"brain": brain, "branch": br, "mode": mode, "origin": has_origin(main), "online": online,
           "remote_ref": brain_remote_ref(main), "remote_exists": remote, "local_branch": ref_exists(main, f"refs/heads/{br}"),
           "empty_repo": not ref_exists(main, "HEAD"),
           "project_md": (Path(brain) / "project.md").exists()}
    if mode == "worktree":
        dirty = [l for l in git("status", "--porcelain", cwd=brain).stdout.splitlines() if l.strip()]
        out["dirty"] = len(dirty)
        if remote:
            r = git("rev-list", "--left-right", "--count", f"HEAD...{tracking}", cwd=brain)
            out["ahead"], out["behind"] = (int(x) for x in r.stdout.split()) if r.returncode == 0 else (0, 0)
        else:
            out["ahead"] = int(git("rev-list", "--count", "HEAD", cwd=brain).stdout.strip() or 0)
            out["behind"] = 0
        out["unpushed"] = out["ahead"]
    return out


def strip_legacy_worktrees(brain):
    """A private brain kept the worktree path in state.md: move it to state.local.md."""
    moved = []
    for sf in Path(brain, "features").glob("*/state.md"):
        text = sf.read_text()
        m = re.search(r"^worktree:[ \t]*(.*)\n", text, re.M)
        if not m:
            continue
        if m.group(1).split(" #")[0].strip():
            write_local_state(sf.parent, worktree=m.group(1).split(" #")[0].strip())
        sf.write_text(text[:m.start()] + text[m.end():])
        moved.append(sf.parent.name)
    return moved


def brain_commit(brain, message):
    """Commits the brain's changes. Stages everything except machine-local files, which are unstaged
    even if the .gitignore was edited or removed. Returns the commit sha, or None if nothing changed."""
    ensure_brain_gitignore(brain)
    git("add", "-A", ".", cwd=brain)
    staged = git("diff", "--cached", "--name-only", cwd=brain).stdout.split("\n")
    local = [f for f in staged if f and is_local_file(f)]
    if local:
        git("rm", "--cached", "--quiet", "--ignore-unmatch", "--", *local, cwd=brain)
        git("reset", "--quiet", "--", *local, cwd=brain)
    if git("diff", "--cached", "--quiet", cwd=brain).returncode == 0:
        return None
    r = git("commit", "--quiet", "--no-verify", "-m", message, cwd=brain)
    if r.returncode != 0:
        raise SystemExit(f"error: git commit in the brain: {r.stderr.strip() or r.stdout.strip()}")
    return git("rev-parse", "--short", "HEAD", cwd=brain).stdout.strip()


def is_local_file(path):
    from fnmatch import fnmatch
    for pat in LOCAL_PATTERNS:
        if pat.endswith("/"):
            d = pat.rstrip("/")
            parts = path.split("/")
            if any(fnmatch("/".join(parts[:i]), d) for i in range(1, len(parts))):
                return True
        elif fnmatch(path, pat) or ("/" not in pat and fnmatch(path.rsplit("/", 1)[-1], pat)):
            return True
    return False


PUSH_REJECTED = ("permission", "denied", "403", "protected branch", "not allowed", "gh006", "gh013",
                 "pre-receive hook declined", "unauthorized", "authentication failed")
PUSH_OFFLINE = ("could not resolve", "unable to access", "timed out", "could not read from remote",
                "connection refused", "network is unreachable", "operation timed out")


def classify_push(stderr):
    e = stderr.lower()
    if "non-fast-forward" in e or "fetch first" in e:
        return "behind"
    if any(x in e for x in PUSH_REJECTED):
        return "rejected"
    if any(x in e for x in PUSH_OFFLINE):
        return "offline"
    return "error"


def brain_push(p, brain):
    """One push attempt of the brain to its remote ref.
    {"push": ok | no_remote | behind | rejected | offline | error}."""
    main = p["MAIN_ROOT"]
    if not has_origin(main):
        return {"push": "no_remote"}
    r = git("push", "--quiet", "origin", f"HEAD:{brain_remote_ref(main)}", cwd=brain)
    if r.returncode == 0:
        git("update-ref", brain_tracking_ref(main), "HEAD", cwd=brain)  # git only does this for branches
        return {"push": "ok"}
    return {"push": classify_push(r.stderr), "push_error": r.stderr.strip()[-500:]}


def create_orphan_branch(main, br):
    """The brain branch starts as a root commit with an empty tree (plumbing: works with any git
    version, and in a repository with no commits yet)."""
    tree = git("hash-object", "-t", "tree", "/dev/null", cwd=main).stdout.strip()
    r = git("commit-tree", "-m", "factory: brain branch", tree, cwd=main)
    if r.returncode != 0:
        raise SystemExit(f"error: git commit-tree: {r.stderr.strip()}")
    git("branch", br, r.stdout.strip(), cwd=main, check=True)


def add_brain_worktree(main, brain, br):
    r = git("worktree", "add", "--quiet", brain, br, cwd=main)
    if r.returncode != 0:
        raise SystemExit(f"error: git worktree add {brain} {br}: {r.stderr.strip()}")


def brain_choice(main):
    """shared | private | "" (not chosen yet): `git config factory.brain`, per clone, never shared."""
    v = git("config", "--get", "factory.brain", cwd=main).stdout.strip()
    return v if v in ("shared", "private") else ""


def brain_init(p, choice=None):
    """Sets up the brain as the user chose (`choice`, else `git config factory.brain`). Actions:
      private    kept private: a plain directory, excluded from git, never committed or pushed
      joined     the branch exists (on origin or locally): check it out at BRAIN
      created    no branch yet: create it (orphan) with the .gitignore, commit and push
      migrated   BRAIN was a private directory and no branch exists: move its content onto a new branch
      replaced   BRAIN was private but the team already shares one (--replace-local): back the private
                 one up, join the shared one, bring back its machine-local files and its own features
      ready      already set up
    Exit 3 with needs_decision (nothing changed) when the user must choose: `share_or_private` (no
    shared brain exists yet, so sharing would create and push one) or `join_or_private` (a private brain
    here, and the team already shares one). Joining an existing shared brain needs no decision."""
    main, brain = p["MAIN_ROOT"], Path(p["BRAIN"])
    info = brain_info(p)
    br, mode = info["branch"], info["mode"]
    want = choice or brain_choice(main)
    out = {"branch": br, "brain": str(brain), "choice": want or None, "excluded_now": ensure_excluded(p)}
    if want == "private":
        if mode == "worktree":
            out.update(action="error", error="the brain is already shared (a worktree of the "
                       f"'{br}' branch); making it private again isn't automatic")
            return out, info
        if choice:
            git("config", "factory.brain", "private", cwd=main)
        brain.mkdir(parents=True, exist_ok=True)
        ensure_brain_gitignore(brain)
        out["action"] = "private"
        return out, info
    if mode == "worktree":
        out["action"] = "ready"
        return out, info
    if mode == "other":
        out.update(action="error", error=f"{brain} is a git checkout but not on the '{br}' branch: fix it by hand")
        return out, info
    exists = info["remote_exists"] or info["local_branch"]
    feats = sorted(d.name for d in (brain / "features").glob("*") if d.is_dir()) \
        if mode == "plain" and (brain / "features").is_dir() else []
    if want != "shared" and mode == "plain" and exists:
        out.update(action="needs_decision", decision="join_or_private",
                   reason="private brain here, and the team already shares one", local_features=feats)
        return out, info
    if want != "shared" and not exists:
        out.update(action="needs_decision", decision="share_or_private",
                   reason="no shared brain yet: sharing creates the branch and pushes it to origin",
                   private_brain=mode == "plain", local_features=feats)
        return out, info
    if exists and not info["local_branch"]:
        git("branch", br, brain_tracking_ref(main), cwd=main, check=True)
    git("config", "factory.brain", "shared", cwd=main)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = None
    if mode == "plain":
        backup = brain.with_name(f".factory.{'migrating' if not exists else 'private-backup'}-{ts}")
        brain.rename(backup)
        out["backup"] = str(backup)
    if not exists:
        create_orphan_branch(main, br)
    add_brain_worktree(main, str(brain), br)
    if backup and not exists:  # migrate: everything moves onto the new branch
        shutil.copytree(backup, brain, dirs_exist_ok=True)
        missing = [str(f.relative_to(backup)) for f in backup.rglob("*")
                   if f.is_file() and not (brain / f.relative_to(backup)).is_file()]
        if missing:
            out.update(action="error", error="copy incomplete; the private brain is kept", missing=missing[:20])
            return out, info
        out["legacy_worktrees_moved"] = strip_legacy_worktrees(brain)
    elif backup:  # replace: keep the shared brain; bring back local files and features it doesn't have
        shared = {d.name for d in (brain / "features").glob("*") if d.is_dir()}
        imported, local_files = [], 0
        for f in backup.rglob("*"):
            if not f.is_file():
                continue
            rel = f.relative_to(backup)
            parts = rel.parts
            own = len(parts) > 2 and parts[0] == "features" and parts[1] not in shared
            if own or is_local_file(rel.as_posix()):
                (brain / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, brain / rel)
                local_files += not own
                if own and parts[1] not in imported:
                    imported.append(parts[1])
        out["imported_features"] = imported
        out["local_files_restored"] = local_files
        out["legacy_worktrees_moved"] = strip_legacy_worktrees(brain)
        out["note"] = (f"the private brain is kept at {backup}: compare its project.md, architecture.md, "
                       "conventions.md, abstractions.md, learnings.md and decisions/ with the shared ones, "
                       "then delete it")
    out["gitignore_changed"] = ensure_brain_gitignore(brain)
    msg = {True: "factory: import private brain", False: "factory: initialize brain"}[bool(backup)]
    if not exists or backup or out["gitignore_changed"]:
        out["commit"] = brain_commit(brain, msg)
    if backup and not exists:
        shutil.rmtree(backup)  # verified complete above, and committed
        out.pop("backup")
    out["action"] = "joined" if exists and not backup else "replaced" if exists else \
        "migrated" if backup else "created"
    if out.get("commit") or not info["remote_exists"]:
        out.update(brain_push(p, str(brain)))
    return out, info


def brain_sync_setting(p):
    """auto | ask | off: `git config factory.brainSync` (personal) wins over project.md → brain.sync."""
    v = git("config", "--get", "factory.brainSync", cwd=p["MAIN_ROOT"]).stdout.strip()
    if not v:
        try:
            m = re.search(r"^\s*-\s*brain\.sync:\s*(\w+)", (Path(p["BRAIN"]) / "project.md").read_text(), re.M)
            v = m.group(1) if m else ""
        except OSError:
            pass
    return v if v in ("auto", "ask", "off") else "auto"


class BrainLock:
    """Serializes brain git operations between the sessions of one machine (parallel features share
    the same .factory worktree)."""

    def __init__(self, p, timeout=60):
        common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=p["MAIN_ROOT"]).stdout.strip()
        self.path, self.timeout, self.f = Path(common) / "factory-brain.lock", timeout, None

    def __enter__(self):
        import fcntl
        import time
        self.f = open(self.path, "a")
        end = time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() > end:
                    raise SystemExit("error: another session is syncing the brain (lock busy); retry shortly")
                time.sleep(0.5)

    def __exit__(self, *_):
        self.f.close()


def rebase_in_progress(brain):
    return any(Path(git("rev-parse", "--path-format=absolute", "--git-path", d, cwd=brain).stdout.strip()).exists()
               for d in ("rebase-merge", "rebase-apply"))


def unmerged(brain):
    return [f for f in git("diff", "--name-only", "--diff-filter=U", cwd=brain).stdout.splitlines() if f]


def brain_rebase(brain, tracking):
    """Rebases local brain commits onto the fetched remote brain (`tracking`). Returns None, or the conflicted files (the rebase
    is left in progress for `brain sync --continue` / `--abort`)."""
    r = git("rebase", "--quiet", tracking, cwd=brain)
    if r.returncode == 0:
        return None
    files = unmerged(brain)
    if not files:  # failed for another reason: don't leave it half done
        git("rebase", "--abort", cwd=brain)
        raise SystemExit(f"error: git rebase in the brain: {r.stderr.strip()}")
    return files


def brain_sync(p, message=None, confirmed=False, cont=False, abort=False):
    """Commit → rebase onto origin → push, retried when someone pushed in between. Never blocks the
    feature: offline and no-remote leave the commits local for the next sync."""
    brain, main = p["BRAIN"], p["MAIN_ROOT"]
    br = brain_branch(main)
    mode = brain_mode(brain, br)
    if mode != "worktree":
        return {"sync": "skipped", "reason": f"brain is not shared (mode: {mode})"}
    setting = brain_sync_setting(p)
    out = {"setting": setting}
    if setting == "off" and not confirmed:
        return {**out, "sync": "skipped", "reason": "brain.sync is off"}
    if rebase_in_progress(brain):
        if abort:
            git("rebase", "--abort", cwd=brain)
            return {**out, "sync": "aborted", "note": "local brain commits kept; not synced"}
        if not cont:
            return {**out, "sync": "conflict", "files": unmerged(brain),
                    "note": "a previous sync stopped on a conflict: resolve, then brain sync --continue"}
        left = [f for f in unmerged(brain) if (Path(brain) / f).is_file() and
                re.search(r"^(<<<<<<<|>>>>>>>) ", (Path(brain) / f).read_text(errors="replace"), re.M)]
        if left:
            return {**out, "sync": "conflict", "files": left, "note": "conflict markers remain"}
        git("add", "-A", ".", cwd=brain)
        r = git("-c", "core.editor=true", "rebase", "--continue", cwd=brain)
        if r.returncode != 0:
            files = unmerged(brain)
            return {**out, "sync": "conflict", "files": files or [], "error": r.stderr.strip()[-300:]}
        out["continued"] = True
    out["commit"] = brain_commit(brain, message or "factory: update brain")
    online, remote = fetch_brain(main)
    out["online"] = online
    for _attempt in range(3):
        if remote:
            files = brain_rebase(brain, brain_tracking_ref(main))
            if files:
                return {**out, "sync": "conflict", "files": files,
                        "note": "resolve the conflicts in these brain files (keep both sides' intent), "
                                "then brain sync --continue; or brain sync --abort"}
            ahead = int(git("rev-list", "--count", f"{brain_tracking_ref(main)}..HEAD", cwd=brain).stdout.strip() or 0)
        else:
            ahead = int(git("rev-list", "--count", "HEAD", cwd=brain).stdout.strip() or 0)
        out["unpushed"] = ahead
        if not ahead:
            return {**out, "sync": "ok"}
        if not online and has_origin(main):
            return {**out, "sync": "pending", "push": "offline"}
        if setting == "ask" and not confirmed:
            return {**out, "sync": "pending", "push": "awaiting_confirmation"}
        res = brain_push(p, brain)
        out.update(res)
        if res["push"] == "ok":
            out["unpushed"] = 0
            return {**out, "sync": "ok"}
        if res["push"] != "behind":
            return {**out, "sync": "pending" if res["push"] in ("offline", "no_remote") else "failed"}
        online, remote = fetch_brain(main)
    return {**out, "sync": "failed", "push": "behind", "note": "the remote brain kept moving; retry"}


def record_sync(brain, res):
    f = Path(brain) / "sync.local.json"
    try:
        f.write_text(json.dumps({"ts": now(), **res}))
    except OSError:
        pass


def last_sync(brain):
    try:
        return json.loads((Path(brain) / "sync.local.json").read_text())
    except (OSError, ValueError):
        return None


def cmd_brain(args):
    sub = args[0] if args else "status"
    p = need_paths()
    if sub == "sync":
        opt = lambda k: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else None
        with BrainLock(p):
            res = brain_sync(p, message=opt("-m"), confirmed="--confirmed" in args,
                             cont="--continue" in args, abort="--abort" in args)
        if res["sync"] != "skipped":
            record_sync(p["BRAIN"], res)
        print(json.dumps(res, indent=2))
        sys.exit(3 if res["sync"] in ("conflict", "failed") else 0)
    if sub == "gitignore":
        print(json.dumps({"gitignore": str(Path(p["BRAIN"]) / ".gitignore"),
                          "changed": ensure_brain_gitignore(p["BRAIN"])}))
    elif sub == "status":
        out = brain_info(p, fetch="--no-fetch" not in args)
        out["choice"] = brain_choice(p["MAIN_ROOT"]) or None
        out["sync_setting"] = brain_sync_setting(p)
        out["last_sync"] = last_sync(p["BRAIN"])
        print(json.dumps(out, indent=2))
    elif sub == "init":
        choice = "private" if "--private" in args else \
            "shared" if ("--shared" in args or "--replace-local" in args) else None
        with BrainLock(p):
            out, info = brain_init(p, choice)
        out["project_md"] = (Path(p["BRAIN"]) / "project.md").exists()
        out["empty_repo"] = info["empty_repo"]
        out["origin"], out["online"] = info["origin"], info["online"]
        print(json.dumps(out, indent=2))
        sys.exit(3 if out["action"] in ("needs_decision", "error") else 0)
    else:
        sys.exit(f"unknown brain subcommand {sub}")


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
    branch from origin/<target> in their own worktree. Exit 0 = ok, 3 = problems (see JSON)."""
    p = need_paths()
    main = p["MAIN_ROOT"]
    out = {"main_root": main, "problems": []}
    if not ref_exists(main, "HEAD"):  # nothing to analyze yet: onboarding bootstraps the brain
        out.update(empty_repo=True, ok=True)
        print(json.dumps(out, indent=2))
        sys.exit(0)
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

def worktree_base(main):
    """Where feature worktrees go, as <base>/<repo>-<branch>. First match wins:
    FACTORY_WORKTREE_BASE, `git config factory.worktreeBase`, else next to the main checkout
    (the `git worktree add ../<repo>-<branch>` convention)."""
    env = os.environ.get("FACTORY_WORKTREE_BASE")
    if env:
        return Path(env).expanduser(), "env FACTORY_WORKTREE_BASE"
    cfg = git("config", "--get", "factory.worktreeBase", cwd=main).stdout.strip()
    if cfg:
        return Path(cfg).expanduser(), "git config factory.worktreeBase"
    return Path(main).parent, "default (next to the main checkout)"


def target_branch(main, explicit=None):
    """The branch a feature is cut from and merges back into, and where that choice came from. First
    match wins: `--target`, `git config factory.targetBranch` (e.g. a clone dedicated to an
    integration branch), else None, meaning the default branch. A feature records its target in
    state.md when it starts, so sync, review and the PR keep using it if the config changes later."""
    if explicit:
        return explicit, "--target"
    cfg = git("config", "--get", "factory.targetBranch", cwd=main).stdout.strip()
    if cfg:
        return cfg, "git config factory.targetBranch"
    return None, "default branch"


def base_ref(main, target=None):
    """origin/<target> after a fetch (target None = the default branch); without a remote, the local
    target branch, or for no target the local default branch (or HEAD). Returns (ref, branch, fetched)."""
    if git("remote", "get-url", "origin", cwd=main).returncode == 0:
        fetched = git("fetch", "--quiet", "origin", cwd=main).returncode == 0
        br = target or default_branch(main)
        if br:
            return f"origin/{br}", br, fetched
    if target:  # no remote: the local branch, which missing_target reports when it doesn't exist
        return target, target, False
    for b in ("main", "master"):
        if git("rev-parse", "--verify", "--quiet", f"refs/heads/{b}", cwd=main).returncode == 0:
            return b, b, False
    return "HEAD", None, False


def missing_target(cwd, ref, target):
    """A message when an explicit target has no ref to branch from or compare against, else None."""
    if target and not ref_exists(cwd, ref):
        return (f"target branch '{target}' not found ({ref} does not exist): push it, fetch, or pick "
                f"another target")
    return None


def cmd_worktree(args):
    """Creates the feature worktree as soon as the slug is known, branched from origin/<target>
    rather than the main checkout's HEAD: features run in parallel and the main checkout can be in
    any state. Plain `git worktree`, no aliases needed.
      --branch <b>   branch name (default: the slug)
      --target <t>   branch to cut from and open the PR against (default: `git config
                     factory.targetBranch`, else the default branch); record the output's `target`
                     in state.md
      --path <dir>   put it there instead of <base>/<repo>-<branch>; if <dir> is already a worktree
                     of this repo (one you made yourself), adopt it as is
      --reuse        the branch/worktree already exists: use it"""
    p = need_paths()
    main, slug = p["MAIN_ROOT"], args[0]
    opt = lambda k: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else None
    branch = opt("--branch") or slug
    target, target_src = target_branch(main, opt("--target"))
    listed = git("worktree", "list", "--porcelain", cwd=main).stdout
    known = {os.path.realpath(l[9:]) for l in listed.splitlines() if l.startswith("worktree ")}
    if opt("--path"):
        wt, src = Path(opt("--path")).expanduser().resolve(), "--path"
        if os.path.realpath(wt) in known and os.path.realpath(wt) != os.path.realpath(main):
            cur = git("rev-parse", "--abbrev-ref", "HEAD", cwd=str(wt)).stdout.strip()
            ref, db, _fetched = base_ref(main, target)
            if missing_target(main, ref, target):
                sys.exit(f"error: {missing_target(main, ref, target)}")
            out = {"branch": cur, "worktree": str(wt), "adopted": True, "location": src,
                   "target": db, "target_source": target_src,
                   "base": git("merge-base", "HEAD", ref, cwd=str(wt)).stdout.strip()
                   or git("rev-parse", "HEAD", cwd=str(wt)).stdout.strip()}
            record_worktree(p, slug, wt, out)
            print(json.dumps(out, indent=2))
            return
    else:
        root, src = worktree_base(main)
        wt = root / f"{p['REPO']}-{branch}"
    ref, db, fetched = base_ref(main, target)
    if missing_target(main, ref, target):
        sys.exit(f"error: {missing_target(main, ref, target)}")
    out = {"branch": branch, "worktree": str(wt), "location": src, "base_ref": ref,
           "target": db, "target_source": target_src, "default_branch": default_branch(main) or db,
           "fetched": fetched}
    wt_exists = os.path.realpath(wt) in known or wt.exists()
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
    record_worktree(p, slug, wt, out)
    print(json.dumps(out, indent=2))


def record_worktree(p, slug, wt, out):
    """For an existing feature (e.g. one picked up from a teammate), record the worktree locally."""
    fdir = Path(p["BRAIN"]) / "features" / slug
    if (fdir / "state.md").exists():
        write_local_state(fdir, worktree=str(wt))
        out["recorded"] = str(fdir / "state.local.md")


def cmd_sync(args):
    """Before build: the worktree branch was cut when the feature started and origin/<target> may
    have moved during spec/design/plan. Fast-forwards only when the branch has no commits of its own
    and the worktree is clean. Exit 0 = up to date (or fast-forwarded), 3 = behind or the target
    branch is gone (see JSON)."""
    fdir = feature_dir(args[0])
    st = read_state(fdir)
    wt = st.get("worktree")
    if not wt or not Path(wt).is_dir():
        sys.exit("error: state.md has no existing worktree")
    target = st.get("target") or None
    ref, db, fetched = base_ref(wt, target)
    gone = missing_target(wt, ref, target)
    if gone:
        # e.g. an integration branch merged and deleted while the feature was in flight
        print(json.dumps({"worktree": wt, "target": target, "base_ref": ref, "fetched": fetched,
                          "target_missing": True, "problem": gone}, indent=2))
        sys.exit(3)
    r = git("rev-list", "--left-right", "--count", f"HEAD...{ref}", cwd=wt)
    ahead, behind = (int(x) for x in r.stdout.split()) if r.returncode == 0 else (0, 0)
    dirty = [l for l in git("status", "--porcelain", cwd=wt).stdout.splitlines() if l.strip()]
    out = {"worktree": wt, "target": db, "base_ref": ref, "fetched": fetched, "ahead": ahead, "behind": behind,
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

# Values that are identifiers or prose, kept as the strings they were given. A
# short git sha can look like a number: 56472895 would become an int, and
# 4e399919 parses as 4 * 10^399919, which overflows to Infinity and writes a
# token no JSON reader accepts (the dashboard failed on it).
STRING_KEYS = {"sha", "base", "branch", "name", "note", "text", "reason", "description", "decision"}


def parse_value(v, key=None):
    if key in STRING_KEYS:
        return v
    try:
        out = json.loads(v)
    except (ValueError, TypeError):
        return v
    # Only finite numbers are numbers: NaN and Infinity are not JSON.
    if isinstance(out, float) and not math.isfinite(out):
        return v
    return out


def emit(fdir, etype, **fields):
    fdir = Path(fdir)
    if not fdir.is_dir():
        return
    rec = {"ts": now(), "type": etype, **{k: v for k, v in fields.items() if v is not None}}
    mode = parse_front_matter(fdir / "state.md").get("mode")
    if mode in MODES and "mode" not in rec:  # every event says which mode it ran in, for comparisons
        rec["mode"] = mode
    with open(fdir / "events.jsonl", "a") as f:
        # allow_nan=False: a non-finite number reaching here (from a caller other
        # than cmd_event) fails loudly instead of corrupting the log.
        f.write(json.dumps(rec, separators=(",", ":"), allow_nan=False) + "\n")


def cmd_event(args):
    if len(args) < 2:
        sys.exit("usage: event <slug> <type> [k=v ...]")
    fdir = feature_dir(args[0])
    if not fdir.is_dir():
        sys.exit(f"error: no feature at {fdir}")
    fields = {}
    for kv in args[2:]:
        k, _, v = kv.partition("=")
        fields[k] = parse_value(v, k)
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


def parse_front_matter(path):
    """Parses YAML-ish front matter (flat keys + one-line inline maps)."""
    st = {}
    try:
        text = Path(path).read_text()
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


def read_state(fdir):
    """state.md (shared with the team) merged with state.local.md (this machine only: the worktree
    path). A legacy state.md that still has `worktree:` keeps working; the local file wins."""
    st = parse_front_matter(Path(fdir) / "state.md")
    st.update({k: v for k, v in parse_front_matter(Path(fdir) / "state.local.md").items() if v})
    return st


def write_local_state(fdir, **kv):
    """Sets keys in FEATURE/state.local.md, the machine-local part of the feature state (git-ignored
    in a shared brain)."""
    f = Path(fdir) / "state.local.md"
    st = parse_front_matter(f)
    st.update({k: v for k, v in kv.items() if v is not None})
    f.write_text("---\n" + "".join(f"{k}: {v}\n" for k, v in st.items()) + "---\n"
                 "<!-- this machine only (git-ignored): never commit -->\n")
    return st


def cmd_local(args):
    """local <slug> k=v ...   record machine-local feature state (e.g. worktree=<abs path>)."""
    if len(args) < 2:
        sys.exit("usage: local <slug> key=value ...")
    fdir = feature_dir(args[0])
    if not fdir.is_dir():
        sys.exit(f"error: no feature at {fdir}")
    kv = dict(a.partition("=")[::2] for a in args[1:])
    if kv.get("worktree"):
        kv["worktree"] = str(Path(kv["worktree"]).expanduser().resolve())
    print(json.dumps(write_local_state(fdir, **kv)))


# ---------------------------------------------------------------- mode (lean | full)

MODES = ("lean", "full")
DEFAULT_ROUNDS = {"lean": 5, "full": 10}


def project_setting(p, key):
    """The value of a `- key: value` line in project.md (Factory settings), comments stripped."""
    try:
        text = (Path(p["BRAIN"]) / "project.md").read_text()
    except OSError:
        return None
    m = re.search(rf"^\s*-\s*{re.escape(key)}:\s*([^#\n]*)", text, re.M)
    return m.group(1).strip() if m and m.group(1).strip() else None


def default_mode(p):
    """lean | full for new features: `git config factory.mode` (personal), else project.md → mode."""
    v = git("config", "--get", "factory.mode", cwd=p["MAIN_ROOT"]).stdout.strip() or project_setting(p, "mode")
    return v if v in MODES else "lean"


def max_rounds_for(p, mode):
    v = project_setting(p, "review.lean_max_rounds" if mode == "lean" else "review.max_rounds")
    return int(v) if v and v.isdigit() else DEFAULT_ROUNDS[mode]


def feature_mode(st):
    """Features started before modes existed ran the full process."""
    return st.get("mode") if st.get("mode") in MODES else "full"


def set_front_matter(path, log=None, after="size", **kv):
    """Sets keys in a state.md front matter (a new key goes after `after`), bumps `updated`, and
    appends `log` to the end of the file (the ## Log section)."""
    path = Path(path)
    text = path.read_text()
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        sys.exit(f"error: {path} has no front matter")
    lines = m.group(1).splitlines()
    kv.setdefault("updated", datetime.now().strftime("%Y-%m-%d"))
    for k, v in kv.items():
        i = next((i for i, l in enumerate(lines) if re.match(rf"{re.escape(k)}\s*:", l)), None)
        if i is not None:
            lines[i] = f"{k}: {v}"
            continue
        j = next((i for i, l in enumerate(lines) if re.match(rf"{re.escape(after)}\s*:", l)), None)
        if j is None or k == "updated":
            lines.append(f"{k}: {v}")
        else:
            lines.insert(j + 1, f"{k}: {v}")
    body = text[m.end():]
    if log:
        body = body.rstrip("\n") + f"\n- {datetime.now().strftime('%Y-%m-%d')} {log}\n"
    path.write_text("---\n" + "\n".join(lines) + "\n---" + body)


def set_mode(p, fdir, mode, reason=None):
    st = read_state(fdir)
    old = st.get("mode")
    rounds = max_rounds_for(p, mode)
    done = int(st.get("review_round") or 0)
    if done:  # switching mid-review always leaves at least one more round
        rounds = max(rounds, done + 1)
    set_front_matter(fdir / "state.md", mode=mode, max_rounds=rounds,
                     log=None if old == mode else f"{st.get('phase', 'spec')}: mode {old or 'unset'} → {mode}"
                     + (f" ({reason})" if reason else ""))
    if old != mode:
        emit(fdir, "mode", mode=mode, previous=old, reason=reason)
    return {"mode": mode, "previous": old, "max_rounds": rounds}


def cmd_mode(args):
    """mode --default | mode <slug> [lean|full] [--reason text]"""
    p = need_paths()
    if not args or args[0] == "--default":
        print(json.dumps({"mode": default_mode(p),
                          "max_rounds": {m: max_rounds_for(p, m) for m in MODES}}))
        return
    fdir = feature_dir(args[0])
    if not (fdir / "state.md").exists():
        sys.exit(f"error: no state.md at {fdir}")
    reason = args[args.index("--reason") + 1] if "--reason" in args[:-1] else None
    want = next((a for a in args[1:] if a in MODES), None)
    if not want:
        st = read_state(fdir)
        print(json.dumps({"mode": feature_mode(st), "max_rounds": int(st.get("max_rounds") or 0) or None}))
        return
    print(json.dumps(set_mode(p, fdir, want, reason)))


def feature_for_worktree(brain, top):
    """The feature whose worktree is `top`: by the recorded (local) worktree path, else, for a
    feature started on another machine, by the worktree's branch (then recorded locally)."""
    top = os.path.realpath(top)
    feats = sorted(Path(brain, "features").glob("*/state.md"))
    for sf in feats:
        wt = read_state(sf.parent).get("worktree")
        if wt and os.path.realpath(wt) == top:
            return sf.parent.name
    if os.path.realpath(Path(brain).parent) == top:
        return None  # the main checkout is never a feature worktree
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=top).stdout.strip()
    hits = [sf.parent for sf in feats if branch and read_state(sf.parent).get("branch") == branch]
    if len(hits) == 1:
        wt = read_state(hits[0]).get("worktree")
        if not wt or not Path(wt).is_dir():
            write_local_state(hits[0], worktree=top)
            return hits[0].name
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
                 terminal=os.environ.get("HC_TERMINAL_ID"), cwd=cwd, source=data.get("source"),
                 transcript=data.get("transcript_path"))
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
    if ev == "UserPromptSubmit":
        # The person answered: the wait that started at the last turn_end ends here (human time).
        emit(fdir, "prompt", session_id=sid)
        return
    if ev == "Stop":
        # Before the conductor ends its turn: if nothing is running, nobody is being asked anything,
        # and the feature has a next action, block once and hand it the ground truth.
        if not data.get("stop_hook_active"):
            stat = compute_status(fdir)
            if stat.get("phase") in ("build", "review", "learn") and not stat["running"] and not stat["human"]:
                print(json.dumps({"decision": "block", "reason": (
                    f"factory: feature '{slug}' has work pending and no agent is running. "
                    f"Next: {stat['next']}. Do it now, or, if you are deliberately handing control to the "
                    f"user (a question, a gate), say so explicitly and stop again.")}))
                return
        # The turn really ends: from here until the next prompt, the feature waits on the person
        # (unless agents are still running; phase_times subtracts their time).
        emit(fdir, "turn_end", session_id=sid)
        return
    ti = data.get("tool_input") or {}
    if data.get("tool_name") == "AskUserQuestion":
        # A question dialog inside a turn: open until the person answers.
        if ev in ("PreToolUse", "PostToolUse"):
            emit(fdir, "ask", tool_use_id=data.get("tool_use_id"), session_id=sid,
                 status="open" if ev == "PreToolUse" else "answered")
        return
    if data.get("tool_name") == "SendMessage":
        # Continuing an earlier agent (retry, small fix brief): it is running again until its next stop.
        if ev == "PreToolUse" and ti.get("to"):
            emit(fdir, "agent_resume", tool_use_id=data.get("tool_use_id"), agent_id=ti.get("to"))
        return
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
        aid = data.get("agent_id")
        tp = data.get("transcript_path")  # the session's; the subagent's sits next to it
        emit(fdir, "agent_start", agent_id=aid, agent_type=data.get("agent_type"),
             transcript=str(Path(tp[:-6]) / "subagents" / f"agent-{aid}.jsonl")
             if tp and tp.endswith(".jsonl") and aid else None)
    elif ev == "SubagentStop":
        aid = data.get("agent_id") or "unknown"
        report = None
        msg = handback_report(data.get("agent_transcript_path")) or data.get("last_assistant_message")
        if msg:
            adir = fdir / "agents"
            adir.mkdir(exist_ok=True)
            report = adir / f"{aid}.md"
            report.write_text(msg if isinstance(msg, str) else json.dumps(msg, indent=2))
        filed = file_review_report(fdir, aid, report)
        emit(fdir, "agent_stop", agent_id=aid, agent_type=data.get("agent_type"),
             transcript=data.get("agent_transcript_path"), report=str(report) if report else None,
             filed=str(filed) if filed else None)


def handback_report(transcript):
    """The agent's final report: the last SubagentHandback message in its transcript, else its last
    assistant text. last_assistant_message alone is unreliable (it can be a tool error)."""
    if not transcript:
        return None
    handback, text = None, None
    try:
        with open(transcript) as f:
            for raw in f:
                try:
                    msg = (json.loads(raw).get("message") or {})
                except ValueError:
                    continue
                content = msg.get("content")
                if msg.get("role") != "assistant" or not isinstance(content, list):
                    continue
                for b in content:
                    if b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
                        handback = (b.get("input") or {}).get("message") or handback
                    elif b.get("type") == "text" and b.get("text", "").strip():
                        text = b["text"]
    except OSError:
        return None
    return handback or text


REVIEW_ROLE = re.compile(r"^review r(\d+):\s*([a-z]+)", re.I)
REVIEWER_ALIASES = {"tests": "test", "arch": "architecture", "sec": "security", "prac": "practices",
                    "cons": "consistency"}


def role_of(fdir, aid):
    evs = read_events(fdir)
    tools = {e.get("tool_use_id") for e in evs if e["type"] == "agent_link" and e.get("agent_id") == aid}
    return next((e.get("role") or "" for e in evs if e["type"] == "agent_launch" and e.get("tool_use_id") in tools), "")


def file_review_report(fdir, aid, report):
    """A reviewer launched as `review r<N>: <name>` has its report saved verbatim to
    review/round-N/<name>.md, and the approver's to verdict.md, so no report depends on the
    conductor remembering to save it. Fix-round implementers are not filed."""
    if not report:
        return None
    m = REVIEW_ROLE.match(role_of(fdir, aid))
    if not m:
        return None
    n, name = int(m.group(1)), m.group(2).lower()
    name = REVIEWER_ALIASES.get(name, name)
    text = report.read_text(errors="replace")
    rdir = fdir / "review" / f"round-{n}"
    if name == "combined":
        # Lean mode: the report, then (now or when continued with the specialists' reports) the verdict.
        vm = re.search(r"^\s*#\s*Round\s+\d+\s+verdict:", text, re.M)
        head, verdict = (text[:vm.start()], text[vm.start():].lstrip()) if vm else (text, None)
        rdir.mkdir(parents=True, exist_ok=True)
        out = None
        if re.search(r"^##\s*Reviewer", head, re.M | re.I):
            out = rdir / "combined.md"
            out.write_text(head.rstrip() + "\n")
        if verdict:
            out = rdir / "verdict.md"
            out.write_text(verdict if verdict.endswith("\n") else verdict + "\n")
        return out
    if name == "approver":
        if not re.match(r"\s*#\s*Round\s+\d+\s+verdict:", text):
            return None
        name = "verdict"
    elif name == "fix" or not re.search(r"^##\s*Reviewer", text, re.M | re.I):
        return None
    out = fdir / "review" / f"round-{n}" / f"{name}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text if text.endswith("\n") else text + "\n")
    return out


# ---------------------------------------------------------------- review round: context pack + reviewers

GENERATED_RE = re.compile(r"(\.pb\.go|_pb2(_grpc)?\.pyi?|\.pb\.(ts|js)|\.gen\.\w+|_generated\.\w+|(^|/)generated/|"
                          r"(^|/)vendor/|(^|/)node_modules/|\.lock$|-lock\.(json|yaml)$|(^|/)go\.sum$|\.min\.(js|css)$|"
                          r"(^|/)dist/)")
DEP_MANIFEST_RE = re.compile(r"(^|/)(go\.mod|go\.sum|Cargo\.toml|Cargo\.lock|package\.json|package-lock\.json|"
                             r"pnpm-lock\.yaml|yarn\.lock|requirements[^/]*\.txt|pyproject\.toml|poetry\.lock|"
                             r"Gemfile(\.lock)?|pom\.xml|build\.gradle(\.kts)?)$")
TRIGGERS = {
    "api": [(re.compile(r"\.proto$|(^|/)buf(\.gen|\.work)?\.yaml$|(openapi|swagger)[^/]*\.(ya?ml|json)$", re.I),
             "API contract files")],
    "infra": [(re.compile(r"\.(tf|tfvars|hcl)$|(^|/)Chart\.yaml$|(^|/)(charts|helm|k8s|kubernetes|manifests|deploy)/|"
                          r"kustomization\.ya?ml$|(^|/)Dockerfile[^/]*$|docker-compose[^/]*\.ya?ml$|"
                          r"(^|/)\.github/workflows/|\.gitlab-ci\.yml$", re.I), "infrastructure or CI files")],
    "ui": [(re.compile(r"\.(tsx|jsx|vue|svelte|css|scss|sass|less|html)$", re.I), "frontend UI files")],
    "ux": [(re.compile(r"\.(tsx|jsx|vue|svelte|html)$|(^|/)(cmd|cli|commands?)/|(^|/)cli\.\w+$", re.I),
            "a user-facing surface (CLI or UI)")],
    "security": [(re.compile(r"auth|login|token|secret|passw|credential|crypto|cert|tls|session|permission|rbac|"
                             r"(^|/)acl|polic|iam|oauth|jwt|saml|sanitiz|upload", re.I), "security-sensitive paths"),
                 (DEP_MANIFEST_RE, "dependency changes")],
}
SECURITY_LINES_RE = re.compile(
    r"passw|secret|api[_-]?key|private[_-]?key|bearer|\bjwt\b|crypto|hmac|\bmd5\b|\bsha1\b|exec\.Command|os/exec|"
    r"subprocess|child_process|\beval\(|innerHTML|dangerouslySetInnerHTML|\bSELECT\b.+\bFROM\b|\.(Query|Exec)\(|"
    r"yaml\.load\(|pickle\.loads|\bunsafe\b|http\.(Get|Post)\(|requests\.(get|post)\(|filepath\.Join|os\.(Open|Create)\(|"
    r"chmod|0o?777|InsecureSkipVerify|verify\s*=\s*False", re.I)
IAM_LINES_RE = re.compile(r"\biam\b|polic|\brole\b|security_group|ingress|egress|\bsecret|kms|cidr", re.I)
UX_LINES_RE = re.compile(r"(fmt\.(Print|Fprint|Errorf)|console\.(log|error)|println!|eprintln!|print\(|"
                         r"\.(String|Bool|Int)Var\(|flag\.|cobra|clap|argparse|status\.Error\()", re.I)
GENERIC_STEMS = {"index", "main", "mod", "lib", "init", "__init__", "utils", "util", "types", "test", "tests",
                 "helpers", "common", "config", "constants", "errors", "doc", "readme", "app", "server", "client"}
REVIEWER_AGENTS = {"combined": "factory:combined-reviewer", "checklist": "factory:checklist-reviewer",
                   "architecture": "factory:architecture-reviewer", "practices": "factory:practices-reviewer",
                   "security": "factory:security-reviewer", "api": "factory:api-reviewer",
                   "ux": "factory:ux-reviewer", "ui": "factory:ui-reviewer", "infra": "factory:infra-reviewer"}


def size_tier(lines, files):
    return "small" if lines <= 150 and files <= 8 else "medium" if lines <= 600 else "large"


def diff_triggers(files, added_lines):
    """Specialist reviewers a diff calls for, each with the reasons (paths and added-line heuristics)."""
    trig = {}
    for name, rules in TRIGGERS.items():
        for rx, why in rules:
            hits = [f for f in files if rx.search(f) and not GENERATED_RE.search(f)]
            if hits:
                trig.setdefault(name, []).append(f"{why}: " + ", ".join(hits[:4]) + (" …" if len(hits) > 4 else ""))
    sec = sorted({m.group(0).lower() for l in added_lines for m in [SECURITY_LINES_RE.search(l)] if m})
    if sec:
        trig.setdefault("security", []).append("added code uses " + ", ".join(sec[:6]))
    if "ux" not in trig and any(UX_LINES_RE.search(l) for l in added_lines):
        trig["ux"] = ["added code prints output, defines flags or returns user-facing errors"]
    return trig


def previous_rescope(fdir, n):
    """Full mode, round ≥ 2: the reviewers the previous verdict asked to re-run."""
    try:
        vt = (Path(fdir) / "review" / f"round-{n - 1}" / "verdict.md").read_text()
    except OSError:
        return None
    m = re.search(r"^##\s+Re-review scope[^\n]*\n(.*?)(?=^##\s|\Z)", vt, re.M | re.S)
    if not m:
        return None
    text = m.group(1).lower()
    names = [k for k in REVIEWER_AGENTS if k != "combined" and re.search(rf"\b{k}\b", text)]
    for old, new in (("consistency", "checklist"), ("test", "checklist"), ("spec", "checklist")):
        if re.search(rf"\b{old}", text) and new not in names:
            names.append(new)
    return names


def select_reviewers(mode, n, tier, trig, has_new_files, rescope, last_round):
    """[(name, why)] for a round. Lean: one combined reviewer plus triggered specialists. Full: scaled by
    size and risk, with consistency/tests/spec merged into the checklist reviewer."""
    sel = []
    if mode == "lean":
        sel.append(("combined", "lean mode: architecture, consistency, practices, tests and spec in one pass"))
        for s in ("security", "api", "ux", "ui", "infra"):
            if s in trig:
                sel.append((s, "; ".join(trig[s])))
        return sel
    if n >= 2 and rescope is not None:
        for s in rescope:
            sel.append((s, "re-review scope of the previous verdict"))
        for s in ("practices",):  # the approver always re-runs practices; checklist covers consistency
            if s not in rescope:
                sel.append((s, "always re-run on fixes"))
        if "checklist" not in [x[0] for x in sel]:
            sel.append(("checklist", "consistency is always re-run on fixes" +
                        ("; its spec pass covers the full range in the last round" if last_round else "")))
        for s in ("security", "api", "ux", "ui", "infra"):
            if s in trig and s not in [x[0] for x in sel]:
                sel.append((s, "the fixes touch: " + "; ".join(trig[s])))
        return sel
    sel.append(("checklist", "always: consistency, tests and spec compliance"))
    sel.append(("practices", "always: correctness and stack best practices"))
    if tier != "small" or has_new_files:
        sel.append(("architecture", f"{tier} diff" + ("; adds files" if has_new_files else "")))
    if "security" in trig or tier == "large":
        sel.append(("security", "; ".join(trig.get("security", [])) or "large diff"))
    for s in ("api", "ux", "ui", "infra"):
        if s in trig:
            sel.append((s, "; ".join(trig[s])))
    return sel


def related_code(wt, files, limit=40):
    """Files outside the diff that reference a changed file's name: where a reviewer looks for callers."""
    out, seen = [], set(files)
    for f in files:
        stem = Path(f).stem.split(".")[0]
        if len(stem) < 4 or stem.lower() in GENERIC_STEMS:
            continue
        r = git("grep", "-l", "-w", "-I", "--", stem, cwd=wt)
        for hit in r.stdout.splitlines()[:12]:
            if hit not in seen and not GENERATED_RE.search(hit):
                seen.add(hit)
                out.append((hit, stem))
        if len(out) >= limit:
            break
    return out[:limit]


def project_stacks(brain):
    """Lower-case stack names from project.md → Stacks & layout (first table column)."""
    try:
        text = (Path(brain) / "project.md").read_text()
    except OSError:
        return set()
    m = re.search(r"^##\s+Stacks[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    rows = [l.split("|")[1].strip().lower() for l in (m.group(1) if m else "").splitlines()
            if l.startswith("|") and not re.match(r"^\|\s*(-|stack\b)", l, re.I)]
    return {re.sub(r"[^a-z]", "", r.split()[0]) for r in rows if r}


def review_learnings(path, stacks=None, limit=8):
    """Learnings entries (## rule + bullets) that apply to review; with `stacks` (global learnings),
    only those for the project's stacks or `any`."""
    try:
        text = Path(path).read_text()
    except OSError:
        return []
    blocks = re.split(r"(?m)^(?=## )", re.sub(r"<!--.*?-->", "", text, flags=re.S))
    out = []
    for b in blocks:
        if not b.startswith("## ") or not re.search(r"applies to:.*review", b, re.I):
            continue
        if stacks is not None:
            sm = re.search(r"^-\s*Stacks?:\s*(.+)$", b, re.M | re.I)
            tags = set(re.findall(r"[a-z]+", sm.group(1).lower())) if sm else {"any"}
            if not tags & (stacks | {"any"}):
                continue
        out.append(b.strip())
    return out[:limit]


def cmd_review_round(args):
    """review-round <slug> [N]: write review/round-N/{context.md,diff.patch,round.json} and print which
    reviewers to launch for the feature's mode."""
    if not args:
        sys.exit("usage: review-round <slug> [N]")
    p = need_paths()
    fdir = feature_dir(args[0])
    st = read_state(fdir)
    wt = st.get("worktree")
    if not wt or not Path(wt).is_dir():
        sys.exit("error: the feature has no worktree on this machine (state.local.md)")
    rdir = fdir / "review"
    done = [int(re.sub(r"\D", "", d.name) or 0) for d in rdir.glob("round-*")] if rdir.is_dir() else []
    n = int(args[1]) if len(args) > 1 and args[1].isdigit() else \
        max([0] + [x for x in done if (rdir / f"round-{x}" / "verdict.md").exists()]) + 1
    mode = feature_mode(st)
    head = git("rev-parse", "HEAD", cwd=wt).stdout.strip()
    base = st.get("base") or git("merge-base", "HEAD", base_ref(p["MAIN_ROOT"], st.get("target") or None)[0],
                                 cwd=wt).stdout.strip()
    prev = {}
    try:
        prev = json.loads((rdir / f"round-{n - 1}" / "round.json").read_text()) if n > 1 else {}
    except (OSError, ValueError):
        pass
    start = prev.get("head") or base
    rng, full = f"{start}..{head}", f"{base}..{head}"
    max_rounds = int(st.get("max_rounds") or DEFAULT_ROUNDS[mode])

    numstat = git("diff", "--numstat", rng, cwd=wt).stdout.splitlines()
    status = dict(reversed(l.split("\t", 1)) for l in git("diff", "--name-status", "--no-renames", rng,
                                                           cwd=wt).stdout.splitlines() if "\t" in l)
    files, add, dele, rows = [], 0, 0, []
    for l in numstat:
        a, d, f = (l.split("\t", 2) + ["", "", ""])[:3]
        files.append(f)
        gen = bool(GENERATED_RE.search(f))
        if not gen:
            add += int(a) if a.isdigit() else 0
            dele += int(d) if d.isdigit() else 0
        rows.append(f"| {status.get(f, 'M')} | `{f}` | +{a} −{d}{' (generated)' if gen else ''} |")
    patch = git("diff", rng, cwd=wt).stdout
    added = [l[1:] for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++")]
    tier = size_tier(add + dele, len([f for f in files if not GENERATED_RE.search(f)]))
    trig = diff_triggers(files, added)
    new_files = any(status.get(f) == "A" and not re.search(r"(_test\.|\.test\.|\.spec\.|/tests?/)", f)
                    for f in files if not GENERATED_RE.search(f))
    rescope = previous_rescope(fdir, n) if mode == "full" else None
    reviewers = select_reviewers(mode, n, tier, trig, new_files, rescope, n >= max_rounds - 1)
    if "infra" in [r for r, _ in reviewers] and any(IAM_LINES_RE.search(l) for l in added):
        trig.setdefault("infra_opus", ["IAM, policies, network rules or secrets changed"])

    out_dir = rdir / f"round-{n}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "diff.patch").write_text(patch)
    commits = git("log", "--format=- %h %s", rng, cwd=wt).stdout.strip()
    brain = Path(p["BRAIN"])
    brain_files = [str(brain / f) for f in ("project.md", "architecture.md", "conventions.md", "abstractions.md",
                                            "learnings.md") if (brain / f).exists()]
    if (brain / "decisions").is_dir() and any((brain / "decisions").iterdir()):
        brain_files.append(str(brain / "decisions") + "/")
    lessons = review_learnings(brain / "learnings.md") + \
        review_learnings(Path(p["GLOBAL"]) / "learnings.md", stacks=project_stacks(brain))
    rel = related_code(wt, [f for f in files if status.get(f) != "D"])
    ctx = [f"# Review context: round {n} ({mode} mode)", "",
           "Built once per round by `factory.py review-round` and shared by every reviewer. Start here: read",
           "`diff.patch` instead of re-running `git diff`, and explore beyond these files only as far as a",
           "finding needs.", "",
           f"- Worktree: `{wt}`",
           f"- Diff range for this round: `{rng}`" + (f" (fixes since round {n - 1})" if n > 1 else ""),
           f"- Full feature range: `{full}`",
           f"- Diff: `{out_dir / 'diff.patch'}` · {len(files)} files, +{add} −{dele} (excluding generated) · {tier}",
           f"- Checks: `{out_dir / 'checks.md'}`",
           f"- Round {n} of at most {max_rounds}", "",
           "## Commits in range", "", commits or "(none)", "",
           "## Changed files", "", "| status | file | lines |", "|---|---|---|", *rows, "",
           "## Related code (references a changed file's name; not in the diff)", "",
           *([f"- `{h}` (mentions `{s}`)" for h, s in rel] or ["(none found)"]), "",
           "## Brain", "", *[f"- `{b}`" for b in brain_files], "",
           "## Learnings that apply to review", "", *(lessons or ["(none)"]), "",
           "## Risk triggers", "",
           *([f"- {k}: " + "; ".join(v) for k, v in trig.items()] or ["(none)"]), ""]
    (out_dir / "context.md").write_text("\n".join(ctx))
    res = {"round": n, "mode": mode, "max_rounds": max_rounds, "last_round": n >= max_rounds,
           "worktree": wt, "range": rng, "full_range": full, "head": head,
           "stats": {"files": len(files), "added": add, "deleted": dele, "tier": tier},
           "triggers": trig,
           "reviewers": [{"name": r, "agent": REVIEWER_AGENTS[r], "why": why,
                          **({"model": "opus"} if r == "infra" and "infra_opus" in trig else {})}
                         for r, why in reviewers],
           "context": str(out_dir / "context.md"), "diff": str(out_dir / "diff.patch")}
    (out_dir / "round.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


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
            if f.name in ("verdict.md", "checks.md", "context.md"):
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
    launches, links, starts, stops, woke = [], {}, {}, {}, {}
    for i, e in enumerate(evs):  # woke/stop positions: event order, since timestamps tie within a second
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
            starts.setdefault(e["agent_id"], {"ts": e["ts"], "type": e.get("agent_type"), "ctx": dict(ctx),
                                              "transcript": e.get("transcript")})
            woke[e["agent_id"]] = woke.get(e["agent_id"], []) + [i]
        elif t == "agent_resume" and e.get("agent_id"):
            woke[e["agent_id"]] = woke.get(e["agent_id"], []) + [i]
        elif t == "agent_stop" and e.get("agent_id"):
            stops[e["agent_id"]] = {**e, "ctx": dict(ctx), "_i": i}

    claimed = {links[l["tool"]] for l in launches if l["tool"] in links}

    def status(aid, stop):
        # Done after its last stop, unless it was woken again (SendMessage) after that stop.
        if not stop:
            return "running"
        return "running" if any(i > stop["_i"] for i in woke.get(aid, [])) else "done"

    def resumes(aid):
        return sum(1 for e in evs if e["type"] == "agent_resume" and e.get("agent_id") == aid)

    def transcript(aid, stop):
        return (stop or {}).get("transcript") or (starts.get(aid) or {}).get("transcript")

    out = []
    for l in launches:
        aid = links.get(l["tool"])
        if aid is None:  # not linked yet: pair with the oldest unclaimed start of its type
            aid = next((a for a, st in starts.items() if a not in claimed and st["type"] == l["type"]), None)
            if aid:
                claimed.add(aid)
        stop = stops.get(aid) if aid else None
        st = status(aid, stop) if aid else "running"
        out.append({"id": aid, "role": l["role"], "type": l["type"],
                    "status": st, "started": l["started"],
                    "ended": stop["ts"] if stop and st == "done" else None,
                    "report": stop.get("report") if stop else None,
                    "transcript": transcript(aid, stop) if aid else None, "ctx": l["ctx"],
                    "resumes": resumes(aid) if aid else 0})
    # Agents with no launch in this feature's log (e.g. started before the session was bound).
    for aid in [a for a in list(starts) + list(stops) if a not in claimed]:
        if aid in claimed:
            continue
        claimed.add(aid)
        st, stop = starts.get(aid), stops.get(aid)
        typ = (st or {}).get("type") or (stop or {}).get("agent_type")
        stt = status(aid, stop)
        out.append({"id": aid, "role": typ or "helper", "type": typ or "helper",
                    "status": stt,
                    "started": st["ts"] if st else None,
                    "ended": stop["ts"] if stop and stt == "done" else None,
                    "report": stop.get("report") if stop else None,
                    "transcript": transcript(aid, stop),
                    "ctx": (st or stop)["ctx"], "resumes": resumes(aid)})
    # Agents with no launch used to be appended at the end; order everything by when it ran.
    out.sort(key=lambda a: a["started"] or a["ended"] or "")
    return out


SIDE_TYPES = ("Explore", "general-purpose", "claude-code-guide", "helper", "web-fetch")


def is_side(a):
    """Research and helper agents that answer a step rather than being a step: drawn at the side of
    the step they ran during. Explore/general-purpose agents are the main work in spec and design."""
    typ = a.get("type") or "helper"
    if typ == "helper":
        return True
    return typ in SIDE_TYPES and (a.get("ctx") or {}).get("phase") not in ("spec", "design", "plan")


def merge_ivs(ivs):
    """Union of [start, end] intervals (epoch seconds), sorted and non-overlapping."""
    out = []
    for s0, e0 in sorted(x for x in ivs if x[1] > x[0]):
        if out and s0 <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e0)
        else:
            out.append([s0, e0])
    return out


def subtract_ivs(a, b):
    """Merged intervals `a` minus merged intervals `b`."""
    out = []
    for s0, e0 in a:
        cur = s0
        for bs, be in b:
            if be <= cur or bs >= e0:
                continue
            if bs > cur:
                out.append([cur, bs])
            cur = max(cur, be)
        if cur < e0:
            out.append([cur, e0])
    return out


def measure_ivs(ivs, lo=None, hi=None):
    return sum(max(0.0, min(e0, hi if hi is not None else e0) - max(s0, lo if lo is not None else s0))
               for s0, e0 in ivs)


def human_waits(evs, agents, now_iso):
    """When the feature was waiting on the person, from hook-recorded events: a turn's end until the next
    prompt, an open question dialog, and a gate waiting for approval (the only source for features
    recorded before turn tracking). Time when any agent was running is the factory's, not the person's.
    Returns (merged intervals, gate-only intervals, tracked: whether turns were recorded)."""
    def ts(x):
        return datetime.fromisoformat(x).timestamp()
    now_t = ts(now_iso)
    waits, gates, asks, gate_open = [], [], {}, {}
    turn_end, tracked = None, False
    for e in evs:
        typ = e["type"]
        if typ == "turn_end":
            turn_end, tracked = ts(e["ts"]), True  # the latest turn end before the next prompt counts
        elif typ == "prompt":
            tracked = True
            if turn_end is not None:
                waits.append((turn_end, ts(e["ts"])))
            turn_end = None
        elif typ == "ask":
            if e.get("status") == "open":
                asks[e.get("tool_use_id")] = ts(e["ts"])
            elif e.get("tool_use_id") in asks:
                waits.append((asks.pop(e.get("tool_use_id")), ts(e["ts"])))
        elif typ == "gate":
            ph = e.get("phase")
            if e.get("status") == "waiting":
                gate_open.setdefault(ph, ts(e["ts"]))
            elif ph in gate_open:
                gates.append((gate_open.pop(ph), ts(e["ts"])))
    # Still waiting now.
    waits += [(s0, now_t) for s0 in [turn_end] + list(asks.values()) if s0 is not None]
    gates += [(s0, now_t) for s0 in gate_open.values()]
    busy = merge_ivs((ts(a["started"] or a["ended"]), ts(a["ended"]) if a.get("ended") else now_t)
                     for a in agents if a.get("started") or a.get("ended"))
    human = subtract_ivs(merge_ivs(waits + gates), busy)
    return human, subtract_ivs(merge_ivs(gates), busy), tracked


def phase_times(evs, agents, phase, now_iso):
    """Wall time per phase (first start → last done, or now while active), the time agents of the
    phase were running (union of their intervals), the person's time (waiting on them: between turns,
    in question dialogs, at gates; `gates` is the approvals part) and active_time (wall − person).
    `active` says whether the phase is the current one."""
    def ts(x):
        return datetime.fromisoformat(x).timestamp()
    out, starts, ends = {}, {}, {}
    for e in evs:
        if e["type"] == "phase" and e.get("phase") in PHASES:
            if e.get("status") == "start":
                starts.setdefault(e["phase"], e["ts"])
            elif e.get("status") == "done":
                ends[e["phase"]] = e["ts"]
    first = evs[0]["ts"] if evs else None
    if first and "spec" not in starts and phase in PHASES:
        starts["spec"] = first
    human, gates, tracked = human_waits(evs, agents, now_iso)
    for i, ph in enumerate(PHASES):
        a = starts.get(ph)
        if not a:
            continue
        b = ends.get(ph) or next((starts[q] for q in PHASES[i + 1:] if q in starts), None)
        if not b:
            b = now_iso if ph == phase else None
        if not b:
            continue
        busy = measure_ivs(merge_ivs((ts(x["started"] or x["ended"]), ts(x["ended"] or now_iso)) for x in agents
                                     if (x.get("ctx") or {}).get("phase") == ph and (x["started"] or x["ended"])))
        wall = int(ts(b) - ts(a))
        yours = int(measure_ivs(human, ts(a), ts(b)))
        out[ph] = {"start": a, "end": b, "wall": wall, "agents": int(busy), "human": yours,
                   "gates": int(measure_ivs(gates, ts(a), ts(b))), "active_time": max(0, wall - yours),
                   "active": not ends.get(ph) and ph == phase}
    end = ends.get("learn") if phase == "done" else now_iso
    total = int(ts(end) - ts(first)) if first and end else 0
    yours = int(measure_ivs(human, ts(first), ts(end))) if first and end else 0
    return {"total": total, "human": yours, "active_time": max(0, total - yours),
            "gates": int(measure_ivs(gates, ts(first), ts(end))) if first and end else 0,
            "tracked": tracked, "start": first, "end": end, "phases": out}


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
                     transcript=agent.get("transcript"), started=agent.get("started"), ended=agent.get("ended"),
                     model=agent.get("model"), usage=agent.get("usage"))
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

    by_phase, side = {}, []
    for i, a in enumerate(agents):
        a["_i"] = i
        if is_side(a):
            side.append(a)
        else:
            by_phase.setdefault((a.get("ctx") or {}).get("phase", "spec"), []).append(a)
    gate_ts = {}
    for e in evs:
        if e["type"] == "gate":
            gate_ts.setdefault(e.get("phase"), [e["ts"], e["ts"]])[1] = e["ts"]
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

        def conductor_slice(sl):
            # Lean mode: the conductor builds the slice in its session; its state comes from slice events.
            s = {"done": "done", "start": "running", "failed": "running", "deviation": "waiting"}.get(sl["status"], "pending")
            c = col(f"build-s{sl['id']}", "next" if s == "pending" else "conductor")
            return node(c, f"slice-{sl['id']}", f"slice {sl['id']}: {sl['name'].lower()}", "agent", s,
                        sub="next" if s == "pending" else "conductor")
        if feature_mode(st) == "lean":
            for sl in slices:
                if sl["id"] == "0":
                    chain.append((conductor_slice(sl), None))
            for k, a in enumerate(b_ags):
                c = col(f"build-{k}", "tests" if "test-writer" in (a.get("type") or "") else "agent")
                chain.append((node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a), a))
            for sl in slices:
                if sl["id"] != "0":
                    chain.append((conductor_slice(sl), None))
            used = {sl["id"] for sl in slices}
        for k, a in enumerate(b_ags if not used else []):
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
    round_mode = {int(e.get("n") or 0): e.get("mode") for e in evs if e["type"] == "round" and e.get("status") == "start"}
    lean_fix = {}
    for e in evs:
        if e["type"] == "fix":
            lean_fix[int(e.get("n") or 0)] = e.get("status")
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
        lean_round = (round_mode.get(n) or feature_mode(st)) == "lean"
        comb = [a for a in revs if "combined" in (a.get("type") or "")]
        if appr:
            aid = node(c2, f"a{appr[-1]['_i']}", "approver", "agent", ag_status(appr[-1]), appr[-1],
                       sub=verdicts.get(n))
        elif lean_round:  # the combined reviewer decides (continued for it when specialists ran)
            vs = "done" if verdicts.get(n) else \
                "running" if comb and comb[-1].get("resumes") and comb[-1]["status"] == "running" else "pending"
            aid = node(c2, f"verd-{n}", "verdict", "agent", vs, sub=verdicts.get(n) or "combined reviewer")
        else:
            aid = node(c2, f"appr-{n}", "approver", "agent", "pending", sub="next")
        link(ids, aid, "findings")
        prev = [aid]
        v = verdicts.get(n)
        # What the fix follows: the verdict, or after an escalation the human's
        # answer to it, so the chain reads verdict → You → fix instead of an edge
        # from the verdict skipping over (and drawn through) the You column.
        fix_from = aid
        if v == "ESCALATE":
            # A column of its own, after the decision: in the decision's column the
            # verdict → You edge is a same-column "backwards" arc, which the renderer
            # draws from one node's bottom to the other's, straight through You.
            # Answered once the round's fix has started or a later round exists.
            answered = bool(fix) or bool(lean_round and lean_fix.get(n)) or any(k > n for k in verdicts)
            ce = col(f"r{n}-esc", "you")
            hid = node(ce, f"esc-{n}", "You", "gate", "done" if answered else "waiting", sub="escalation")
            link(aid, hid, "questions")
            fix_from = hid
            prev = [hid]  # with no fix, the next round follows the answer, not the verdict
        for f in fix:
            c3 = col(f"r{n}-fix", "fix")
            fid = node(c3, f"a{f['_i']}", "fixer", "agent", ag_status(f), f, sub="implementer")
            link(fix_from, fid, "answers" if fix_from != aid else "fix brief")
            prev = [fid]
        if lean_round and not fix and lean_fix.get(n):
            c3 = col(f"r{n}-fix", "fix")
            fid = node(c3, f"fix-{n}", "fixer", "agent", "done" if lean_fix[n] == "done" else "running",
                       sub="conductor")
            link(fix_from, fid, "answers" if fix_from != aid else "fix brief")
            prev = [fid]

    # learn
    learn_on = pstat.get("learn") in ("active", "waiting", "done") or any(v == "DONE" for v in verdicts.values())
    if learn_on:
        lane.update(id="learn", label="Learn")
        c = col("learn", "Learn")
        ids = [node(c, f"a{a['_i']}", _short(a), "agent", ag_status(a), a) for a in by_phase.get("learn", [])]
        g = node(c, "gate-learn", "You", "gate", gate_status("learn"), sub="promote learnings")
        link(prev, ids or g, "verdicts + inbox")
        link(ids, g, "candidates")

    # Side agents: placed in the column of the step they ran during, with arrows out and back.
    steps = []  # (start, end, column, node id) for every main node with a time
    for c in cols:
        for n in c["nodes"]:
            if n["kind"] == "agent" and (n.get("started") or n.get("ended")):
                steps.append((n.get("started") or n["ended"], n.get("ended") or "9999", c, n["id"]))
            elif n["kind"] == "gate":
                ph = n["id"].removeprefix("gate-")
                if ph in gate_ts:
                    steps.append((gate_ts[ph][0], gate_ts[ph][1], c, n["id"]))
    steps.sort(key=lambda x: x[0])
    for a in side:
        t0 = a.get("started") or a.get("ended") or ""
        inside = [x for x in steps if x[0] <= t0 <= x[1]]
        before = [x for x in steps if x[0] <= t0]
        anchor = (inside or before or steps or [None])[-1]
        if not anchor:
            continue
        _, _, c, aid = anchor
        label = "helper" if (a.get("type") or "helper") == "helper" else _short(a)
        nid = node(c, f"a{a['_i']}", label, "agent", ag_status(a), a,
                   sub=None if label != "helper" else "internal")
        c["nodes"][-1]["side"] = aid
        edges.append({"from": aid, "to": nid, "label": None, "side": True})
        edges.append({"from": nid, "to": aid, "label": None, "side": True})
    for a in agents:
        a.pop("_i", None)
    return {"columns": [c for c in cols if c["nodes"]], "edges": edges}



# ---------------------------------------------------------------- tokens and models

TOKEN_KEYS = ("input", "cache_write", "cache_read", "output")


def claude_home():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def model_label(m):
    """claude-opus-5-5 → opus 5.5; claude-haiku-4-5-20251001 → haiku 4.5."""
    if not m:
        return None
    m = re.sub(r"^claude-", "", m)
    m = re.sub(r"-\d{8}$", "", m)
    mm = re.match(r"([a-z]+)-(\d+)(?:-(\d+))?", m)
    return f"{mm.group(1)} {mm.group(2)}{'.' + mm.group(3) if mm.group(3) else ''}" if mm else m


# API list prices in USD per million tokens: (input, output, cache read). Cache writes are 1.25x input
# for the 5-minute TTL and 2x for the 1-hour TTL; fast mode doubles every rate. Source: the claude-api
# skill's model table (cached 2026-11-03). Haiku 5.5's cache read rate is assumed at 0.1x input.
PRICES_AS_OF = "2026-11-03"
PRICES = {
    "fable-5-2": (8, 40, 0.20), "mythos-5-2": (8, 40, 0.20),
    "fable-5-1": (10, 50, 0.25), "mythos-5-1": (10, 50, 0.25),
    "fable-5": (10, 50, 1.0), "mythos-5": (10, 50, 1.0),
    "opus-5-5": (4, 20, 0.20), "opus-5": (5, 25, 0.5),
    "opus-4-8": (5, 25, 0.5), "opus-4-7": (5, 25, 0.5), "opus-4-6": (5, 25, 0.5),
    "sonnet-5-5": (2, 10, 0.10), "sonnet-5": (2, 10, 0.2), "sonnet-4-6": (3, 15, 0.3),
    "haiku-5-5": (0.10, 0.50, 0.01), "haiku-4-5": (1, 5, 0.1),
}
# Prompts above the threshold are billed at these rates instead.
LONG_PRICES = {"haiku-5-5": (100_000, (0.50, 2.50, 0.05))}
WINDOWS = {"haiku-4-5": 200_000}  # context window; every other current model has 1M


def model_key(m):
    """claude-opus-5-5[1m] / claude-haiku-4-5-20251001 → opus-5-5 / haiku-4-5."""
    m = re.sub(r"\[.*?\]$", "", re.sub(r"^claude-", "", m or ""))
    return re.sub(r"-\d{8}$", "", m)


def message_cost(model, u):
    """USD for one API response, split by token kind, or None when the model has no price."""
    key = model_key(model)
    rates = PRICES.get(key)
    if not rates:
        return None
    cc = u.get("cache_creation") or {}
    w1h = cc.get("ephemeral_1h_input_tokens") or 0
    w5 = (u.get("cache_creation_input_tokens") or 0) - w1h
    prompt = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
    long = LONG_PRICES.get(key)
    if long and prompt > long[0]:
        rates = long[1]
    k = (2 if u.get("speed") == "fast" else 1) / 1e6
    i, o, r = rates
    return {"input": (u.get("input_tokens") or 0) * i * k,
            "cache_write": (w5 * 1.25 * i + w1h * 2 * i) * k,
            "cache_read": (u.get("cache_read_input_tokens") or 0) * r * k,
            "output": (u.get("output_tokens") or 0) * o * k}


def transcript_usage(path, since=None):
    """Token totals, model, cost and peak context of one transcript, plus per-minute buckets (by
    model) so spend can be split by phase and drawn over time. A response split into several
    content blocks repeats its usage on every line, so lines are counted once per message id.
    `since` skips what a session did before it was bound to the feature."""
    tot = dict.fromkeys(TOKEN_KEYS, 0)
    seen, models, buckets, unpriced = set(), {}, {}, set()
    peak, cost, cw1h = 0, 0.0, 0
    try:
        with open(path) as f:
            for raw in f:
                if '"usage"' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                m = d.get("message") or {}
                u = m.get("usage")
                if m.get("role") != "assistant" or not isinstance(u, dict):
                    continue
                ts = d.get("timestamp") or ""
                if since and ts < since:
                    continue
                key = m.get("id") or d.get("uuid")
                if key in seen:
                    continue
                seen.add(key)
                model = m.get("model") or ""
                if model.startswith("<"):
                    continue
                toks = {"input": u.get("input_tokens") or 0, "cache_write": u.get("cache_creation_input_tokens") or 0,
                        "cache_read": u.get("cache_read_input_tokens") or 0, "output": u.get("output_tokens") or 0}
                for k2 in TOKEN_KEYS:
                    tot[k2] += toks[k2]
                cw1h += (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
                peak = max(peak, toks["input"] + toks["cache_write"] + toks["cache_read"])
                if model:
                    models[model] = models.get(model, 0) + 1
                c = message_cost(model, u)
                if c is None:
                    unpriced.add(model_label(model) or "unknown")
                    c = dict.fromkeys(TOKEN_KEYS, 0.0)
                cost += sum(c.values())
                b = buckets.setdefault((ts[:16], model_label(model) or "?"), {
                    "t": ts[:16], "model": model_label(model) or "?", "turns": 0,
                    **{f"t_{x}": 0 for x in TOKEN_KEYS}, **{f"c_{x}": 0.0 for x in TOKEN_KEYS}})
                b["turns"] += 1
                for x in TOKEN_KEYS:
                    b[f"t_{x}"] += toks[x]
                    b[f"c_{x}"] += c[x]
    except OSError:
        return None
    model = max(models, key=models.get) if models else None
    return {**tot, "turns": len(seen), "model": model, "model_label": model_label(model),
            "models": sorted(models), "cost": round(cost, 6), "cache_write_1h": cw1h, "peak_ctx": peak,
            "window": WINDOWS.get(model_key(model), 1_000_000) if model else None,
            "unpriced": sorted(unpriced), "buckets": sorted(buckets.values(), key=lambda b: b["t"])}


def cached_usage(fdir, path, since=None):
    """transcript_usage, cached in the feature dir by file size and mtime (the dashboard polls every 2s)."""
    try:
        stt = os.stat(path)
    except OSError:
        return None
    cfile = Path(fdir) / ".usage-cache.json"
    try:
        cache = json.loads(cfile.read_text())
    except (OSError, ValueError):
        cache = {}
    key = f"v2|{path}|{since or ''}"
    sig = [stt.st_size, stt.st_mtime]
    hit = cache.get(key)
    if hit and hit.get("sig") == sig:
        return hit["usage"]
    u = transcript_usage(path, since)
    if u is not None:
        cache = {k: v for k, v in cache.items() if k.startswith("v2|")}  # drop entries of older formats
        cache[key] = {"sig": sig, "usage": u}
        try:
            cfile.write_text(json.dumps(cache))
        except OSError:
            pass
    return u


def session_transcripts(evs):
    """{session_id: (transcript path, first bound ts)} for the sessions bound to the feature."""
    out = {}
    for e in evs:
        if e["type"] != "session" or not e.get("session_id"):
            continue
        sid = e["session_id"]
        path, since = out.get(sid, (None, e["ts"]))
        path = path or e.get("transcript")
        if not path:
            hits = list(claude_home().glob(f"projects/*/{sid}.jsonl"))
            path = str(hits[0]) if hits else None
        out[sid] = (path, since)
    return out


def add_usage(fdir, agents, evs):
    """Attach tokens and model to every agent; return the totals (agents, conductor sessions, all)."""
    sess = session_transcripts(evs)
    for a in agents:
        tr = a.get("transcript")
        if not tr and a.get("id"):  # running and recorded before agent_start carried the path
            for path, _ in sess.values():
                cand = Path(path[:-6]) / "subagents" / f"agent-{a['id']}.jsonl" if path else None
                if cand and cand.exists():
                    tr = str(cand)
                    break
        a["usage"] = cached_usage(fdir, tr) if tr else None
        a["model"] = (a["usage"] or {}).get("model_label")
    def total(items):
        t = dict.fromkeys(TOKEN_KEYS, 0)
        for u in items:
            for k in TOKEN_KEYS:
                t[k] += (u or {}).get(k) or 0
        return t
    conductor = [cached_usage(fdir, path, since) for path, since in sess.values() if path]
    ag = total(a["usage"] for a in agents)
    co = total(conductor)
    models = sorted({m for u in conductor if u for m in [u.get("model_label")] if m})
    return {"agents": ag, "conductor": {**co, "sessions": len(conductor), "models": models},
            "all": total([ag, co])}


def cost_report(fdir, agents, evs):
    """Where the money goes: cost and tokens globally, per model, per phase, per agent type and per
    agent (the conductor sessions count as one entity), plus cumulative cost over time. Each
    minute of spend is put in the phase that was active then, for agents and conductor alike."""
    # Spend after learn is done (PR, follow-up questions) goes in its own "done" bucket.
    marks = [(e["ts"], "done" if e.get("phase") == "learn" and e.get("status") == "done" else e.get("phase"))
             for e in evs if e["type"] == "phase" and e.get("phase")
             and (e.get("status") in ("start", "back") or (e.get("phase") == "learn" and e.get("status") == "done"))]

    # Every event carries the feature's mode at the time (features from before modes: full).
    mode_marks = []
    for e in evs:
        if e.get("mode") in MODES and (not mode_marks or mode_marks[-1][1] != e["mode"]):
            mode_marks.append((e["ts"], e["mode"]))

    def mode_at(t):
        cur = mode_marks[0][1] if mode_marks else "full"
        for ts, m in mode_marks:
            if ts[:16] <= t:
                cur = m
            else:
                break
        return cur

    def phase_at(t):
        cur = marks[0][1] if marks else "spec"
        for ts, ph in marks:
            if ts[:16] <= t:
                cur = ph
            else:
                break
        return cur

    zero = lambda: {**{f"t_{x}": 0 for x in TOKEN_KEYS}, **{f"c_{x}": 0.0 for x in TOKEN_KEYS}, "turns": 0}

    def add(acc, b):
        for k, v in b.items():
            if k in acc:
                acc[k] += v

    def fin(acc):
        t = {x: acc[f"t_{x}"] for x in TOKEN_KEYS}
        c = {x: round(acc[f"c_{x}"], 6) for x in TOKEN_KEYS}
        prompt = t["input"] + t["cache_write"] + t["cache_read"]
        return {"tokens": t, "cost_by_kind": c, "cost": round(sum(c.values()), 6), "turns": acc["turns"],
                "total_tokens": prompt + t["output"], "cache_hit": round(t["cache_read"] / prompt, 4) if prompt else None}

    ents = []
    sess = session_transcripts(evs)
    conductor = [cached_usage(fdir, path, since) for path, since in sess.values() if path]
    conductor = [u for u in conductor if u]
    if conductor:
        ents.append({"id": "conductor", "label": "conductor", "type": "conductor", "status": None,
                     "buckets": [b for u in conductor for b in u.get("buckets", [])],
                     "peak_ctx": max(u.get("peak_ctx") or 0 for u in conductor),
                     "window": max(u.get("window") or 0 for u in conductor) or None,
                     "model": ", ".join(sorted({u["model_label"] for u in conductor if u.get("model_label")})),
                     "unpriced": [m for u in conductor for m in u.get("unpriced", [])], "ctx_phase": None})
    for a in agents:
        u = a.get("usage") or {}
        ents.append({"id": a.get("id"), "label": a.get("role") or a.get("type") or "agent",
                     "type": (a.get("type") or "helper").replace("factory:", ""), "status": a.get("status"),
                     "buckets": u.get("buckets", []), "peak_ctx": u.get("peak_ctx"), "window": u.get("window"),
                     "model": u.get("model_label"), "unpriced": u.get("unpriced", []),
                     "ctx_phase": (a.get("ctx") or {}).get("phase"), "round": (a.get("ctx") or {}).get("round")})

    total, by_model, by_phase, by_type, by_mode, minutes = zero(), {}, {}, {}, {}, {}
    rows = []
    for e in ents:
        acc, phases, ptoks = zero(), {}, {}
        for b in e["buckets"]:
            ph = phase_at(b["t"])
            add(acc, b)
            add(total, b)
            add(by_model.setdefault(b["model"], zero()), b)
            add(by_mode.setdefault(mode_at(b["t"]), zero()), b)
            p = by_phase.setdefault(ph, {"all": zero(), "models": {}, "models_tokens": {}, "conductor": 0.0, "agents": 0.0,
                                         "conductor_tokens": 0, "agents_tokens": 0})
            add(p["all"], b)
            cb = sum(b[f"c_{x}"] for x in TOKEN_KEYS)
            tb = sum(b[f"t_{x}"] for x in TOKEN_KEYS)
            p["models"][b["model"]] = p["models"].get(b["model"], 0.0) + cb
            p["models_tokens"][b["model"]] = p["models_tokens"].get(b["model"], 0) + tb
            who = "conductor" if e["type"] == "conductor" else "agents"
            p[who] += cb
            p[who + "_tokens"] += tb
            phases[ph] = phases.get(ph, 0.0) + cb
            ptoks[ph] = ptoks.get(ph, 0) + tb
            mm = minutes.setdefault(b["t"], [0.0, 0])
            mm[0] += cb
            mm[1] += tb
        if not e["buckets"] and e["type"] != "conductor":
            continue
        t = by_type.setdefault(e["type"], {"acc": zero(), "runs": 0, "models": set()})
        add(t["acc"], acc)
        t["runs"] += 1
        if e["model"]:
            t["models"].add(e["model"])
        r = fin(acc)
        main_phase = max(phases, key=phases.get) if phases else e["ctx_phase"]
        rows.append({"id": e["id"], "label": e["label"], "type": e["type"], "status": e["status"],
                     "model": e["model"], "phase": main_phase, "phases": {k: round(v, 6) for k, v in phases.items()}, "phases_tokens": ptoks,
                     "peak_ctx": e["peak_ctx"], "window": e["window"], **r})
    rows.sort(key=lambda r: -r["cost"])
    run, runt, series = 0.0, 0, []
    for m in sorted(minutes):
        run += minutes[m][0]
        runt += minutes[m][1]
        series.append([m + ":00Z" if len(m) == 16 else m, round(run, 6), runt])
    out = fin(total)
    unpriced = sorted({m for e in ents for m in e["unpriced"]})
    return {**out, "currency": "USD", "prices_as_of": PRICES_AS_OF, "unpriced": unpriced,
            "by_model": sorted([{"model": m, **fin(a)} for m, a in by_model.items()], key=lambda r: -r["cost"]),
            "by_phase": [{"phase": ph, **fin(by_phase[ph]["all"]), "models": {k: round(v, 6) for k, v in by_phase[ph]["models"].items()},
                          "models_tokens": by_phase[ph]["models_tokens"],
                          "conductor": round(by_phase[ph]["conductor"], 6), "agents": round(by_phase[ph]["agents"], 6),
                          "conductor_tokens": by_phase[ph]["conductor_tokens"], "agents_tokens": by_phase[ph]["agents_tokens"]}
                         for ph in PHASES + ["done"] if ph in by_phase],
            "by_type": sorted([{"type": k, "runs": v["runs"], "models": sorted(v["models"]), **fin(v["acc"]),
                                "avg": round(fin(v["acc"])["cost"] / v["runs"], 6) if v["runs"] else 0}
                               for k, v in by_type.items()], key=lambda r: -r["cost"]),
            "by_mode": [{"mode": m, **fin(by_mode[m])} for m in MODES if m in by_mode],
            "agents": rows, "series": series,
            "phase_marks": [[ts, ph] for ts, ph in marks], "mode_marks": [[ts, m] for ts, m in mode_marks]}


# ---------------------------------------------------------------- plan limits
# Plan limits are account-wide: every Claude session on the account counts. So this looks at every
# local transcript (main sessions and subagents) of the last 8 days, cached per file, and at the
# plan usage the factory status line records (scripts/statusline.py → GLOBAL/limits.jsonl).
# Anthropic publishes no token figures for plan limits, only multiples of Pro, so the limit is
# estimated: tokens used in a window / the percentage Claude Code reported for that window.
PLAN_MULT = {"pro": (1, 1), "max": (5, 5), "ultra": (None, 10)}  # (5-hour, weekly) multiples of Pro
METRICS = {"tokens": "all tokens", "tokens_nocr": "tokens excluding cache reads", "cost": "API-equivalent $"}


def global_home():
    # Not via paths(): that needs a git repo, and the dashboard runs this from anywhere.
    return Path(os.environ.get("SOFTWARE_FACTORY_HOME", str(Path.home() / ".software-factory")))


def scan_transcript(path):
    """Per-minute buckets [minute, model, input, cache_write, cache_read, output, cost] of one transcript."""
    seen, buckets, cwd = set(), {}, None
    try:
        with open(path) as f:
            for raw in f:
                if cwd is None and '"cwd"' in raw:
                    m = re.search(r'"cwd":"([^"]*)"', raw)
                    cwd = m.group(1) if m else None
                if '"usage"' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                m = d.get("message") or {}
                u = m.get("usage")
                if m.get("role") != "assistant" or not isinstance(u, dict) or (m.get("model") or "").startswith("<"):
                    continue
                key = m.get("id") or d.get("uuid")
                if key in seen:
                    continue
                seen.add(key)
                c = message_cost(m.get("model"), u) or {}
                k = ((d.get("timestamp") or "")[:16], model_label(m.get("model")) or "?")
                b = buckets.setdefault(k, [k[0], k[1], 0, 0, 0, 0, 0.0])
                b[2] += u.get("input_tokens") or 0
                b[3] += u.get("cache_creation_input_tokens") or 0
                b[4] += u.get("cache_read_input_tokens") or 0
                b[5] += u.get("output_tokens") or 0
                b[6] += sum(c.values())
    except OSError:
        return None
    return {"cwd": cwd, "buckets": sorted(buckets.values())}


def account_usage(days=8):
    """Every local transcript touched in the last `days`, as buckets with its project and agent kind."""
    root = claude_home() / "projects"
    cfile = global_home() / "usage-index.json"
    try:
        cache = json.loads(cfile.read_text())
    except (OSError, ValueError):
        cache = {}
    cutoff = datetime.now(timezone.utc).timestamp() - days * 86400
    out, fresh, dirty = [], {}, False
    for f in root.glob("*/**/*.jsonl"):
        try:
            stt = f.stat()
        except OSError:
            continue
        if stt.st_mtime < cutoff:
            continue
        key, sig = str(f), [stt.st_size, stt.st_mtime]
        hit = cache.get(key)
        if not hit or hit.get("sig") != sig:
            sc = scan_transcript(f)
            if sc is None:
                continue
            kind = "main session"
            if f.parent.name == "subagents":
                try:
                    kind = json.loads(f.with_suffix(".meta.json").read_text()).get("agentType") or "subagent"
                except (OSError, ValueError):
                    kind = "subagent"
            hit = {"sig": sig, "kind": kind.replace("factory:", ""), **sc}
            dirty = True
        fresh[key] = hit
        out.append(hit)
    if dirty or len(fresh) != len(cache):
        try:
            cfile.parent.mkdir(parents=True, exist_ok=True)
            cfile.write_text(json.dumps(fresh))
        except OSError:
            pass
    return out


def read_limit_samples(days=35):
    try:
        lines = (global_home() / "limits.jsonl").read_text().splitlines()
    except OSError:
        return []
    cutoff = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - days * 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M")
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if (d.get("ts") or "") >= cutoff:
            out.append(d)
    return out


def iso_min(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M")


def metric_of(b, m):
    return b[6] if m == "cost" else (b[2] + b[3] + b[5]) if m == "tokens_nocr" else (b[2] + b[3] + b[4] + b[5])


def statusline_configured(samples):
    """The plan-usage recorder is in use: settings.json runs it, or it recorded something lately
    (people with their own status line call it with --record-only)."""
    try:
        cmd = (json.loads((claude_home() / "settings.json").read_text()).get("statusLine") or {}).get("command") or ""
    except (OSError, ValueError, AttributeError):
        cmd = ""
    if "statusline.py" in cmd:
        return True
    week_ago = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - 7 * 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M")
    return any((s.get("ts") or "") >= week_ago for s in samples)


def limits_report(feature_cwd=None):
    """Current 5-hour and weekly windows: usage (tokens and $) split by project, model, token kind and
    agent kind; cumulative series; the reported percentages; and limits estimated per metric.
    Without the status line recorder there is nothing to compare against: {"configured": false}."""
    samples = read_limit_samples()
    if not statusline_configured(samples):
        return {"configured": False}
    entries = account_usage()
    latest = samples[-1] if samples else None
    now_s = datetime.now(timezone.utc).timestamp()
    rows = [(b, e) for e in entries for b in e["buckets"]]
    proj = lambda e: Path(e.get("cwd") or "?").name or "?"

    def usage_between(a, z, m):
        return sum(metric_of(b, m) for b, _ in rows if a <= b[0] < z)

    # Calibrate: each recorded percentage p (≥ 5%) of a window that started at s says limit ≈ usage(s..t) / p.
    calib = {}
    for wname, span in (("five_hour", 5 * 3600), ("seven_day", 7 * 86400)):
        est = {m: [] for m in METRICS}
        for smp in samples:
            w = smp.get(wname)
            if not w or not w.get("resets_at") or (w.get("pct") or 0) < 5:
                continue
            a, z = iso_min(w["resets_at"] - span), smp["ts"][:16] + "~"
            for m in METRICS:
                u = usage_between(a, z, m)
                if u > 0:
                    est[m].append(u / (w["pct"] / 100))
        res = {}
        for m, xs in est.items():
            if not xs:
                continue
            xs.sort()
            med = xs[len(xs) // 2]
            mean = sum(xs) / len(xs)
            sd = (sum((x - mean) ** 2 for x in xs) / len(xs)) ** 0.5
            res[m] = {"limit": med, "n": len(xs), "cv": round(sd / mean, 3) if mean else None}
        tok_ms = [m for m in ("tokens", "tokens_nocr") if m in res]
        res["best_tokens"] = min(tok_ms, key=lambda m: (res[m]["cv"] if res[m]["n"] > 2 else 9)) if tok_ms else None
        calib[wname] = res

    cfg = {}
    try:
        cfg = json.loads((global_home() / "limits.json").read_text())
    except (OSError, ValueError):
        pass
    seat = cfg.get("seat_as", "max")

    windows = {}
    for wname, span, step in (("five_hour", 5 * 3600, 1), ("seven_day", 7 * 86400, 30)):
        w = (latest or {}).get(wname) if latest else None
        live = bool(w and w.get("resets_at") and w["resets_at"] > now_s)
        end = w["resets_at"] if live else now_s
        start = end - span if live else now_s - span
        a, z = iso_min(start), iso_min(now_s) + "~"
        sel = [(b, e) for b, e in rows if a <= b[0] < z]
        tot = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "cost": 0.0}
        groups = {"project": {}, "model": {}, "agent": {}}
        series = {}
        for b, e in sel:
            for i, k in enumerate(("input", "cache_write", "cache_read", "output")):
                tot[k] += b[2 + i]
            tot["cost"] += b[6]
            vals = {m: metric_of(b, m) for m in METRICS}
            for g, key in (("project", proj(e)), ("model", b[1]), ("agent", e.get("kind") or "?")):
                acc = groups[g].setdefault(key, {m: 0 for m in METRICS})
                for m in METRICS:
                    acc[m] += vals[m]
            t = datetime.strptime(b[0], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc).timestamp()
            slot = int((t - start) // (step * 60))
            acc = series.setdefault(slot, {m: 0 for m in METRICS})
            for m in METRICS:
                acc[m] += vals[m]
        cum, run = [], {m: 0 for m in METRICS}
        for slot in sorted(series):
            for m in METRICS:
                run[m] += series[slot][m]
            cum.append({"t": iso_min(start + slot * step * 60) + ":00Z", **{m: round(v, 4) for m, v in run.items()}})
        mine = calib.get(wname, {})
        idx = 0 if wname == "five_hour" else 1
        plans = []
        for m in METRICS:
            lim = (mine.get(m) or {}).get("limit")
            if not lim:
                continue
            base = lim / PLAN_MULT[seat][idx] if PLAN_MULT[seat][idx] else None
            for name, mult in PLAN_MULT.items():
                if base and mult[idx]:
                    plans.append({"plan": name, "metric": m, "limit": base * mult[idx]})
        feat = Path(feature_cwd).name if feature_cwd else None
        windows[wname] = {
            "live": live, "start": iso_min(start) + ":00Z", "end": iso_min(end) + ":00Z",
            "pct": w.get("pct") if live else None, "reported_at": latest["ts"] if live else None,
            "totals": {**tot, "tokens": tot["input"] + tot["cache_write"] + tot["cache_read"] + tot["output"],
                       "tokens_nocr": tot["input"] + tot["cache_write"] + tot["output"]},
            "groups": {g: sorted([{"key": k, **v} for k, v in d.items()], key=lambda r: -r["tokens"]) for g, d in groups.items()},
            "series": cum, "calibration": mine, "plans": plans, "feature_project": feat}
    return {"configured": True, "windows": windows, "samples": len(samples), "seat_as": seat, "metrics": METRICS,
            "plan_mult": PLAN_MULT}


def install_statusline():
    """Copy the status line script to GLOBAL and point ~/.claude/settings.json at it (if no status line is set)."""
    dst = global_home() / "statusline.py"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PLUGIN_ROOT / "scripts" / "statusline.py", dst)
    sf = claude_home() / "settings.json"
    try:
        settings = json.loads(sf.read_text())
    except (OSError, ValueError):
        settings = {}
    cur = settings.get("statusLine")
    want = {"type": "command", "command": f"python3 {dst}"}
    if cur and cur != want:
        return {"installed": str(dst), "settings": "unchanged: a different statusLine is already set", "current": cur}
    if cur != want:
        settings["statusLine"] = want
        sf.write_text(json.dumps(settings, indent=2) + "\n")
    return {"installed": str(dst), "settings": str(sf), "statusLine": want}


def cmd_limits(args):
    """limits [<slug>] → JSON report; limits install → install the recording status line."""
    if args and args[0] == "install":
        print(json.dumps(install_statusline(), indent=2))
        return
    cwd = None
    if args:
        try:
            cwd = read_state(feature_dir(args[0])).get("worktree")
        except (SystemExit, OSError, TypeError):
            cwd = None
    try:
        print(json.dumps(limits_report(cwd)))
    except Exception as e:  # the dashboard hides the panel on failure; say why for anyone running it by hand
        print(json.dumps({"configured": False, "error": f"{type(e).__name__}: {e}"}))


def tok(n):
    n = n or 0
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(n)


def cmd_usage(args):
    fdir = feature_dir(args[0])
    evs = read_events(fdir)
    agents = build_agents(evs)
    tot = add_usage(fdir, agents, evs)
    cost = cost_report(fdir, agents, evs)
    print(f"mode: {feature_mode(read_state(fdir))}" + "".join(
        f" · {m['mode']} {tok(m['total_tokens'])} tokens ${m['cost']:.2f}" for m in cost["by_mode"]))
    row = "{:<34} {:<10} {:>7} {:>8} {:>8} {:>7} {:>6}"
    print(row.format("agent", "model", "input", "c.write", "c.read", "output", "turns"))
    for a in agents:
        u = a["usage"] or {}
        role = (a["role"] or a["type"] or "agent")[:31] + (f" +{a['resumes']}" if a.get("resumes") else "")
        print(row.format(role, a["model"] or "?", tok(u.get("input")), tok(u.get("cache_write")),
                         tok(u.get("cache_read")), tok(u.get("output")), u.get("turns", "")))
    for name in ("agents", "conductor", "all"):
        u = tot[name]
        label = f"TOTAL {name}" + (f" ({tot['conductor']['sessions']} sessions)" if name == "conductor" else "")
        print(row.format(label, "", tok(u["input"]), tok(u["cache_write"]), tok(u["cache_read"]),
                         tok(u["output"]), ""))
    print("(+N: times the agent was continued with SendMessage)")


def cmd_cost(args):
    fdir = feature_dir(args[0])
    evs = read_events(fdir)
    agents = build_agents(evs)
    add_usage(fdir, agents, evs)
    print(json.dumps(cost_report(fdir, agents, evs), indent=2))


def feature_summary(fdir):
    """One feature's numbers for `compare`: mode(s), size, rounds, review outcome, tokens, cost, time."""
    st = read_state(fdir)
    evs = read_events(fdir)
    agents = build_agents(evs)
    add_usage(fdir, agents, evs)
    cost = cost_report(fdir, agents, evs)
    rounds = parse_rounds(fdir)
    modes = [m["mode"] for m in cost["by_mode"] if m["total_tokens"]] or [feature_mode(st)]
    return {"slug": Path(fdir).name, "mode": modes[0] if len(modes) == 1 else "+".join(modes),
            "size": st.get("size") or "?", "phase": st.get("phase") or "?",
            "slices": len(parse_slices(fdir)), "rounds": len(rounds),
            "agents": len([a for a in agents if not is_side(a)]),
            "findings": sum(sum(rv["counts"].values()) for r in rounds for rv in r["reviewers"]),
            "fixed": sum(len(r["fix"]) for r in rounds), "rejected": sum(r["rejected"] for r in rounds),
            "tokens": cost["total_tokens"], "cost": cost["cost"],
            **{k: d[k] for d in [phase_times(evs, agents, st.get("phase", "spec"), now())]
               for k in ("total", "active_time", "human", "tracked")}}


def cmd_compare(args):
    """compare [--json]: every feature in the brain, with the numbers to compare lean and full."""
    brain = Path(need_paths()["BRAIN"])
    rows = [feature_summary(d) for d in sorted((brain / "features").glob("*"), key=lambda d: d.name)
            if (d / "state.md").exists()]
    if "--json" in args:
        print(json.dumps(rows, indent=2))
        return
    fmt = "{:<28} {:<10} {:<6} {:<7} {:>6} {:>6} {:>8} {:>6} {:>8} {:>8} {:>9} {:>8} {:>8} {:>8}"
    print(fmt.format("feature", "mode", "size", "phase", "slices", "rounds", "findings", "fixed", "rejected",
                     "tokens", "cost", "active", "yours", "wall"))
    for r in rows:
        print(fmt.format(r["slug"][:28], r["mode"], r["size"], r["phase"], r["slices"], r["rounds"], r["findings"],
                         r["fixed"], r["rejected"], tok(r["tokens"]), f"${r['cost']:.2f}",
                         secs_short(r["active_time"]) + ("" if r["tracked"] else "*"),
                         secs_short(r["human"]) + ("" if r["tracked"] else "*"), secs_short(r["total"])))
    if any(not r["tracked"] for r in rows):
        print("* recorded before turn tracking: 'yours' counts only gate waits, so 'active' is an upper bound")
    done = [r for r in rows if r["phase"] == "done" and r["mode"] in MODES]
    for m in MODES:
        g = [r for r in done if r["mode"] == m]
        if g:
            avg = lambda k: sum(r[k] for r in g) / len(g)
            untracked = sum(1 for r in g if not r["tracked"])
            print(f"{m} (finished: {len(g)}): avg active {secs_short(avg('active_time'))}, "
                  f"{tok(avg('tokens'))} tokens, ${avg('cost'):.2f}, {avg('rounds'):.1f} rounds, "
                  f"{avg('fixed'):.1f} fixed · yours {secs_short(avg('human'))}, wall {secs_short(avg('total'))}"
                  + (f" ({untracked} without turn tracking)" if untracked else ""))


def secs_short(s):
    s = int(s or 0)
    return f"{s // 3600}h{s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m"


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
    usage = add_usage(fdir, agents, evs)
    cost = cost_report(fdir, agents, evs)
    for a in agents:  # the buckets are only for the cost report; keep the snapshot small
        if a.get("usage"):
            a["usage"] = {k: v for k, v in a["usage"].items() if k != "buckets"}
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
        judge = "the combined reviewer's verdict" if feature_mode(st) == "lean" else "the approver"
        if last and last.get("decision") == "FIX":
            nxt = f"Fixing {len(last['fix'])} item(s) from round {last['n']}, then round {last['n'] + 1}."
        elif last and not last.get("decision"):
            nxt = f"Round {last['n']}: reviewers, then {judge}."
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
        "feature": str(fdir), "state": st, "mode": feature_mode(st), "phases": phases, "slices": slices,
        "slices_done": len(done_slices), "rounds": rounds,
        "max_rounds": int(st.get("max_rounds") or 10), "agents": agents, "running": len(running),
        "durations": phase_times(evs, agents, phase, now()),
        "graph": build_graph(phases, agents, slices, rounds, evs, st),
        "session": session, "next": nxt, "artifacts": artifacts, "events": evs, "usage": usage, "cost": cost,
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


# ---------------------------------------------------------------- render-md

MERMAID_RE = re.compile(r"^```mermaid[^\n]*\n(.*?)^```[ \t]*$", re.M | re.S)


def mmdc_bin():
    env = os.environ.get("FACTORY_MMDC")
    return env if env and Path(env).exists() else shutil.which("mmdc")


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def render_mermaid(code, theme):
    """Renders one diagram to a cached PNG under the Herdr config dir (where mods load images
    from). Returns a segment for the dashboard."""
    import hashlib
    key = hashlib.sha1(f"{theme}\n{code}".encode()).hexdigest()[:16]
    rel = f"factory-diagrams/{key}.png"
    out = herdr_home() / rel
    seg = {"kind": "mermaid", "code": code}
    if not out.exists():
        mmdc = mmdc_bin()
        if not mmdc:
            seg["error"] = "Install mermaid-cli to render diagrams: npm install -g @mermaid-js/mermaid-cli"
            seg["missing"] = True
            return seg
        out.parent.mkdir(parents=True, exist_ok=True)
        src, cfg = out.with_suffix(".mmd"), out.with_suffix(".json")
        src.write_text(code)
        cfg.write_text(json.dumps({"theme": "dark" if theme == "dark" else "default",
                                   "themeVariables": {"fontFamily": "Inter, Helvetica, Arial, sans-serif"}}))
        try:
            r = subprocess.run([mmdc, "-q", "-i", str(src), "-o", str(out), "-c", str(cfg),
                                "-b", "transparent", "-s", "2"], capture_output=True, text=True, timeout=90)
            if r.returncode != 0 or not out.exists():
                seg["error"] = (r.stderr or r.stdout or "mmdc failed").strip().splitlines()[-1][:300]
                return seg
        except subprocess.TimeoutExpired:
            seg["error"] = "mmdc timed out"
            return seg
        finally:
            src.unlink(missing_ok=True)
            cfg.unlink(missing_ok=True)
    size = png_size(out)
    if not size:
        seg["error"] = "rendered image is not a PNG"
        return seg
    # Rendered at 2x: display at half the pixel size.
    seg.update(kind="image", path=rel, abs=str(out), w=size[0] // 2, h=size[1] // 2)
    return seg


def cmd_render_md(args):
    path = Path(args[0])
    theme = args[args.index("--theme") + 1] if "--theme" in args else "dark"
    text = path.read_text()
    segs, pos = [], 0
    for m in MERMAID_RE.finditer(text):
        if m.start() > pos:
            segs.append({"kind": "md", "text": text[pos:m.start()]})
        segs.append(render_mermaid(m.group(1).rstrip() + "\n", theme))
        pos = m.end()
    if pos < len(text):
        segs.append({"kind": "md", "text": text[pos:]})
    print(json.dumps({"segments": segs, "renderer": mmdc_bin()}))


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


def cmd_collect(args):
    """Recovery: for every finished agent, save its report from the transcript and file it."""
    fdir = feature_dir(args[0])
    filed = []
    for e in read_events(fdir):
        if e["type"] != "agent_stop" or not e.get("agent_id") or not e.get("transcript"):
            continue
        msg = handback_report(e["transcript"])
        if not msg:
            continue
        adir = fdir / "agents"
        adir.mkdir(exist_ok=True)
        report = adir / f"{e['agent_id']}.md"
        report.write_text(msg)
        out = file_review_report(fdir, e["agent_id"], report)
        if out:
            filed.append(str(out))
    print(json.dumps({"filed": filed}, indent=2))


def human_wait(evs):
    """The phase whose gate (or review escalation) is waiting on the human, if any."""
    waiting = None
    for e in evs:
        if e["type"] == "gate":
            waiting = e.get("phase") if e.get("status") == "waiting" else None
        elif e["type"] == "verdict":
            waiting = "review escalation" if e.get("decision") == "ESCALATE" else None
        elif e["type"] == "round" and e.get("status") == "start":
            waiting = None
    return waiting


def compute_status(fdir):
    """What the conductor must act on, from recorded events and files, never from memory."""
    st = read_state(fdir)
    evs = read_events(fdir)
    agents = build_agents(evs)
    running = [a for a in agents if a["status"] == "running"]
    phase = st.get("phase")
    out = {"phase": phase, "mode": feature_mode(st), "target": st.get("target") or None, "running": [a["role"] for a in running], "human": human_wait(evs)}
    ls = last_sync(Path(fdir).parent.parent)
    if ls and (ls.get("unpushed") or ls.get("sync") in ("conflict", "failed")):
        # Shared-brain commits not on origin yet: tell the user at the next gate (protocol → Brain sync).
        out["brain_sync"] = {k: ls[k] for k in ("sync", "push", "unpushed", "push_error", "files", "ts") if k in ls}
    # The agent to continue with SendMessage (a retry, a small fix brief) instead of launching a new one.
    impl = [a for a in agents if a.get("id") and (a.get("type") or "").endswith("implementer")]
    if impl:
        last = impl[-1]
        out["last_implementer"] = {"id": last["id"], "role": last["role"], "status": last["status"],
                                   "resumes": last.get("resumes", 0)}
    if out["human"]:
        out["next"] = f"waiting on the human ({out['human']}): ask with AskUserQuestion if not asked yet"
        return out
    if running:
        out["next"] = "wait for: " + ", ".join(a["role"] for a in running)
    rounds = [e for e in evs if e["type"] == "round" and e.get("status") == "start"]
    if phase == "review" and rounds:
        r = rounds[-1]
        n = int(r.get("n") or 0)
        want = r.get("reviewers") or []
        want = json.loads(want) if isinstance(want, str) else want
        rdir = fdir / "review" / f"round-{n}"
        have = sorted(f.stem for f in rdir.glob("*.md") if f.stem not in ("checks", "verdict", "context"))
        missing = [w for w in want if REVIEWER_ALIASES.get(w, w) not in have]
        verdict = (rdir / "verdict.md").exists()
        lean = out["mode"] == "lean"

        def role_is(a, name):
            m = REVIEW_ROLE.match(a.get("role") or "")
            return bool(m) and int(m.group(1)) == n and m.group(2).lower() == name
        ap_running = any(role_is(a, "approver") for a in running)
        rv_running = [a["role"] for a in running if REVIEW_ROLE.match(a["role"] or "")
                      and int(REVIEW_ROLE.match(a["role"]).group(1)) == n
                      and REVIEW_ROLE.match(a["role"]).group(2).lower() not in ("approver", "fix")]
        comb = ([a for a in agents if role_is(a, "combined")] or [None])[-1]
        specialists = [w for w in want if w != "combined"]
        fix_evs = [e for e in evs if e["type"] == "fix" and int(e.get("n") or 0) == n]
        if verdict:
            vt = (rdir / "verdict.md").read_text(errors="replace")
            m = re.search(r"verdict:\s*(DONE|FIX|ESCALATE)", vt)
            d = m.group(1) if m else "?"
            fixed = any(e.get("status") == "done" for e in fix_evs) if lean else \
                any(role_is(a, "fix") and a["status"] == "done" for a in agents)
            if d == "FIX" and fixed:
                nxt = f"round {n} fixes are committed: start round {n + 1} now (`review-round {fdir.name}`)"
            elif d == "FIX" and lean:
                nxt = (f"verdict FIX (lean): fix every item of the round-{n} brief in this session now "
                       + ("(already started) " if fix_evs else f"(emit `fix n={n} status=start`) ")
                       + "— never dismiss one; ask the user about any you think is wrong — then commit "
                       f"`fix(<slug>): review round {n}` and emit `fix n={n} status=done sha=<sha>`")
            else:
                nxt = {"DONE": "verdict DONE: write review/summary.md, set phase learn and invoke factory:learn now",
                       "FIX": (f"verdict FIX: send the fix brief to the implementer now: continue the previous "
                               f"round's fix implementer (last_implementer) with SendMessage if the brief is small, "
                               f"else launch a new one (`review r{n}: fix`)"),
                       "ESCALATE": "verdict ESCALATE: ask the human the verdict's questions now"}.get(d, "read verdict.md")
        elif ap_running:
            nxt = f"wait: the round-{n} approver is running"
        elif lean and comb and comb["status"] == "running" and not missing:
            nxt = f"wait: the round-{n} combined reviewer is writing the verdict"
        elif missing and rv_running:
            nxt = "wait: reviewers still running: " + ", ".join(rv_running)
        elif missing:
            nxt = ("reviewers finished but reports missing for %s: run `collect`, then continue"
                   % ", ".join(missing))
        elif not lean:
            nxt = f"LAUNCH THE APPROVER NOW: every round-{n} report is in"
        elif not comb or not comb.get("id"):
            nxt = f"the round-{n} combined reviewer's agent id is unknown: run `collect`, then `status` again"
        elif comb.get("resumes", 0) >= 2:
            nxt = (f"the round-{n} combined reviewer still gave no verdict: tell the user and ask whether to "
                   f"run this round in full mode (`mode {fdir.name} full`)")
        elif specialists and not comb.get("resumes"):
            paths = ", ".join(str(rdir / f"{REVIEWER_ALIASES.get(s, s)}.md") for s in specialists)
            nxt = (f"CONTINUE THE COMBINED REVIEWER NOW: SendMessage to {comb['id']} with the specialists' "
                   f"reports ({paths}); its reply is the round-{n} verdict")
        else:
            nxt = (f"the round-{n} combined reviewer returned no verdict: continue it (SendMessage to "
                   f"{comb['id']}) asking for the `# Round {n} verdict:` section")
        out["round"] = {"n": n, "expected": want, "reported": have, "missing": missing, "verdict": verdict}
        out["next"] = nxt
    elif running:
        pass
    elif phase == "build":
        done = {str(e.get("id")) for e in evs if e["type"] == "slice" and e.get("status") == "done"}
        order = [x["id"] for x in parse_slices(fdir)]
        tests = any((a["role"] or "").startswith("acceptance tests") and a["status"] == "done" for a in agents)
        todo = [i for i in order if i not in done]
        if "0" in done and not tests:
            out["next"] = "launch the acceptance-test writer now"
        elif todo and out["mode"] == "lean":
            out["next"] = (f"implement slice {todo[0]} now, in this session (lean mode): emit `slice id={todo[0]} "
                           f"status=start`, follow agents/implementer.md, run the slice's checks, commit, emit "
                           f"`slice ... status=done sha=<sha>`")
        elif todo:
            out["next"] = f"launch slice {todo[0]} now (after verifying the previous one)"
        else:
            out["next"] = "every slice is done: run the full toolchain, set phase review and invoke factory:review now"
    elif phase == "learn":
        out["next"] = ("invoke factory:learn now: triage learnings-inbox.md with the human, write the brain, "
                       "set phase done (the dashboard's 'promote learnings' step stays yellow until then)")
    elif phase == "done":
        out["next"] = "feature done: nothing left"
    else:
        out["next"] = f"no agent is running: continue the {phase} phase"
    return out


def cmd_status(args):
    print(json.dumps(compute_status(feature_dir(args[0])), indent=2))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    fn = {"paths": cmd_paths, "preflight": cmd_preflight, "worktree": cmd_worktree,
          "sync": cmd_sync, "event": cmd_event, "session": cmd_session, "local": cmd_local, "mode": cmd_mode, "review-round": cmd_review_round,
          "brain": cmd_brain,
          "feature-for-cwd": cmd_feature_for_cwd, "hook": cmd_hook, "snapshot": cmd_snapshot,
          "transcript": cmd_transcript, "render-md": cmd_render_md, "herdr": cmd_herdr,
          "status": cmd_status, "collect": cmd_collect, "usage": cmd_usage, "cost": cmd_cost, "compare": cmd_compare, "limits": cmd_limits}.get(cmd)
    if not fn:
        sys.exit(__doc__)
    fn(args)


if __name__ == "__main__":
    main()
