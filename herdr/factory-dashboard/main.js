// Software factory live dashboard for one feature.
// props: { feature: "<brain>/features/<slug>", plugin: "<plugin root>" }
// Data comes from `factory.py snapshot` (state.md, plan.md, review rounds, events.jsonl written by
// the factory skills and its Claude Code hooks). Left: the run. Right: the selected artifact/report.

import { View, div } from "gpui-kit";
import { v_flex, h_flex, TextView } from "gpui-base";
import { exec, readTextFile, props, theme, run, agents, checking } from "herdr";

const PHASE_LABEL = { spec: "Spec", design: "Design", plan: "Plan", build: "Build", review: "Review", learn: "Learn" };
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const alpha = (c, a) => (typeof c === "string" && /^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(c) ? c.slice(0, 7) + a : c);
const base = (p) => (p ?? "").split("/").slice(-2).join("/");

function ago(iso) {
  if (!iso) return "";
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
}
function dur(a, b) {
  if (!a || !b) return "";
  const s = Math.round((Date.parse(b) - Date.parse(a)) / 1000);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
}
function hhmm(iso) {
  try { return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }); } catch { return ""; }
}

export default class FactoryDashboard extends View {
  init(_props, cx) {
    this.snap = null;
    this.error = null;
    this.sel = null;          // { title, path, text }
    this.open = new Set();    // expanded review rounds
    this.tab = "run";         // run | agents | timeline
    this.load(cx);
    if (checking()) return;
    cx.timer.every(2000, (cx) => this.load(cx));
  }

  feature() { return props()?.feature ?? ""; }
  plugin() { return props()?.plugin ?? ""; }

  load(cx) {
    cx.spawn(async (cx) => {
      try {
        const r = await exec("python3", [`${this.plugin()}/scripts/factory.py`, "snapshot", this.feature()], { timeout: 15000 });
        if (r.code === 0) {
          const raw = r.stdout;
          const changed = raw !== this.raw;
          this.raw = raw;
          this.snap = JSON.parse(raw);
          this.error = null;
          if (changed || this.snap.running > 0) cx.notify();
        } else { this.error = (r.stderr || r.stdout || "snapshot failed").trim(); cx.notify(); }
      } catch (e) { this.error = String(e); cx.notify(); }
      if (this.sel?.path) {
        let text = null;
        try { text = await readTextFile(this.sel.path); } catch {}
        if (text !== this.sel.text) { this.sel.text = text; cx.notify(); }
      }
    });
  }

  show(title, path, cx) {
    this.sel = { title, path, text: null };
    this.load(cx);
    cx.notify();
  }

  showTranscript(a, cx) {
    if (!a.transcript) return;
    const out = `${this.feature()}/agents/${a.id}.transcript.md`;
    this.sel = { title: `${a.role || a.type} — transcript`, path: out, text: "Rendering transcript…" };
    cx.notify();
    cx.spawn(async (cx) => {
      await exec("python3", [`${this.plugin()}/scripts/factory.py`, "transcript", a.transcript, out], { timeout: 30000 });
      this.load(cx);
    });
  }

  jump() {
    const term = this.snap?.session?.terminal;
    if (term) run("agent.focus", { terminal: term });
  }

  colors(t) {
    return {
      done: t.done ?? t.accent, active: t.working ?? t.accent, waiting: t.blocked ?? t.ansi3,
      pending: t.dim, fail: t.ansi1 ?? t.blocked,
      blocking: t.ansi1 ?? t.blocked, major: t.ansi3 ?? t.working, minor: t.dim,
      DONE: t.done ?? t.accent, FIX: t.working ?? t.ansi3, ESCALATE: t.blocked ?? t.ansi1,
    };
  }
  pill(text, color, id) {
    return div().when(Boolean(id), (el) => el.id(id)).flex_none().px(7).h(20).rounded(5).bg(alpha(color, "26"))
      .text_size(11).font_semibold().text_color(color).flex().items_center().child(text);
  }
  card(t, id) { return v_flex().id(id).rounded(10).bg(t.chrome).border(1).border_color(t.border).p(12).gap(8); }
  title(t, text, extra) {
    return h_flex().items_center().gap(8)
      .child(div().text_size(11).font_semibold().text_color(t.dim).child(text.toUpperCase()))
      .when(Boolean(extra), (el) => el.child(div().text_size(11).text_color(t.muted).child(extra)));
  }
  link(t, id, label, onClick) {
    return div().id(id).text_size(11).text_color(t.muted).cursor_pointer().hover((s) => s.text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); onClick(cx); }).child(label);
  }

  // ---------------------------------------------------------------- sections

  header(t, c) {
    const s = this.snap, st = s.state;
    const term = s.session?.terminal;
    const ag = term ? agents().find((a) => a.address === term || a.terminal === term) : null;
    const status = ag?.status ?? (term ? "unknown" : null);
    const scol = { working: c.active, blocked: c.waiting, done: c.done, idle: t.dim }[status] ?? t.dim;
    return h_flex().px(16).py(12).gap(12).items_center().border_b(1).border_color(t.border)
      .child(v_flex().flex_1().min_w(0).gap(2)
        .child(div().text_size(15).font_semibold().text_color(t.foreground).truncate().child(st.title || st.slug || "feature"))
        .child(div().text_size(11).text_color(t.dim).truncate()
          .child(`${st.slug ?? ""} · ${st.size ?? "?"} · branch ${st.branch ?? "—"}${st.worktree ? " · " + st.worktree.replace(/^.*\//, "") : ""}`)))
      .when(Boolean(status), (el) => el.child(div().id("jump").flex_none().px(10).h(26).rounded(6).border(1).border_color(scol)
        .flex().items_center().gap(6).cursor_pointer().hover((x) => x.bg(t.hover))
        .tooltip("Focus the Claude session running this feature")
        .on_click(() => this.jump())
        .child(div().size(8).rounded(4).bg(scol))
        .child(div().text_size(11.5).text_color(t.foreground).child(`session ${status}`))
        .child(div().text_size(11).text_color(t.dim).child("↗"))));
  }

  pipeline(t, c) {
    const s = this.snap;
    const extra = (p) => {
      if (p.id === "build" && s.slices.length) return `${s.slices_done}/${s.slices.length} slices`;
      if (p.id === "review" && s.rounds.length) return `round ${s.rounds.length}/${s.max_rounds}`;
      if (p.gate === "approved") return "approved";
      return p.status === "waiting" ? "your turn" : "";
    };
    const node = (p) => {
      const col = c[p.status] ?? t.dim;
      const live = p.status === "active" && s.running > 0;
      return v_flex().id(`ph-${p.id}`).flex_1().min_w(0).items_center().gap(5).py(8).rounded(8)
        .cursor_pointer().hover((x) => x.bg(t.hover))
        .tooltip(p.artifact ? `Open ${base(p.artifact)}` : "No artifact yet")
        .on_click((_e, cx) => p.artifact && this.show(PHASE_LABEL[p.id], p.artifact, cx))
        .child(div().size(28).rounded(14).border(2).border_color(col)
          .bg(p.status === "done" ? alpha(col, "40") : p.status === "pending" ? t.chrome : alpha(col, "22"))
          .flex().items_center().justify_center().text_size(12).font_semibold().text_color(t.foreground)
          .child(live ? div().frames(SPIN, 90).text_color(col) : div().child(p.status === "done" ? "✓" : p.status === "waiting" ? "!" : "·")))
        .child(div().text_size(12).font_semibold().text_color(p.status === "pending" ? t.dim : t.foreground).child(PHASE_LABEL[p.id]))
        .child(div().text_size(10.5).text_color(p.status === "waiting" ? c.waiting : t.dim).truncate().child(extra(p) || " "));
    };
    const parts = [];
    s.phases.forEach((p, i) => {
      if (i) parts.push(div().w(14).h(2).mt(-22).bg(s.phases[i - 1].status === "done" ? c.done : t.border));
      parts.push(node(p));
    });
    return this.card(t, "pipeline").child(h_flex().items_center().children(parts));
  }

  now(t, c) {
    const s = this.snap;
    const running = s.agents.filter((a) => a.status === "running");
    const waiting = s.phases.find((p) => p.status === "waiting");
    return this.card(t, "now")
      .child(this.title(t, "Now", running.length ? `${running.length} agent${running.length > 1 ? "s" : ""} running` : null))
      .when(Boolean(waiting), (el) => el.child(h_flex().id("gate").p(10).gap(10).rounded(8).bg(alpha(c.waiting, "1f"))
        .border(1).border_color(c.waiting).items_center().cursor_pointer().on_click(() => this.jump())
        .child(div().text_color(c.waiting).font_semibold().child("Gate"))
        .child(div().flex_1().text_size(12).text_color(t.foreground).child(`The ${waiting.id} is waiting for your approval in the session.`))
        .child(div().text_size(11).text_color(t.muted).child("Jump ↗"))))
      .children(running.map((a, i) => h_flex().id(`run-${i}`).gap(10).items_center().px(8).py(6).rounded(6)
        .bg(alpha(c.active, "14")).cursor_pointer().hover((x) => x.bg(t.hover))
        .on_click((_e, cx) => a.transcript ? this.showTranscript(a, cx) : null)
        .child(div().w(14).frames(SPIN, 90).text_color(c.active))
        .child(div().flex_1().min_w(0).truncate().text_size(12.5).text_color(t.foreground).child(a.role || a.type))
        .child(this.pill((a.type ?? "").replace(/^factory:/, ""), t.muted))
        .child(div().w(56).text_right().text_size(11).text_color(t.dim).child(ago(a.started)))))
      .when(!running.length && !waiting, (el) => el.child(div().text_size(12).text_color(t.muted).child("Nothing running right now.")))
      .child(h_flex().gap(8).pt(2).items_start()
        .child(div().text_size(11).font_semibold().text_color(t.dim).child("NEXT"))
        .child(div().flex_1().text_size(12).text_color(t.foreground).child(s.next || "—")));
  }

  build(t, c) {
    const s = this.snap;
    if (!s.slices.length) return null;
    const icon = { done: "✓", start: "", running: "", failed: "✗", deviation: "!", pending: "·" };
    const col = (st) => ({ done: c.done, start: c.active, running: c.active, failed: c.fail, deviation: c.waiting }[st] ?? t.dim);
    return this.card(t, "build")
      .child(this.title(t, "Build", `${s.slices_done}/${s.slices.length} slices committed`))
      .children(s.slices.map((sl) => h_flex().id(`sl-${sl.id}`).gap(10).items_center().px(6).py(4).rounded(6)
        .hover((x) => x.bg(t.hover)).tooltip(sl.note ?? sl.acs ?? "")
        .child(sl.status === "start" || sl.status === "running"
          ? div().w(16).frames(SPIN, 90).text_color(col(sl.status))
          : div().w(16).text_color(col(sl.status)).font_semibold().child(icon[sl.status] ?? "·"))
        .child(div().w(28).flex_none().text_size(11).font_semibold().text_color(t.muted).child(sl.id))
        .child(div().flex_1().min_w(0).truncate().text_size(12.5).text_color(sl.status === "pending" ? t.muted : t.foreground).child(sl.name))
        .child(div().max_w(160).truncate().text_size(11).text_color(t.dim).child(sl.acs || ""))
        .child(div().w(64).text_right().text_size(11).font_family("monospace").text_color(t.dim).child(sl.sha ? String(sl.sha).slice(0, 7) : ""))));
  }

  review(t, c) {
    const s = this.snap;
    if (!s.rounds.length) return null;
    const sum = (r, k) => r.reviewers.reduce((n, x) => n + x.counts[k], 0);
    return this.card(t, "review")
      .child(this.title(t, "Review loop", `${s.rounds.length}/${s.max_rounds} rounds`))
      .children(s.rounds.map((r) => {
        const isOpen = this.open.has(r.n) || (r === s.rounds[s.rounds.length - 1] && !this.open.has(-r.n));
        const toggle = (cx) => { if (isOpen) { this.open.delete(r.n); this.open.add(-r.n); } else { this.open.add(r.n); this.open.delete(-r.n); } cx.notify(); };
        return v_flex().id(`round-${r.n}`).rounded(8).border(1).border_color(isOpen ? t.border : alpha(t.border, "88"))
          .child(h_flex().id(`rh-${r.n}`).px(10).py(7).gap(10).items_center().cursor_pointer().hover((x) => x.bg(t.hover))
            .on_click((_e, cx) => toggle(cx))
            .child(div().w(12).text_color(t.dim).child(isOpen ? "▾" : "▸"))
            .child(div().font_semibold().text_size(12.5).text_color(t.foreground).child(`Round ${r.n}`))
            .child(r.decision ? this.pill(r.decision, c[r.decision] ?? t.dim, `rd-${r.n}`)
              : h_flex().gap(6).items_center().child(div().frames(SPIN, 90).text_color(c.active)).child(div().text_size(11).text_color(t.dim).child("reviewing")))
            .child(div().flex_1())
            .child(this.pill(`${sum(r, "blocking")} blocking`, c.blocking))
            .child(this.pill(`${sum(r, "major")} major`, c.major))
            .child(this.pill(`${sum(r, "minor")} minor`, c.minor)))
          .when(isOpen, (el) => el.child(v_flex().px(12).pb(10).gap(6)
            .children(r.reviewers.map((rv) => h_flex().id(`rv-${r.n}-${rv.name}`).gap(8).items_center().px(6).py(3).rounded(5)
              .cursor_pointer().hover((x) => x.bg(t.hover)).tooltip(rv.findings.map((f) => `[${f.severity}] ${f.title}`).join("\n") || "No findings")
              .on_click((_e, cx) => this.show(`Round ${r.n} · ${rv.name}`, rv.file, cx))
              .child(div().w(150).flex_none().truncate().text_size(12).text_color(t.foreground).child(rv.name))
              .child(h_flex().gap(4).children(["blocking", "major", "minor"].map((k) =>
                div().w(26).text_size(11).text_right().text_color(rv.counts[k] ? c[k] : alpha(t.dim, "88")).child(String(rv.counts[k])))))
              .child(div().flex_1().truncate().text_size(11).text_color(t.dim).child(rv.findings[0]?.title ?? "no findings"))))
            .when(Boolean(r.verdict), (el) => el.child(v_flex().gap(4).pt(4).border_t(1).border_color(t.border)
              .child(h_flex().gap(10).items_center()
                .child(div().text_size(11).font_semibold().text_color(t.dim).child("APPROVER"))
                .child(div().text_size(11).text_color(t.muted).child(`${r.fix.length} to fix · ${r.deferred} deferred · ${r.rejected} rejected`))
                .child(div().flex_1())
                .child(this.link(t, `vd-${r.n}`, "verdict ↗", (cx) => this.show(`Round ${r.n} · verdict`, r.verdict, cx)))
                .when(Boolean(r.checks), (el) => el.child(this.link(t, `ck-${r.n}`, "checks ↗", (cx) => this.show(`Round ${r.n} · checks`, r.checks, cx)))))
              .children(r.fix.slice(0, 12).map((f, i) => div().text_size(11.5).text_color(t.foreground).truncate().child(`• ${f}`)))))));
      }));
  }

  agentList(t, c) {
    const list = [...this.snap.agents].reverse();
    return this.card(t, "agents")
      .child(this.title(t, "Agents", `${list.length} launched`))
      .children(list.map((a, i) => h_flex().id(`ag-${i}`).gap(10).items_center().px(6).py(4).rounded(6).hover((x) => x.bg(t.hover))
        .child(a.status === "running" ? div().w(14).frames(SPIN, 90).text_color(c.active) : div().w(14).text_color(c.done).child("✓"))
        .child(div().flex_1().min_w(0).truncate().text_size(12).text_color(t.foreground).child(a.role || a.type || "agent"))
        .child(div().w(150).truncate().text_size(11).text_color(t.dim).child((a.type ?? "").replace(/^factory:/, "")))
        .child(div().w(60).text_right().text_size(11).text_color(t.dim).child(a.status === "running" ? ago(a.started) : dur(a.started, a.ended)))
        .child(h_flex().w(120).justify_end().gap(10)
          .when(Boolean(a.report), (el) => el.child(this.link(t, `rep-${i}`, "report", (cx) => this.show(`${a.role || a.type} — report`, a.report, cx))))
          .when(Boolean(a.transcript), (el) => el.child(this.link(t, `tr-${i}`, "transcript", (cx) => this.showTranscript(a, cx)))))));
  }

  timeline(t) {
    const evs = [...this.snap.events].reverse().filter((e) => !["agent_link"].includes(e.type));
    const label = (e) => {
      switch (e.type) {
        case "phase": return `${e.phase}: ${e.status}${e.reason ? " — " + e.reason : ""}`;
        case "gate": return `${e.phase} gate: ${e.status}`;
        case "slice": return `slice ${e.id} ${e.status}${e.name ? " — " + e.name : ""}${e.sha ? " (" + String(e.sha).slice(0, 7) + ")" : ""}`;
        case "round": return `review round ${e.n} ${e.status}${e.reviewers ? " — " + [].concat(e.reviewers).join(", ") : ""}`;
        case "verdict": return `round ${e.n} verdict: ${e.decision}`;
        case "agent_launch": return `launch: ${e.role ?? e.agent_type}`;
        case "agent_start": return `agent started (${e.agent_type})`;
        case "agent_stop": return `agent finished (${e.agent_type})`;
        case "session": return `session ${e.source ?? "bound"}${e.terminal ? " in " + e.terminal : ""}`;
        case "handoff": return `handed off to the worktree session`;
        default: return `${e.type}${e.text ? ": " + e.text : ""}`;
      }
    };
    return this.card(t, "timeline")
      .child(this.title(t, "Timeline", `${this.snap.events.length} recent events`))
      .children(evs.map((e, i) => h_flex().id(`ev-${i}`).gap(10).items_start()
        .child(div().w(72).flex_none().text_size(11).font_family("monospace").text_color(t.dim).child(hhmm(e.ts)))
        .child(div().flex_1().text_size(12).text_color(e.type.startsWith("agent") ? t.muted : t.foreground).child(label(e)))));
  }

  artifacts(t) {
    return h_flex().gap(6).flex_wrap().children(this.snap.artifacts.map((a) =>
      div().id(`art-${a.name}`).px(8).h(22).rounded(5).border(1).border_color(this.sel?.path === a.path ? t.accent : t.border)
        .text_size(11).text_color(t.muted).flex().items_center().cursor_pointer()
        .hover((s) => s.bg(t.hover).text_color(t.foreground))
        .on_click((_e, cx) => this.show(a.name, a.path, cx)).child(a.name)));
  }

  tabs(t) {
    const tab = (id, label) => div().id(`tab-${id}`).px(10).h(26).rounded(6).flex().items_center().cursor_pointer()
      .bg(this.tab === id ? t.hover : t.chrome).text_size(12)
      .text_color(this.tab === id ? t.foreground : t.muted)
      .on_click((_e, cx) => { this.tab = id; cx.notify(); }).child(label);
    return h_flex().gap(4).child(tab("run", "Run")).child(tab("agents", "Agents")).child(tab("timeline", "Timeline"));
  }

  viewer(t) {
    const s = this.sel;
    return v_flex().id("viewer").flex_1().h_full().min_w(0).min_h(0).border_l(1).border_color(t.border).bg(t.surface ?? t.chrome)
      .child(h_flex().px(14).h(36).flex_none().items_center().gap(10).border_b(1).border_color(t.border)
        .child(div().flex_1().truncate().text_size(12).font_semibold().text_color(t.foreground).child(s.title))
        .child(div().text_size(11).text_color(t.dim).truncate().max_w(260).child(base(s.path)))
        .child(this.link(t, "v-tab", "Open in tab", () => run("tab.new", { mod: "md-preview", props: { path: s.path }, name: s.title })))
        .child(this.link(t, "v-close", "✕", (cx) => { this.sel = null; cx.notify(); })))
      .child(s.text == null
        ? div().p(20).text_color(t.dim).child("Not written yet.")
        : div().id("v-scroll").flex_1().min_h(0).overflow_y_scrollbar()
          .child(div().px(22).py(16).text_size(13).text_color(t.foreground).child(TextView.markdown("v-md", s.text).selectable(true))));
  }

  render() {
    const t = theme();
    const c = this.colors(t);
    if (!this.snap) {
      return v_flex().size_full().bg(t.surface ?? t.chrome).p(24).gap(8)
        .child(div().text_color(t.foreground).font_semibold().child("Software factory"))
        .child(div().text_color(this.error ? c.fail : t.dim).text_size(12).child(this.error ?? `Loading ${this.feature()}…`));
    }
    const body = this.tab === "agents" ? [this.agentList(t, c)]
      : this.tab === "timeline" ? [this.timeline(t)]
      : [this.pipeline(t, c), this.now(t, c), this.build(t, c), this.review(t, c)].filter(Boolean);
    const left = v_flex().id("left").flex_1().h_full().min_w(0).min_h(0)
      .child(this.header(t, c))
      .child(h_flex().px(16).py(8).gap(12).items_center().border_b(1).border_color(t.border)
        .child(this.tabs(t)).child(div().flex_1()).child(this.artifacts(t)))
      .child(div().id("left-scroll").flex_1().min_h(0).overflow_y_scrollbar()
        .child(v_flex().p(14).gap(12).children(body)))
      .when(Boolean(this.error), (el) => el.child(div().px(16).py(6).text_size(11).text_color(c.fail).child(this.error)));
    return h_flex().size_full().items_start().bg(t.surface ?? t.chrome)
      .child(left)
      .when(Boolean(this.sel), (el) => el.child(this.viewer(t)));
  }
}
