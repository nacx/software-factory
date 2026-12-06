#!/usr/bin/env python3
"""Claude Code status line for the software factory (stdlib only, fast).

Shows the plan usage Claude Code passes to status line scripts ("5h 23% · week 41%") and
records each change to $SOFTWARE_FACTORY_HOME/limits.jsonl, so the dashboard can show how close
the account is to its limits and estimate those limits in tokens. Installed (copied) by
`factory.py limits install`; settings.json points at the copy, so plugin updates don't break it.

With your own status line, keep it and add the recorder: `--record-only` records and prints nothing.
"""
import json
import os
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("SOFTWARE_FACTORY_HOME", str(Path.home() / ".software-factory")))


def window(w):
    if not isinstance(w, dict) or w.get("used_percentage") is None:
        return None
    return {"pct": round(float(w["used_percentage"]), 2), "resets_at": w.get("resets_at")}


def record(sample):
    """Append when a percentage changed, or every 10 minutes as a heartbeat."""
    last_f = HOME / "limits-last.json"
    try:
        last = json.loads(last_f.read_text())
    except (OSError, ValueError):
        last = {}
    key = [sample.get("five_hour"), sample.get("seven_day")]
    if last.get("key") == key and time.time() - last.get("t", 0) < 600:
        return
    HOME.mkdir(parents=True, exist_ok=True)
    with open(HOME / "limits.jsonl", "a") as f:
        f.write(json.dumps(sample) + "\n")
    last_f.write_text(json.dumps({"key": key, "t": time.time()}))


def main():
    try:
        d = json.load(sys.stdin)
    except ValueError:
        d = {}
    rl = d.get("rate_limits") or {}
    fh, wk = window(rl.get("five_hour")), window(rl.get("seven_day"))
    parts = []
    model = (d.get("model") or {}).get("display_name")
    if model:
        parts.append(model)
    for name, w, fmt in (("5h", fh, "%H:%M"), ("week", wk, "%a %H:%M")):
        if w:
            r = w.get("resets_at")
            parts.append(f"{name} {w['pct']:.0f}%" + (f" (resets {time.strftime(fmt, time.localtime(r))})" if r else ""))
    if "--record-only" not in sys.argv:
        print(" · ".join(parts))
    if fh or wk:
        try:
            record({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "five_hour": fh, "seven_day": wk,
                    "session": d.get("session_id")})
        except OSError:
            pass


if __name__ == "__main__":
    main()
