// Software factory live dashboard for one feature.
// props: { feature: "<brain>/features/<slug>", plugin: "<plugin root>" }
//    or   { doc: "<file.md>", plugin, title }: a full-tab document preview (Mermaid rendered).
//    plus { tour: true, tour_speed: 1 } plays a scripted walkthrough (used to record the README video).
// Data comes from `factory.py snapshot` (state.md, plan.md, review rounds, events.jsonl written by
// the factory skills and its Claude Code hooks). Left: the run. Right: the selected artifact/report.

import { View, div, image, PathBuilder } from "gpui-kit";
import { v_flex, h_flex, TextView, ScrollHandle, Scrollbar, Editor, EditorState } from "gpui-base";
import { exec, readTextFile, props, theme, run, agents, checking, shared, setShared } from "herdr";
const theme_ = theme;

const PHASE_LABEL = { spec: "Spec", design: "Design", plan: "Plan", build: "Build", review: "Review", learn: "Learn" };
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const alpha = (c, a) => (typeof c === "string" && /^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(c) ? c.slice(0, 7) + a : c);
const base = (p) => (p ?? "").split("/").slice(-2).join("/");
// Fenced-code languages → the code view's language ids (it takes file-extension style names).
const LANG = { typescript: "js", ts: "js", tsx: "js", javascript: "js", jsx: "js", mjs: "js", golang: "go",
  rust: "rs", python: "py", bash: "sh", shell: "sh", zsh: "sh", console: "sh", yml: "yaml", toml: "yaml",
  jsonc: "json", terraform: "tf", protobuf: "proto", proto3: "proto" };
const CODE_LINE = 18, CODE_PAD = 20;
// The document viewer's share of the dashboard's width: dragged by the splitter, remembered across
// dashboards and restarts. Double-clicking the splitter puts it back to half.
const VIEW_KEY = "factory-dashboard.viewer_width", VIEW_MIN = 0.2, VIEW_MAX = 0.85;
const clampView = (f) => Math.min(VIEW_MAX, Math.max(VIEW_MIN, Number.isFinite(f) ? f : 0.5));
// Trackpad pinch → Herdr's own zoom (the one Cmd+= / Cmd+- drive), one step per this much pinch.
const PINCH_STEP = 0.12;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// Splits Markdown into runs of text, fenced code blocks and ```mermaid diagrams (numbered in order,
// matching the order `factory.py render-md` renders them in).
function splitDoc(text) {
  const parts = [], re = /^(```|~~~)[ \t]*([\w+#.-]*)[^\n]*\n([\s\S]*?)^\1[ \t]*$/gm;
  let pos = 0, m, mi = 0;
  while ((m = re.exec(text))) {
    if (m.index > pos) parts.push({ kind: "md", text: text.slice(pos, m.index) });
    const lang = (m[2] || "").toLowerCase(), code = m[3].replace(/\n$/, "");
    parts.push(lang === "mermaid" && m[1] === "```" ? { kind: "mermaid", code, n: mi++ } : { kind: "code", lang, code });
    pos = re.lastIndex;
  }
  if (pos < text.length) parts.push({ kind: "md", text: text.slice(pos) });
  return parts;
}

function isDark(t) {
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(t.background ?? t.surface ?? "");
  if (!m) return true;
  const [r, g, b] = m.slice(1).map((x) => parseInt(x, 16));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 128;
}

function ago(iso) {
  if (!iso) return "";
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
}
function dur(a, b) {
  if (!a || !b) return "";
  return secs((Date.parse(b) - Date.parse(a)) / 1000);
}
function secs(n) {
  if (n == null) return "";
  n = Math.max(0, Math.round(n));
  if (n < 60) return `${n}s`;
  if (n < 3600) return `${Math.floor(n / 60)}m${String(n % 60).padStart(2, "0")}s`;
  const h = Math.floor(n / 3600), m = Math.floor((n % 3600) / 60);
  return h < 24 ? `${h}h${String(m).padStart(2, "0")}m` : `${Math.floor(h / 24)}d${h % 24}h`;
}
// Token counts: 1.2M, 85k, 512.
function tok(n) {
  n = n || 0;
  return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${n}`;
}
const tokIn = (u) => (u ? (u.input || 0) + (u.cache_write || 0) + (u.cache_read || 0) : 0);
const tokTip = (u) => (u ? `input ${tok(u.input)} · cache write ${tok(u.cache_write)} · cache read ${tok(u.cache_read)} · output ${tok(u.output)}${u.turns ? ` · ${u.turns} turns` : ""}` : "no transcript yet");

// Money: $25.14, $0.06, <$0.01.
function usd(n) {
  n = n || 0;
  if (n > 0 && n < 0.01) return "<$0.01";
  return n >= 100 ? `$${Math.round(n)}` : `$${n.toFixed(2)}`;
}
const pct = (x) => (x == null ? "–" : `${Math.round(x * 100)}%`);

// Chart colours: the validated reference palette (light and dark steps of the same hues). Models
// keep their colour on every chart (opus, sonnet, haiku, fable); token kinds use the next four slots.
const PAL = {
  light: ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
  dark: ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c", "#9085e9", "#e66767"],
};
const KINDS = [["input", "Input (uncached)"], ["cache_write", "Cache write"], ["cache_read", "Cache read"], ["output", "Output"]];
const PHASE_NAME = { ...PHASE_LABEL, done: "After done" };

function hhmm(iso) {
  // Formatted by hand: the script engine ignores toLocale*String options.
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const p2 = (n) => String(n).padStart(2, "0");
  return `${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
}

export default class FactoryDashboard extends View {
  init(_props, cx) {
    this.snap = null;
    this.error = null;
    this.sel = null;          // { title, path, text }
    this.open = new Set();    // expanded review rounds
    this.tab = props()?.view ?? "run"; // run | graph | agents | timeline | cost
    this.focus = null;        // selected graph node id
    this.gview = props()?.graph ?? "flow"; // flow | lanes | loop
    this.gscroll = ScrollHandle.new();
    this.autoscroll = true;
    this.lastCols = 0;
    this.tlAll = true;        // timeline: every event, or milestones only
    this.srcMode = Boolean(props()?.src); // document viewer: rendered (false) or Markdown source (true)
    if (props()?.doc) this.sel = { title: props().title ?? base(props().doc), path: props().doc, text: null };
    this.costMode = props()?.cost_mode ?? "usd"; // cost tab: "usd" or "tokens"
    this.lim = null;          // account-wide plan-limit report (factory.py limits)
    this.viewFrac = clampView(Number(shared(VIEW_KEY) ?? 0.5));
    this.drag = null;         // splitter drag in progress
    this.pinch = 0;           // pinch accumulated towards the next zoom step
    this.load(cx);
    if (checking()) return;
    cx.timer.every(2000, (cx) => this.load(cx));
    if (this.tab === "cost") this.loadLimits(cx);
    cx.timer.every(30000, (cx) => { if (this.tab === "cost") this.loadLimits(cx); });
    if (props()?.tour) this.startTour(cx);
  }

  feature() { return props()?.feature ?? ""; }

  // Account-wide usage scans every local transcript (cached per file), so it is polled slowly and
  // only while the Cost tab is open.
  loadLimits(cx) {
    if (this.limBusy) return;
    this.limBusy = true;
    cx.spawn(async (cx) => {
      try {
        const r = await exec("python3", [`${this.plugin()}/scripts/factory.py`, "limits", this.feature()], { timeout: 120000 });
        if (r.code === 0) { this.lim = JSON.parse(r.stdout); this.limErr = null; }
        else this.limErr = (r.stderr || r.stdout || "limits failed").trim();
      } catch (e) { this.limErr = String(e); }
      this.limBusy = false;
      cx.notify();
    });
  }
  plugin() { return props()?.plugin ?? ""; }

  load(cx) {
    cx.spawn(async (cx) => {
      if (!props()?.doc) try {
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
      const sel = this.sel;
      if (sel?.path) {
        let text = null;
        try { text = await readTextFile(sel.path); } catch {}
        if (sel !== this.sel) return;
        const theme = isDark(theme_()) ? "dark" : "light";
        if (text !== sel.text || theme !== sel.theme) { this.setDoc(sel, text); sel.diagrams = null; sel.renderFailedAt = null; cx.notify(); }
        // A render that failed because mermaid-cli was missing (or the call itself failed) is retried
        // every 10s, so installing it takes effect without reopening; syntax errors wait for an edit.
        const retry = sel.diagrams && sel.renderFailedAt && Date.now() - sel.renderFailedAt > 10000;
        if (sel.parts?.some((p) => p.kind === "mermaid") && (!sel.diagrams || retry) && !sel.rendering) {
          sel.rendering = true;
          cx.notify();
          try {
            const r = await exec("python3", [`${this.plugin()}/scripts/factory.py`, "render-md", sel.path, "--theme", theme], { timeout: 180000 });
            if (r.code === 0) {
              sel.diagrams = JSON.parse(r.stdout).segments.filter((g) => g.kind !== "md");
              sel.renderError = null;
              sel.renderFailedAt = sel.diagrams.some((g) => g.missing) ? Date.now() : null;
            } else { sel.diagrams = []; sel.renderError = (r.stderr || r.stdout).trim(); sel.renderFailedAt = Date.now(); }
          } catch (e) { sel.diagrams = []; sel.renderError = String(e); sel.renderFailedAt = Date.now(); }
          sel.rendering = false;
          cx.notify();
        }
      }
    });
  }

  // Every document the dashboard opens (artifacts, agent reports, transcripts, "Open in tab") goes
  // through here: Markdown text, syntax-coloured code blocks, and rendered Mermaid diagrams.
  setDoc(sel, text) {
    this.dropDoc(sel);
    const t = theme_();
    sel.text = text;
    sel.theme = isDark(t) ? "dark" : "light";
    sel.parts = text == null ? null : splitDoc(text);
    sel.editors = [];
    for (const p of sel.parts ?? []) {
      if (p.kind !== "code") continue;
      const opts = { value: p.code, readonly: true, line_numbers: false, folding: false, font_size: 12,
        syntax: { keyword: t.ansi5, string: t.ansi2, comment: t.dim, function: t.ansi4, type: t.ansi3,
          number: t.ansi1, constant: t.ansi6, boolean: t.ansi6 } };
      try { p.ed = EditorState.new({ ...opts, language: LANG[p.lang] ?? (p.lang || "txt") }); }
      catch { p.ed = EditorState.new({ ...opts, language: "txt" }); }
      sel.editors.push(p.ed);
    }
    if (text != null) this.makeSource(sel);
  }
  dropDoc(sel) {
    for (const e of sel?.editors ?? []) { try { e.release(); } catch {} }
    try { sel?.src?.release(); } catch {}
    if (sel) { sel.editors = []; sel.src = null; }
  }
  // The Markdown source as a read-only, highlighted code view. Editor state can't be created
  // during render, so setDoc builds it whenever the document's text changes.
  makeSource(sel) {
    const t = theme_();
    sel.src = EditorState.new({ language: "markdown", value: sel.text ?? "", readonly: true, soft_wrap: true,
      line_numbers: true, folding: false, font_size: 12,
      syntax: { heading: t.ansi4, strong: t.ansi5, emphasis: t.ansi6, code: t.ansi2, quote: t.dim,
        list: t.ansi3, link: t.ansi4, keyword: t.ansi5, string: t.ansi2, comment: t.dim } });
  }

  show(title, path, cx) {
    this.dropDoc(this.sel);
    this.sel = { title, path, text: null };
    this.load(cx);
    cx.notify();
  }

  showTranscript(a, cx) {
    if (!a.transcript) return;
    const out = `${this.feature()}/agents/${a.id}.transcript.md`;
    this.dropDoc(this.sel);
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
    return this.hot(div().id(id).px(4).rounded(4).border(1).border_color(alpha(t.border, "00")).text_size(11).text_color(t.muted).cursor_pointer().hover((s) => s.text_color(t.foreground))
      .on_click((_e, cx) => { cx.stop_propagation(); onClick(cx); }).child(label), id, t);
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
        .child(h_flex().gap(8).items_center().min_w(0)
          .child(div().text_size(15).font_semibold().text_color(t.foreground).truncate().child(st.title || st.slug || "feature"))
          .when(Boolean(s.mode), (el) => el.child(div().id("mode").flex_none()
            .tooltip(s.mode === "lean"
              ? "Lean mode: the conductor builds every slice in its session; one combined reviewer (plus triggered specialists) gives the verdict; up to " + s.max_rounds + " rounds"
              : "Full mode: a fresh implementer per slice; reviewers scaled by diff size and risk; the approver gives the verdict; up to " + s.max_rounds + " rounds")
            .child(this.pill(s.mode, s.mode === "lean" ? c.active : c.waiting)))))
        .child(div().text_size(11).text_color(t.dim).truncate()
          .child(`${st.slug ?? ""} · ${st.size ?? "?"} · branch ${st.branch ?? "—"}${st.worktree ? " · " + st.worktree.replace(/^.*\//, "") : ""}${s.durations?.total ? " · " + secs(s.durations.active_time ?? s.durations.total) + " active of " + secs(s.durations.total) + (st.phase === "done" ? " total" : " so far") : ""}`)))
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
      return this.hot(v_flex().id(`ph-${p.id}`).flex_1().min_w(0).items_center().gap(5).py(8).rounded(8).border(1).border_color(alpha(t.border, "00"))
        .cursor_pointer().hover((x) => x.bg(t.hover))
        .tooltip(p.artifact ? `Open ${base(p.artifact)}` : "No artifact yet")
        .on_click((_e, cx) => p.artifact && this.show(PHASE_LABEL[p.id], p.artifact, cx))
        .child(div().size(28).rounded(14).border(2).border_color(col)
          .bg(p.status === "done" ? alpha(col, "40") : p.status === "pending" ? t.chrome : alpha(col, "22"))
          .flex().items_center().justify_center().text_size(12).font_semibold().text_color(t.foreground)
          .child(live ? div().frames(SPIN, 90).text_color(col) : div().child(p.status === "done" ? "✓" : p.status === "waiting" ? "!" : "·")))
        .child(div().text_size(12).font_semibold().text_color(p.status === "pending" ? t.dim : t.foreground).child(PHASE_LABEL[p.id]))
        .child(div().text_size(10.5).text_color(p.status === "waiting" ? c.waiting : t.dim).truncate().child(extra(p) || " "))
        .child(div().text_size(10.5).font_family("monospace").text_color(t.muted).child(s.durations?.phases?.[p.id] ? secs(s.durations.phases[p.id].wall) : " ")), `ph-${p.id}`, t);
    };
    const parts = [];
    s.phases.forEach((p, i) => {
      if (i) parts.push(div().w(14).h(2).mt(-22).bg(s.phases[i - 1].status === "done" ? c.done : t.border));
      parts.push(node(p));
    });
    return this.card(t, "pipeline").child(h_flex().items_center().children(parts));
  }

  durations(t, c) {
    const d = this.snap.durations;
    if (!d?.total) return null;
    const max = Math.max(1, ...Object.values(d.phases).map((p) => p.wall));
    const W = 220;
    // The bar is the phase's wall time: active time (the factory working) then your time (waiting on you).
    const rows = Object.entries(d.phases).map(([id, p]) => {
      const w = Math.max(3, Math.round((p.wall / max) * W));
      const wy = p.wall ? Math.round((p.human / p.wall) * w) : 0;
      return h_flex().id(`dur-${id}`).gap(10).items_center()
        .tooltip(`${PHASE_LABEL[id]}: ${secs(p.wall)} wall · ${secs(p.active_time ?? p.wall)} active (the factory working) · `
          + `${secs(p.human)} yours (waiting on you${p.gates ? `, ${secs(p.gates)} of it at the gate` : ""}) · agents ran ${secs(p.agents)}`)
        .child(div().w(56).text_size(12).text_color(t.foreground).child(PHASE_LABEL[id]))
        .child(div().w(64).text_right().text_size(12).font_family("monospace").text_color(p.active ? c.active : t.foreground).child(secs(p.active_time ?? p.wall)))
        .child(div().w(W).flex_none().h(8).rounded(4).bg(alpha(t.border, "66"))
          .child(h_flex().h(8).w(w)
            .child(div().h(8).rounded_l(4).when(!wy, (x) => x.rounded_r(4)).bg(p.active ? c.active : c.done).w(w - wy))
            .when(wy > 0, (x) => x.child(div().h(8).rounded_r(4).when(wy === w, (y) => y.rounded_l(4)).bg(alpha(c.waiting, "aa")).w(wy)))))
        .child(div().w(230).text_size(11).text_color(t.dim).truncate()
          .child(`agents ${secs(p.agents)} · yours ${secs(p.human)}${p.gates ? ` (gate ${secs(p.gates)})` : ""} · wall ${secs(p.wall)}`));
    });
    const done = this.snap.state.phase === "done";
    return this.card(t, "durations")
      .child(this.title(t, "Durations", `${secs(d.active_time ?? d.total)} active · ${secs(d.human ?? 0)} yours · `
        + `${secs(d.total)} ${done ? "total" : "so far"} · since ${hhmm(d.start)}`))
      .children(rows)
      .child(h_flex().gap(14).items_center().text_size(10.5).text_color(t.dim)
        .child(h_flex().gap(5).items_center().child(div().size(8).rounded(2).bg(c.done)).child("active"))
        .child(h_flex().gap(5).items_center().child(div().size(8).rounded(2).bg(alpha(c.waiting, "aa"))).child("waiting on you"))
        .when(d.tracked === false, (x) => x.child(div().child("· recorded before turn tracking: only gate waits count as yours"))));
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
        .when(Boolean(a.model), (el) => el.child(this.pill(a.model, t.muted)))
        .when(Boolean(a.usage), (el) => el.child(div().id(`run-tok-${i}`).text_size(11).font_family("monospace").text_color(t.dim)
          .tooltip(tokTip(a.usage)).child(`${tok(tokIn(a.usage))} / ${tok(a.usage.output)}`)))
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
                .child(div().text_size(11).font_semibold().text_color(t.dim).child(s.mode === "lean" ? "VERDICT · COMBINED REVIEWER" : "APPROVER"))
                .child(div().text_size(11).text_color(t.muted).child(`${r.fix.length} to fix · ${r.deferred} deferred · ${r.rejected} rejected`))
                .child(div().flex_1())
                .child(this.link(t, `vd-${r.n}`, "verdict ↗", (cx) => this.show(`Round ${r.n} · verdict`, r.verdict, cx)))
                .when(Boolean(r.checks), (el) => el.child(this.link(t, `ck-${r.n}`, "checks ↗", (cx) => this.show(`Round ${r.n} · checks`, r.checks, cx)))))
              .children(r.fix.slice(0, 12).map((f, i) => div().text_size(11.5).text_color(t.foreground).truncate().child(`• ${f}`)))))));
      }));
  }


  // ---------------------------------------------------------------- graph
  // Three ways to look at the same run: Flow (stages left → right), Swimlanes (one row per role,
  // time left → right) and Loop (the review cycle as a single diagram with counters).

  graph(t, c) {
    const g = this.snap.graph ?? { columns: [], edges: [] };
    if (!g.columns.length) return this.card(t, "graph").child(div().text_size(12).text_color(t.muted).child("No agents yet."));
    const seg = (id, label) => this.hot(div().id(`gv-${id}`).border(1).border_color(alpha(t.border, "00")).px(9).h(22).rounded(5).flex().items_center().cursor_pointer()
      .bg(this.gview === id ? t.hover : t.chrome).text_size(11.5).text_color(this.gview === id ? t.foreground : t.muted)
      .on_click((_e, cx) => { this.gview = id; this.focus = null; cx.notify(); }).child(label), `gv-${id}`, t);
    const nodes = g.columns.flatMap((col) => col.nodes);
    const body = this.gview === "lanes" ? this.graphLanes(t, c, g) : this.gview === "loop" ? this.graphLoop(t, c, g) : this.graphFlow(t, c, g);
    return this.card(t, "graph")
      .child(h_flex().gap(10).items_center()
        .child(this.title(t, "Agent graph", `${nodes.filter((n) => n.kind === "agent" && n.status !== "pending").length} agents · ${g.edges.length} hand-offs`))
        .child(div().flex_1())
        .child(h_flex().gap(2).p(2).rounded(7).border(1).border_color(t.border)
          .child(seg("flow", "Flow")).child(seg("lanes", "Swimlanes")).child(seg("loop", "Loop"))))
      .child(this.legend(t, c))
      .child(body);
  }

  legend(t, c) {
    const sw = (col, label, ring) => h_flex().gap(5).items_center()
      .child(ring ? div().size(9).rounded(2).border(1).border_color(col) : div().size(9).rounded(2).bg(col)).child(label);
    return h_flex().gap(14).items_center().text_size(11).text_color(t.dim)
      .child(sw(c.done, "done")).child(sw(c.active, "running")).child(sw(t.dim, "next", true)).child(sw(c.waiting, "you"))
      .child(div().flex_1())
      .child(div().child(this.focus ? "click again: transcript · click empty space: clear" : "click a node: highlight its hand-offs + open its report"));
  }

  statusCol(t, c, st) {
    return { done: c.done, running: c.active, pending: t.dim, waiting: c.waiting, approved: c.done, active: c.active }[st] ?? t.dim;
  }

  clickNode(n, cx) {
    if (n.kind === "gate") { this.jump(); return; }
    const again = this.focus === n.id;
    this.focus = n.id;
    if (n.report && !again) this.show(`${n.role || n.label} — report`, n.report, cx);
    else if (n.transcript) this.showTranscript({ id: n.id, role: n.role, type: n.type, transcript: n.transcript }, cx);
    cx.notify();
  }

  // One node box. `w`/`h` given by the layout.
  nodeBox(t, c, n, x, y, w, h, near) {
    const col = this.statusCol(t, c, n.status), sel = this.focus === n.id, dim = this.focus && !near.has(n.id) && !sel;
    const gate = n.kind === "gate";
    const typ = (n.type ?? "").replace(/^factory:/, "");
    const time = n.status === "running" ? ago(n.started) : dur(n.started, n.ended);
    const tone = n.sub === "FIX" ? c.FIX : n.sub === "DONE" ? c.DONE : n.sub === "ESCALATE" ? c.ESCALATE : t.dim;
    return v_flex().id(`gn-${n.id}`).absolute().left(x).top(y).w(w).h(h).px(10).justify_center().gap(2)
      .rounded(gate ? h / 2 : 8).bg(n.status === "pending" ? t.chrome : alpha(col, sel ? "40" : "22"))
      .border(sel ? 2 : 1).border_color(sel ? t.accent : col)
      .when(dim, (el) => el.opacity(0.3))
      .cursor_pointer().hover((s) => s.bg(alpha(col, "38")))
      .tooltip([n.role || n.label, n.stage, typ, n.model, time && `took ${time}`, n.usage && `tokens in / out ${tok(tokIn(n.usage))} / ${tok(n.usage.output)}`].filter(Boolean).join("\n"))
      .on_click((_e, cx) => { cx.stop_propagation(); this.clickNode(n, cx); })
      .child(h_flex().gap(6).items_center()
        .child(n.status === "running" ? div().w(12).frames(SPIN, 90).text_color(col)
          : div().w(12).text_size(11).text_color(col).child(n.status === "pending" ? "○" : gate ? (n.status === "waiting" ? "!" : "✓") : "✓"))
        .child(div().flex_1().min_w(0).truncate().text_size(12).font_semibold().text_color(n.status === "pending" ? t.muted : t.foreground).child(n.label)))
      .when(h >= 40, (el) => el.child(div().pl(18).truncate().text_size(10.5).text_color(tone)
        .child(n.sub ?? (gate ? "" : [typ, n.model, time].filter(Boolean).join(" · ")))));
  }

  // Draws edges between positioned nodes. pos[id] = {x, y, w, h, col}.
  edges(t, c, g, pos, W, H, opts = {}) {
    const els = [], labels = new Map(), sel = this.focus;
    const byCol = {};
    for (const [id, p] of Object.entries(pos)) if (!p.n.side) (byCol[p.col] ??= []).push(p);
    const fan = new Set(); // (source, target column) pairs drawn as one trunk + bracket
    const brackets = new Map();
    const layer = (path, color) => els.push(div().absolute().left(0).top(0).w(W).h(H).child(window.paint_path(path, color)));
    for (const e of g.edges) {
      const a = pos[e.from], b = pos[e.to];
      if (!a || !b) continue;
      const hot = sel && (e.from === sel || e.to === sel);
      const live = b.n.status === "running" || b.n.status === "waiting";
      const pending = b.n.status === "pending";
      const color = hot ? t.accent : live ? c.active : alpha(t.muted, sel ? "40" : pending ? "66" : "99");
      const wid = hot || live ? 2 : 1.2;
      if (e.side) { // anchor ↔ side box: down on the left, back up on the right
        const out = Boolean(b.n.side), sp = out ? b : a, an = out ? a : b;
        const x = out ? sp.x + 12 : sp.x + sp.w - 12, top = an.y + an.h, bot = sp.y;
        const sc = hot ? t.accent : sp.n.status === "running" ? c.active : alpha(t.muted, sel ? "40" : "88");
        layer(PathBuilder.stroke(hot ? 2 : 1).dash_array([3, 3]).move_to(x, top).line_to(x, bot).build(), sc);
        layer(PathBuilder.fill().add_polygon(out ? [[x, bot], [x - 4, bot - 7], [x + 4, bot - 7]] : [[x, top], [x - 4, top + 7], [x + 4, top + 7]], true).build(), sc);
        continue;
      }
      const many = opts.bracket && (byCol[b.col]?.length ?? 0) > 2 && a.col !== b.col;
      const y1 = a.y + a.h / 2;
      let x2 = b.x, y2 = b.y + b.h / 2;
      if (many) {
        const br = brackets.get(b.col) ?? { x: b.x - 14, ys: byCol[b.col].map((p) => p.y + p.h / 2), hot: false, live: false };
        br.hot ||= hot; br.live ||= live; brackets.set(b.col, br);
        const k = `${e.from}>${b.col}`;
        if (fan.has(k)) continue;
        fan.add(k);
        x2 = br.x; y2 = (Math.min(...br.ys) + Math.max(...br.ys)) / 2;
      }
      const x1 = a.x + a.w;
      const mx = (x1 + x2) / 2;
      let pb = PathBuilder.stroke(wid);
      if (pending) pb = pb.dash_array([4, 4]);
      if (x2 > x1) pb = pb.move_to(x1, y1).cubic_bezier_to(x2, y2, mx, y1, mx, y2);
      else { // backwards (same column / loop back): arc below
        const dy = Math.max(a.y + a.h, b.y + b.h) + 26;
        pb = pb.move_to(a.x + a.w / 2, a.y + a.h).cubic_bezier_to(b.x + b.w / 2, b.y + b.h, a.x + a.w / 2, dy, b.x + b.w / 2, dy);
      }
      layer(pb.build(), color);
      if (!many && x2 > x1) layer(PathBuilder.fill().add_polygon([[x2, y2], [x2 - 7, y2 - 4], [x2 - 7, y2 + 4]], true).build(), color);
      const k = `${a.col}>${b.col}>${e.label ?? ""}`;
      if (opts.labels !== false && e.label && x2 > x1 && !labels.has(k)) labels.set(k, { x: mx, y: (y1 + y2) / 2, text: e.label, hot });
    }
    for (const br of brackets.values()) {
      const color = br.hot ? t.accent : br.live ? c.active : alpha(t.muted, sel ? "40" : "99");
      const top = Math.min(...br.ys), bot = Math.max(...br.ys);
      let pb = PathBuilder.stroke(br.hot ? 2 : 1.2).move_to(br.x, top).line_to(br.x, bot);
      for (const y of br.ys) pb = pb.move_to(br.x, y).line_to(br.x + 10, y);
      layer(pb.build(), color);
    }
    const labelEls = [...labels.values()].map((l, i) => div().id(`gl-${i}`).absolute().left(l.x - 46).top(l.y - 9).w(92)
      .flex().justify_center().child(div().px(5).h(16).rounded(4).bg(t.chrome).border(1).border_color(l.hot ? t.accent : t.border)
        .text_size(9.5).text_color(l.hot ? t.foreground : t.dim).flex().items_center().child(l.text)));
    return [...els, ...labelEls];
  }

  near(g) {
    const s = this.focus;
    return new Set(s ? g.edges.filter((e) => e.from === s || e.to === s).flatMap((e) => [e.from, e.to]) : []);
  }

  canvas(t, id, W, H, children, scroll) {
    if (this.tourV) this.tourW = W;
    const inner = div().id(`${id}-canvas`).relative().w(W).h(H).flex_none().when(Boolean(this.tourV), (el) => el.left(-(this.tourX ?? 0)))
      .on_click((_e, cx) => { if (this.focus) { this.focus = null; cx.notify(); } })
      .children(children);
    // A plain scroll area plus its own always-visible bar: overflow_x_scrollbar's bar follows the
    // theme and only shows while scrolling, so a mouse user never sees there is more to the right.
    const sc = h_flex().id(`${id}-scroll`).w_full().overflow_x_scroll();
    const area = (scroll || this.tourV ? sc.track_scroll(scroll ?? this.gscroll) : sc).child(inner).child(div().id(`${id}-end`).flex_none().w(1).h(1));
    return v_flex().id(`${id}-wrap`).w_full().child(area)
      .child(div().id(`${id}-bar`).w_full().h(10).flex_none().child(Scrollbar.horizontal(`${id}-scroll`).mode("always")));
  }

  // ---- Flow: one column per stage, left → right; stage bands on top; auto-scrolls to the live end.
  graphFlow(t, c, g) {
    const CW = 160, GAP = 58, NH = 46, NG = 10, BAND = 22, HEAD = 20, PAD = 14, SH = 30, SGAP = 26;
    const main = (col) => col.nodes.filter((n) => !n.side), sides = (col) => col.nodes.filter((n) => n.side);
    const tallest = Math.max(...g.columns.map((col) => main(col).length));
    let H = BAND + HEAD + tallest * (NH + NG) + PAD + 20;
    const pos = {}, bands = [];
    g.columns.forEach((col, ci) => {
      const x = PAD + 16 + ci * (CW + GAP);
      const m = main(col);
      const y0 = BAND + HEAD + ((tallest - m.length) * (NH + NG)) / 2;
      m.forEach((n, ni) => { pos[n.id] = { x, y: y0 + ni * (NH + NG), w: CW, h: NH, col: ci, n }; });
      // Research/helper agents: at the side of (below) the step they ran during.
      let ys = y0 + m.length * (NH + NG) - NG + SGAP;
      sides(col).forEach((n) => { pos[n.id] = { x: x + 14, y: ys, w: CW - 28, h: SH, col: ci, n }; ys += SH + NG; });
      H = Math.max(H, ys + PAD);
      const last = bands[bands.length - 1];
      if (last && last.lane === col.lane) { last.x2 = x + CW; last.label = col.lane_label; }
      else bands.push({ lane: col.lane, label: col.lane_label, x1: x, x2: x + CW });
    });
    const W = PAD * 2 + 16 + g.columns.length * (CW + GAP);
    const near = this.near(g);
    const bandCol = (l) => (/FIX/.test(l) ? c.FIX : /DONE/.test(l) ? c.DONE : /ESCALATE/.test(l) ? c.ESCALATE : t.muted);
    const bandEls = bands.flatMap((b, i) => [
      div().absolute().left(b.x1 - 14).top(0).w(b.x2 - b.x1 + 28).h(H - 6).rounded(8)
        .bg(alpha(t.foreground, i % 2 ? "07" : "03")).border(1).border_color(alpha(t.border, "77")),
      div().absolute().left(b.x1 - 4).top(4).w(b.x2 - b.x1).truncate().text_size(10.5).font_semibold().text_color(bandCol(b.label)).child(b.label.toUpperCase()),
    ]);
    const heads = g.columns.map((col, ci) => div().absolute().left(PAD + 16 + ci * (CW + GAP)).top(BAND).w(CW).truncate()
      .text_size(10).text_color(alpha(t.dim, "cc")).child(col.label));
    // Auto-scroll to the newest column when the graph grows.
    if (this.autoscroll && g.columns.length !== this.lastCols) { this.lastCols = g.columns.length; this.gscroll.scroll_to_item(1); }
    return v_flex().gap(6)
      .child(this.canvas(t, "flow", W, H, [...bandEls, ...heads, ...this.edges(t, c, g, pos, W, H, { bracket: true }),
        ...Object.values(pos).map((p) => this.nodeBox(t, c, p.n, p.x, p.y, p.w, p.h, near))], this.gscroll))
      .child(h_flex().gap(8).items_center().text_size(11).text_color(t.dim)
        .child(div().id("autoscroll").cursor_pointer().text_color(this.autoscroll ? t.foreground : t.dim)
          .on_click((_e, cx) => { this.autoscroll = !this.autoscroll; cx.notify(); })
          .child(`${this.autoscroll ? "☑" : "☐"} follow the live end`))
        .child(div().child("· scroll sideways for history")));
  }

  // ---- Swimlanes: one row per role, time (execution order) left → right.
  graphLanes(t, c, g) {
    const ROLES = [
      ["you", "You", (n) => n.kind === "gate"],
      ["research", "Research", (n) => /^(Explore|general-purpose)$/.test(n.type ?? "")],
      ["tests", "Test writer", (n) => /test-writer/.test(n.type ?? "")],
      ["impl", this.snap.mode === "lean" ? "Conductor" : "Implementer", (n) => /implementer/.test(n.type ?? "") || /^(slice|fix)-/.test(n.id)],
      ["review", "Reviewers", (n) => /reviewer/.test(n.type ?? "")],
      ["approver", this.snap.mode === "lean" ? "Verdict" : "Approver", (n) => /approver/.test(n.type ?? "") || /^(appr|verd)-/.test(n.id)],
    ];
    ROLES.push(["side", "At the side", (n) => Boolean(n.side)]);
    const roleOf = (n) => (n.side ? "side" : (ROLES.find(([, , f]) => f(n)) ?? ROLES[1])[0]);
    const LW = 108, CW = 128, NH = 32, NG = 6, GAP = 20, PAD = 10;
    // Columns keep their order; within a column, nodes of the same role stack.
    const rows = {}, colX = [];
    let x = LW + PAD;
    g.columns.forEach((col, ci) => { colX[ci] = x; x += CW + GAP; });
    const W = x + PAD;
    const stackMax = {};
    g.columns.forEach((col) => {
      const per = {};
      col.nodes.forEach((n) => { const r = roleOf(n); per[r] = (per[r] ?? 0) + 1; });
      for (const [r, k] of Object.entries(per)) stackMax[r] = Math.max(stackMax[r] ?? 0, k);
    });
    let y = 0;
    const rowY = {};
    const rowEls = [];
    ROLES.forEach(([id, label], i) => {
      if (!stackMax[id]) return;
      const h = stackMax[id] * (NH + NG) + 12;
      rowY[id] = y;
      rowEls.push(div().absolute().left(0).top(y).w(W).h(h).bg(alpha(t.foreground, i % 2 ? "06" : "02")).border_b(1).border_color(alpha(t.border, "66")),
        div().absolute().left(PAD).top(y + h / 2 - 8).w(LW - PAD).text_size(11).font_semibold().text_color(t.muted).child(label));
      rows[id] = h;
      y += h;
    });
    const H = y;
    const pos = {};
    g.columns.forEach((col, ci) => {
      const k = {};
      col.nodes.forEach((n) => {
        const r = roleOf(n), i = k[r] = (k[r] ?? -1) + 1;
        pos[n.id] = { x: colX[ci], y: rowY[r] + 6 + i * (NH + NG), w: CW, h: NH, col: ci, n };
      });
    });
    // Stage separators.
    const seps = [];
    g.columns.forEach((col, ci) => {
      if (ci && col.lane !== g.columns[ci - 1].lane) seps.push(div().absolute().left(colX[ci] - GAP / 2).top(0).w(1).h(H).bg(alpha(t.border, "cc")),
        div().absolute().left(colX[ci] - GAP / 2 + 4).top(2).text_size(9.5).text_color(t.dim).child(col.lane_label));
    });
    const near = this.near(g);
    return this.canvas(t, "lanes", W, H, [...rowEls, ...seps, ...this.edges(t, c, g, pos, W, H, { labels: false }),
      ...Object.values(pos).map((p) => this.nodeBox(t, c, p.n, p.x, p.y, p.w, p.h, near))]);
  }

  // ---- Loop: the factory as a fixed diagram; counters and the live step light up.
  graphLoop(t, c, g) {
    const s = this.snap, nodes = g.columns.flatMap((col) => col.nodes);
    const count = (f) => nodes.filter((n) => n.kind === "agent" && n.status !== "pending" && f(n)).length;
    const live = (f) => nodes.some((n) => n.status === "running" && f(n));
    const typ = (re) => (n) => re.test(n.type ?? "");
    const ph = Object.fromEntries(s.phases.map((p) => [p.id, p.status]));
    const rounds = s.rounds.length, last = [...s.rounds].reverse().find((r) => r.decision);
    const steps = [
      { id: "spec", label: "Spec", sub: "you + research", x: 0, y: 0, st: ph.spec },
      { id: "design", label: "Design", sub: `critique ×${count(typ(/architecture-reviewer|api-reviewer/))}`, x: 1, y: 0, st: ph.design },
      { id: "plan", label: "Plan", sub: `${s.slices.length} slices`, x: 2, y: 0, st: ph.plan },
      s.mode === "lean"
        ? { id: "impl", label: "Conductor", sub: `${s.slices_done}/${s.slices.length} slices · in session`, x: 3, y: 0, st: live((n) => /^(slice|fix)-/.test(n.id)) ? "running" : ph.build, f: (n) => /^(slice|fix)-/.test(n.id) }
        : { id: "impl", label: "Implementer", sub: `${s.slices_done}/${s.slices.length} slices · ${count(typ(/implementer/))} runs`, x: 3, y: 0, st: live(typ(/implementer/)) ? "running" : ph.build, f: typ(/implementer/) },
      { id: "tests", label: "Test writer", sub: `${count(typ(/test-writer/))} run`, x: 3, y: 1, st: live(typ(/test-writer/)) ? "running" : count(typ(/test-writer/)) ? "done" : "pending", f: typ(/test-writer/) },
      { id: "rev", label: "Reviewers", sub: `${count(typ(/reviewer/)) - count(typ(/architecture-reviewer|api-reviewer/)) + (count(typ(/reviewer/)) ? 0 : 0)} runs · ${rounds} rounds`, x: 4, y: 0, st: live(typ(/reviewer/)) ? "running" : ph.review === "pending" ? "pending" : "done", f: typ(/reviewer/) },
      s.mode === "lean"
        ? { id: "appr", label: "Verdict", sub: last ? `round ${last.n}: ${last.decision}` : "combined reviewer", x: 5, y: 0, st: live((n) => /^verd-/.test(n.id)) ? "running" : last ? "done" : "pending", f: (n) => /^verd-/.test(n.id) }
        : { id: "appr", label: "Approver", sub: last ? `round ${last.n}: ${last.decision}` : "—", x: 5, y: 0, st: live(typ(/approver/)) ? "running" : count(typ(/approver/)) ? "done" : "pending", f: typ(/approver/) },
      { id: "learn", label: "Learn", sub: "you promote", x: 6, y: 0, st: ph.learn },
    ];
    const BW = 134, BH = 52, GX = 54, GY = 70, PAD = 16;
    const P = {};
    steps.forEach((st) => { P[st.id] = { x: PAD + st.x * (BW + GX), y: PAD + 22 + st.y * (BH + GY) }; });
    const W = PAD * 2 + 7 * BW + 6 * GX, H = PAD * 2 + 22 + 2 * BH + GY + 40;
    const els = [];
    const line = (pb, color) => els.push(div().absolute().left(0).top(0).w(W).h(H).child(window.paint_path(pb.build(), color)));
    const arrow = (x, y, color, dir = "right") => line(PathBuilder.fill().add_polygon(dir === "right" ? [[x, y], [x - 7, y - 4], [x - 7, y + 4]]
      : dir === "up" ? [[x, y], [x - 4, y + 7], [x + 4, y + 7]] : [[x, y], [x - 4, y - 7], [x + 4, y - 7]], true), color);
    const lab = (x, y, text, col) => els.push(div().absolute().left(x - 50).top(y - 9).w(100).flex().justify_center()
      .child(div().px(5).h(16).rounded(4).bg(t.chrome).border(1).border_color(col ?? t.border).text_size(9.5).text_color(col ?? t.dim).flex().items_center().child(text)));
    const fwd = (a, b, text, hot) => {
      const x1 = P[a].x + BW, y = P[a].y + BH / 2, x2 = P[b].x;
      const col = hot ?? alpha(t.muted, "aa");
      line(PathBuilder.stroke(hot ? 2 : 1.4).move_to(x1, y).line_to(x2, y), col); arrow(x2, y, col);
      if (text) lab((x1 + x2) / 2, y, text);
    };
    fwd("spec", "design", "spec.md"); fwd("design", "plan", "design.md"); fwd("plan", "impl", "plan.md");
    fwd("impl", "rev", "diff"); fwd("rev", "appr", "findings"); fwd("appr", "learn", "DONE", last?.decision === "DONE" ? c.DONE : undefined);
    // impl ↔ test writer
    { const x = P.impl.x + BW / 2, col = alpha(t.muted, "aa");
      line(PathBuilder.stroke(1.4).move_to(x - 20, P.impl.y + BH).line_to(x - 20, P.tests.y), col); arrow(x - 20, P.tests.y, col, "down");
      line(PathBuilder.stroke(1.4).move_to(x + 20, P.tests.y).line_to(x + 20, P.impl.y + BH), col); arrow(x + 20, P.impl.y + BH, col, "up");
      lab(x - 20, (P.impl.y + BH + P.tests.y) / 2 - 10, "contracts"); lab(x + 20, (P.impl.y + BH + P.tests.y) / 2 + 12, "tests"); }
    // FIX loop: approver → implementer, below.
    { const fixes = s.rounds.filter((r) => r.decision === "FIX").length;
      // Highlight the loop only while it is the live path: the latest verdict is FIX. Once the
      // approver says DONE (or escalates), it goes back to a plain arrow; the count stays as history.
      const looping = last?.decision === "FIX";
      const col = looping ? c.FIX : alpha(t.muted, fixes ? "aa" : "66");
      const x1 = P.appr.x + BW / 2, x2 = P.impl.x + BW - 10, y0 = P.appr.y + BH, yb = P.tests.y + BH / 2;
      line(PathBuilder.stroke(looping ? 2 : 1.2).move_to(x1, y0).cubic_bezier_to(x2, P.impl.y + BH, x1, yb + 40, x2, yb + 40), col);
      arrow(x2, P.impl.y + BH, col, "up");
      lab((x1 + x2) / 2 + 40, yb + 18, `FIX ×${fixes} · fix brief`, col);
      const esc = s.rounds.filter((r) => r.decision === "ESCALATE").length;
      if (esc) lab(P.appr.x + BW / 2, P.appr.y - 14, `ESCALATE ×${esc} → you`, c.ESCALATE); }
    // Gates above spec/design/plan.
    ["spec", "design", "plan"].forEach((id) => {
      const st = s.phases.find((p) => p.id === id);
      const col = st.status === "waiting" ? c.waiting : st.gate === "approved" ? c.done : t.dim;
      els.push(div().absolute().left(P[id].x + BW - 46).top(P[id].y - 20).px(6).h(16).rounded(8).border(1).border_color(col)
        .text_size(9.5).text_color(col).flex().items_center().child(st.status === "waiting" ? "you: waiting" : st.gate === "approved" ? "you ✓" : "you"));
    });
    for (const st of steps) {
      const col = this.statusCol(t, c, st.st);
      const p = P[st.id];
      els.push(v_flex().id(`lp-${st.id}`).absolute().left(p.x).top(p.y).w(BW).h(BH).px(10).justify_center().gap(2).rounded(10)
        .bg(st.st === "pending" ? t.chrome : alpha(col, "22")).border(st.st === "running" || st.st === "active" || st.st === "waiting" ? 2 : 1).border_color(col)
        .cursor_pointer().hover((x) => x.bg(alpha(col, "38")))
        .tooltip("Show these agents in Flow")
        .on_click((_e, cx) => { this.gview = "flow"; const n = st.f && nodes.filter(st.f).pop(); this.focus = n?.id ?? null; cx.notify(); })
        .child(h_flex().gap(6).items_center()
          .child(st.st === "running" ? div().w(12).frames(SPIN, 90).text_color(col) : div().w(12).text_size(11).text_color(col).child(st.st === "pending" ? "○" : st.st === "done" ? "✓" : "●"))
          .child(div().text_size(12.5).font_semibold().text_color(st.st === "pending" ? t.muted : t.foreground).child(st.label)))
        .child(div().pl(18).truncate().text_size(10.5).text_color(t.dim).child(st.sub)));
    }
    return this.canvas(t, "loop", W, H, els);
  }

  agentList(t, c) {
    const list = [...this.snap.agents].reverse();
    const u = this.snap.usage;
    const tokens = (id, usage) => div().id(id).w(110).text_right().text_size(11).font_family("monospace").text_color(t.dim)
      .tooltip(tokTip(usage)).child(usage ? `${tok(tokIn(usage))} / ${tok(usage.output)}` : "–");
    const model = (m) => div().w(70).truncate().text_size(11).text_color(t.muted).child(m ?? "–");
    return this.card(t, "agents")
      .child(this.title(t, "Agents", `${list.length} launched${u ? ` · tokens in / out: agents ${tok(tokIn(u.agents))} / ${tok(u.agents.output)} · all ${tok(tokIn(u.all))} / ${tok(u.all.output)}` : ""}`))
      .when(Boolean(u?.conductor?.sessions), (el) => el.child(h_flex().id("ag-conductor").gap(10).items_center().px(6).py(4).rounded(6)
        .child(div().w(14).text_color(t.dim).child("◆"))
        .child(div().flex_1().min_w(0).truncate().text_size(12).text_color(t.foreground).child(`conductor (${u.conductor.sessions} session${u.conductor.sessions > 1 ? "s" : ""}: spec, design, plan, orchestration)`))
        .child(model((u.conductor.models ?? []).join(", ")))
        .child(tokens("tok-conductor", u.conductor))
        .child(div().w(150 + 84 + 60 + 120 + 30))))
      .children(list.map((a, i) => h_flex().id(`ag-${i}`).gap(10).items_center().px(6).py(4).rounded(6).hover((x) => x.bg(t.hover))
        .child(a.status === "running" ? div().w(14).frames(SPIN, 90).text_color(c.active) : div().w(14).text_color(c.done).child("✓"))
        .child(div().flex_1().min_w(0).truncate().text_size(12).text_color(t.foreground).child(`${a.role || a.type || "agent"}${a.resumes ? ` (continued ×${a.resumes})` : ""}`))
        .child(model(a.model))
        .child(tokens(`tok-${i}`, a.usage))
        .child(div().w(150).truncate().text_size(11).text_color(t.dim).child(`${(a.type ?? "").replace(/^factory:/, "")} · ${a.ctx?.phase ?? ""}${a.ctx?.round ? " r" + a.ctx.round : ""}`))
        .child(div().w(84).text_right().text_size(11).font_family("monospace").text_color(t.dim).child(a.started || a.ended ? hhmm(a.started || a.ended) : ""))
        .child(div().w(60).text_right().text_size(11).text_color(t.dim).child(a.status === "running" ? ago(a.started) : dur(a.started, a.ended)))
        .child(h_flex().w(120).justify_end().gap(10)
          .when(Boolean(a.report), (el) => el.child(this.link(t, `rep-${i}`, "report", (cx) => this.show(`${a.role || a.type} — report`, a.report, cx))))
          .when(Boolean(a.transcript), (el) => el.child(this.link(t, `tr-${i}`, "transcript", (cx) => this.showTranscript(a, cx)))))));
  }

  timeline(t) {
    const all = this.snap.events.filter((e) => e.type !== "agent_link");
    const noise = new Set(["agent_start", "agent_stop", "session", "turn_end", "prompt", "ask"]);
    const label = (e) => {
      switch (e.type) {
        case "phase": return `${e.phase}: ${e.status}${e.reason ? " — " + e.reason : ""}`;
        case "gate": return `${e.phase} gate: ${e.status}`;
        case "slice": return `slice ${e.id} ${e.status}${e.name ? " — " + e.name : ""}${e.sha ? " (" + String(e.sha).slice(0, 7) + ")" : ""}`;
        case "round": return `review round ${e.n} ${e.status}${e.reviewers ? " — " + [].concat(e.reviewers).join(", ") : ""}`;
        case "verdict": return `round ${e.n} verdict: ${e.decision}`;
        case "agent_launch": return `launch: ${e.role ?? e.agent_type}`;
        case "agent_start": return `agent started (${e.agent_type ?? "helper"})`;
        case "agent_stop": return `agent finished (${e.agent_type ?? "helper"})`;
        case "session": return `session ${e.source ?? "bound"}${e.terminal ? " in " + e.terminal : ""}`;
        case "handoff": return `worktree session opened`;
        case "turn_end": return `turn ended: waiting on you`;
        case "prompt": return `you replied`;
        case "ask": return e.status === "open" ? `question asked` : `question answered`;
        default: return `${e.type}${e.text ? ": " + e.text : ""}`;
      }
    };
    // Group chronologically by phase, then show newest first.
    const groups = [];
    let cur = { phase: "spec", evs: [] };
    groups.push(cur);
    for (const e of all) {
      if (e.type === "phase" && e.status === "start" && e.phase !== cur.phase) { cur = { phase: e.phase, evs: [] }; groups.push(cur); }
      if (this.tlAll || !noise.has(e.type)) cur.evs.push(e);
    }
    const d = this.snap.durations?.phases ?? {};
    const shown = groups.reduce((n, g) => n + g.evs.length, 0);
    const rows = [];
    [...groups].reverse().forEach((g, gi) => {
      if (!g.evs.length) return;
      const p = d[g.phase];
      rows.push(h_flex().id(`tg-${gi}`).gap(10).items_center().pt(gi ? 8 : 0).pb(2).border_b(1).border_color(t.border)
        .child(div().text_size(11).font_semibold().text_color(t.foreground).child((PHASE_LABEL[g.phase] ?? g.phase).toUpperCase()))
        .child(div().text_size(11).text_color(t.dim).child(p ? `${secs(p.wall)} · active ${secs(p.active_time ?? p.wall)} · agents ${secs(p.agents)} · yours ${secs(p.human)}` : "")));
      [...g.evs].reverse().forEach((e, i) => rows.push(h_flex().id(`ev-${gi}-${i}`).gap(10).items_start()
        .child(div().w(118).flex_none().text_size(11).font_family("monospace").text_color(t.dim).child(`${MONTHS[new Date(e.ts).getMonth()]} ${new Date(e.ts).getDate()} ${hhmm(e.ts)}`))
        .child(div().flex_1().text_size(12).text_color(noise.has(e.type) || e.type === "agent_launch" ? t.muted : t.foreground).child(label(e)))));
    });
    return this.card(t, "timeline")
      .child(h_flex().items_center().gap(10)
        .child(this.title(t, "Timeline", `${shown} of ${all.length} events · whole run`))
        .child(div().flex_1())
        .child(div().id("tl-toggle").cursor_pointer().text_size(11).text_color(t.muted).hover((x) => x.text_color(t.foreground))
          .on_click((_e, cx) => { this.tlAll = !this.tlAll; cx.notify(); })
          .child(`${this.tlAll ? "☐" : "☑"} milestones only`)))
      .children(rows);
  }

  // ---------------------------------------------------------------- cost
  // A Grafana-style board: headline tiles, cumulative spend over time, then the same money cut by
  // phase, model, token kind, agent type and agent. Costs are API list prices from factory.py.

  pal(t) {
    const p = PAL[isDark(t) ? "dark" : "light"];
    const model = (m) => (/opus/.test(m) ? p[0] : /sonnet/.test(m) ? p[1] : /haiku/.test(m) ? p[2] : /fable|mythos/.test(m) ? p[7] : t.dim);
    return { model, kind: { input: p[3], cache_write: p[4], cache_read: p[5], output: p[6] } };
  }

  costView(t, c) {
    const k = this.snap.cost;
    const P = this.pal(t);
    const head = [this.costModeBar(t), this.limitsCard(t, P)].filter(Boolean);
    if (!k || !k.turns) return [...head, this.card(t, "cost").child(div().text_size(12).text_color(t.muted).child("No token usage recorded for this feature yet."))];
    return [...head, this.costTiles(t, k), this.costOverTime(t, k), this.costSplit(t, k, P), this.costKinds(t, k, P),
      this.costTypes(t, k, P), this.costAgents(t, k, P)];
  }

  // The metric every chart below follows: dollars (API list prices) or tokens.
  tk() { return this.costMode === "tokens"; }
  mv(r) { return this.tk() ? r.total_tokens : r.cost; }
  mf(n) { return this.tk() ? tok(n) : usd(n); }

  costModeBar(t) {
    const seg = (id, label) => div().id(`cmode-${id}`).px(10).h(24).rounded(5).flex().items_center().cursor_pointer()
      .bg(this.costMode === id ? t.hover : t.chrome).text_size(12).text_color(this.costMode === id ? t.foreground : t.muted)
      .on_click((_e, cx) => { this.costMode = id; this.costHover = null; cx.notify(); }).child(label);
    return h_flex().id("cost-mode").gap(10).items_center()
      .child(h_flex().p(2).gap(2).rounded(7).border(1).border_color(t.border).child(seg("usd", "$ Cost")).child(seg("tokens", "Tokens")))
      .child(div().text_size(11).text_color(t.dim).child(this.tk()
        ? "Token view: what fills plan limits. Every chart below counts tokens."
        : "Cost view: API list prices. On a subscription, read it as API-equivalent value."));
  }

  tile(t, id, label, value, sub, extra) {
    return v_flex().id(id).flex_1().min_w(150).rounded(10).bg(t.chrome).border(1).border_color(t.border).p(12).gap(4)
      .child(div().text_size(11).font_semibold().text_color(t.dim).child(label.toUpperCase()))
      .child(div().text_size(26).font_semibold().text_color(t.foreground).child(value))
      .child(div().text_size(11).text_color(t.muted).child(sub))
      .when(Boolean(extra), (el) => el.child(extra));
  }

  gauge(t, frac, col) {
    return div().h(6).w_full().rounded(3).bg(alpha(t.border, "88"))
      .child(div().h(6).rounded(3).bg(col ?? t.foreground).w(`${Math.max(1, Math.min(100, Math.round(frac * 100)))}%`));
  }

  costTiles(t, k) {
    const tk = k.tokens, total = this.mv(k), top = [...k.by_phase].sort((a, b) => this.mv(b) - this.mv(a))[0];
    const cond = k.agents.find((a) => a.type === "conductor");
    const peak = [...k.agents].sort((a, b) => (b.peak_ctx || 0) - (a.peak_ctx || 0))[0];
    const first = this.tk()
      ? this.tile(t, "ct-tok", "Total tokens", tok(k.total_tokens), `in ${tok(tk.input)} · write ${tok(tk.cache_write)} · read ${tok(tk.cache_read)} · out ${tok(tk.output)}`)
      : this.tile(t, "ct-cost", "Total cost", usd(k.cost), `API list prices (${k.prices_as_of})${k.unpriced.length ? ` · no price for ${k.unpriced.join(", ")}` : ""}`);
    const second = this.tk()
      ? this.tile(t, "ct-unc", "Uncached tokens", tok(tk.input + tk.cache_write + tk.output), `input + cache write + output · ${pct((tk.input + tk.cache_write + tk.output) / (k.total_tokens || 1))} of all`)
      : this.tile(t, "ct-tok", "Tokens", tok(k.total_tokens), `in ${tok(tk.input)} · write ${tok(tk.cache_write)} · read ${tok(tk.cache_read)} · out ${tok(tk.output)}`);
    return h_flex().id("cost-tiles").gap(12).flex_wrap()
      .child(first).child(second)
      .child(this.tile(t, "ct-hit", "Cached", pct(k.cache_hit), "of prompt tokens were read from the cache"))
      .child(this.tile(t, "ct-phase", this.tk() ? "Heaviest phase" : "Costliest phase", top ? PHASE_NAME[top.phase] ?? top.phase : "–", top ? `${this.mf(this.mv(top))} · ${pct(this.mv(top) / total)} of the total` : ""))
      .child(this.tile(t, "ct-ctx", "Peak context", peak?.peak_ctx ? tok(peak.peak_ctx) : "–",
        peak?.window ? `${pct(peak.peak_ctx / peak.window)} of ${tok(peak.window)} · ${peak.label}${cond && cond !== peak ? ` · conductor ${tok(cond.peak_ctx)}` : ""}` : "",
        peak?.window ? this.gauge(t, peak.peak_ctx / peak.window) : null));
  }

  // ---- Plan limits: account-wide, current 5-hour and weekly windows.
  limitsCard(t, P) {
    // Shown only with the status line recorder set up (see README); without it, or on any error,
    // the row is simply left out.
    const L = this.lim;
    if (!L?.configured || !L.windows) return null;
    const card = v_flex().id("limits").gap(8);
    const w5 = L.windows.five_hour, wk = L.windows.seven_day;
    const metric = this.tk() ? (wk.calibration?.best_tokens ?? w5.calibration?.best_tokens ?? "tokens") : "cost";
    const noData = !L.samples;
    return card
      .child(this.title(t, "Plan limits", `account-wide: every local Claude Code session counts · measured in ${L.metrics[metric]}`))
      .when(noData, (el) => el.child(div().px(10).py(6).rounded(6).bg(alpha(t.accent, "14")).text_size(11.5).text_color(t.foreground)
        .child("Waiting for the first plan-usage reading from the status line (it reports after the next response in any session). Until then the windows are rolling, with no limit lines.")))
      // One row, two panels: the 5-hour session and the week side by side.
      .child(h_flex().id("limits-row").w_full().gap(12).items_start()
        .on_size_change((sz, cx) => { if (Math.abs((this.limW ?? 0) - sz.width) > 2) { this.limW = sz.width; cx.notify(); } })
        .child(this.card(t, "lw-five_hour-card").flex_1().min_w(0).child(this.limitWin(t, P, L, w5, "five_hour", "5-hour session", metric)))
        .child(this.card(t, "lw-seven_day-card").flex_1().min_w(0).child(this.limitWin(t, P, L, wk, "seven_day", "Week", metric))))
      .child(div().text_size(10.5).text_color(t.dim).child(
        `Limits are estimates: Anthropic publishes no token figures, only multiples of Pro (Max 5×; Ultra 10× weekly, no 5-hour limit). ` +
        `"You" = usage in the window ÷ the percentage Claude Code reported (${L.samples} readings). Plan lines assume your seat ≈ ${L.seat_as} ` +
        `(set "seat_as" in ~/.software-factory/limits.json). Usage on claude.ai or other machines isn't in the local transcripts.`));
  }

  limitWin(t, P, L, w, key, name, metric) {
    const fmt = metric === "cost" ? usd : tok;
    // Each panel gets half the row, minus the 12px gap, its 12px padding and 1px border on each side.
    const W = Math.max(240, ((this.limW ?? 900) - 12) / 2 - 26), H = 150, Lm = 54, R = 64, T = 8, B = 18;
    const pw = W - Lm - R, ph = H - T - B;
    const t0 = Date.parse(w.start), t1 = Date.parse(w.end), now = Date.now();
    const used = w.series.length ? w.series[w.series.length - 1][metric] : 0;
    const mine = w.calibration?.[metric]?.limit;
    const plans = w.plans.filter((p) => p.metric === metric);
    const max = Math.max(used, mine ?? 0, ...plans.map((p) => p.limit), 1e-9) * 1.08;
    const x = (ms) => Lm + Math.max(0, Math.min(1, (ms - t0) / (t1 - t0))) * pw, y = (v) => T + ph - (v / max) * ph;
    const els = [], layer = (path, color) => els.push(div().absolute().left(0).top(0).w(W).h(H).child(window.paint_path(path, color)));
    for (const f of [0, 0.5, 1]) {
      els.push(div().absolute().left(Lm).top(y(max * f)).w(pw).h(1).bg(alpha(t.border, f ? "55" : "cc")));
      els.push(div().absolute().left(0).top(y(max * f) - 7).w(Lm - 6).text_right().text_size(10).font_family("monospace").text_color(t.dim).child(fmt(max * f)));
    }
    // Limit lines: yours (solid) and the plans (dashed), labelled at the right edge.
    const line = (v, label, solid) => {
      const yy = y(v);
      let pb = PathBuilder.stroke(solid ? 2 : 1);
      if (!solid) pb = pb.dash_array([5, 4]);
      layer(pb.move_to(Lm, yy).line_to(Lm + pw, yy).build(), solid ? t.foreground : alpha(t.muted, "cc"));
      els.push(div().absolute().left(Lm + pw + 4).top(yy - 7).w(R - 4).truncate().text_size(10).text_color(solid ? t.foreground : t.dim).child(label));
    };
    for (const p of plans) line(p.limit, p.plan[0].toUpperCase() + p.plan.slice(1), false);
    if (mine) line(mine, "You (est.)", true);
    // Usage so far.
    if (w.series.length) {
      const pts = [[x(t0), y(0)], ...w.series.map((s) => [x(Date.parse(s.t)), y(s[metric])]), [x(Math.min(now, t1)), y(used)]];
      layer(PathBuilder.fill().add_polygon([...pts, [x(Math.min(now, t1)), y(0)]], true).build(), alpha(t.accent, "2a"));
      let pb = PathBuilder.stroke(2).move_to(pts[0][0], pts[0][1]);
      for (const [px, py] of pts.slice(1)) pb = pb.line_to(px, py);
      layer(pb.build(), t.accent);
    }
    els.push(div().absolute().left(x(Math.min(now, t1))).top(T).w(1).h(ph).bg(alpha(t.foreground, "55")));
    els.push(div().absolute().left(Lm).top(H - 14).text_size(10).text_color(t.dim).child(`${MONTHS[new Date(t0).getMonth()]} ${new Date(t0).getDate()} ${hhmm(w.start).slice(0, 5)}`));
    els.push(div().absolute().left(Lm + pw - 80).top(H - 14).w(80).text_right().text_size(10).text_color(t.dim).child(w.live ? `resets ${hhmm(w.end).slice(0, 5)}` : "now"));
    const feat = w.groups.project.find((g) => g.key === w.feature_project);
    const list = (id, title, rows, colOf) => {
      const top = rows.slice(0, 5), rest = rows.slice(5).reduce((n, r) => n + r[metric], 0);
      const all = rest > 0 ? [...top, { key: `${rows.length - 5} more`, [metric]: rest, other: true }] : top;
      const mx = Math.max(...all.map((r) => r[metric]), 1e-9);
      return v_flex().id(id).flex_1().min_w(150).gap(3)
        .child(div().text_size(10.5).font_semibold().text_color(t.dim).child(title.toUpperCase()))
        .children(all.map((r, i) => {
          const hot = r.key === w.feature_project;
          return h_flex().id(`${id}-${i}`).gap(6).items_center().tooltip(`${r.key}: ${fmt(r[metric])} · ${pct(r[metric] / (used || 1))} of the window`)
            .child(div().w(104).flex_none().truncate().text_size(11).text_color(hot ? t.foreground : r.other ? t.dim : t.muted).when(hot, (el) => el.font_semibold()).child(r.key))
            .child(div().w(60).flex_none().h(8).child(div().h(8).rounded(2).bg(hot ? t.accent : colOf(r)).w(Math.max(2, Math.round((r[metric] / mx) * 60)))))
            .child(div().text_size(10.5).font_family("monospace").text_color(t.dim).child(pct(r[metric] / (used || 1))));
        }));
    };
    const neutral = () => alpha(t.muted, "aa");
    // Headline: the share of this window's limit that this feature used. Its share of the local
    // usage, scaled by the percentage Claude Code reported for the whole account (or, without a
    // live reading, its usage over the estimated limit).
    const featV = feat?.[metric] ?? 0;
    const featPct = w.pct != null && used > 0 ? (w.pct * featV) / used : mine ? (100 * featV) / mine : null;
    const fpct = (v) => (v == null ? "–" : v > 0 && v < 10 ? `${v.toFixed(1)}%` : `${Math.round(v)}%`);
    const hot = w.pct != null && w.pct >= 80 ? this.colors(t).fail : t.foreground;
    const gauge = w.pct != null && div().h(6).w_full().rounded(3).bg(alpha(t.border, "88")).relative()
      .child(div().absolute().left(0).top(0).h(6).rounded(3).bg(alpha(hot, "55")).w(`${Math.max(1, Math.min(100, Math.round(w.pct)))}%`))
      .child(div().absolute().left(0).top(0).h(6).rounded(3).bg(t.accent).w(`${Math.max(1, Math.min(100, Math.round(featPct ?? 0)))}%`));
    return v_flex().id(`lw-${key}`).w_full().min_w(0).gap(8)
      .child(h_flex().gap(10).items_end()
        .child(div().text_size(13).font_semibold().text_color(t.foreground).child(name))
        .child(div().text_size(22).font_semibold().text_color(t.accent).child(fpct(featPct)))
        .child(div().pb(3).text_size(11).text_color(t.dim).child(
          `of the limit used by this feature${w.pct != null ? ` · account ${Math.round(w.pct)}%` : ""} · ${w.live
            ? `resets in ${secs((Date.parse(w.end) - now) / 1000)}`
            : key === "five_hour" ? "rolling last 5 hours (no reading yet)" : "rolling last 7 days (no reading yet)"}`)))
      .when(Boolean(gauge), (el) => el.child(gauge))
      .child(div().text_size(11).text_color(t.muted).child(
        `this feature ${fmt(featV)} (${pct(featV / (used || 1))} of the window's usage) · account ${fmt(used)}${mine ? ` of ~${fmt(mine)} (est.)` : ""}`))
      .child(div().id(`lw-${key}-plot`).relative().w(W).h(H).children(els))
      .child(h_flex().gap(14).flex_wrap().items_start()
        .child(list(`lp-${key}`, "By project", w.groups.project, neutral))
        .child(list(`la-${key}`, "By agent", w.groups.agent, neutral))
        .child(list(`lm-${key}`, "By model", w.groups.model, (r) => P.model(r.key))));
  }

  // Cumulative spend (or tokens). The x axis is active minutes: idle stretches (waiting on you,
  // overnight) are cut out and marked with a dashed break, so the slope shows where usage happens.
  costOverTime(t, k) {
    const s = k.series, n = s.length, vi = this.tk() ? 2 : 1, fmt = (v) => this.mf(v);
    const W = Math.max(320, (this.costW ?? 900) - 26), H = 190, L = 54, R = 12, T = 12, B = 22;
    const pw = W - L - R, ph = H - T - B, max = Math.max(this.tk() ? 1 : 0.01, s[n - 1][vi]);
    const x = (i) => L + (n > 1 ? (i / (n - 1)) * pw : pw / 2), y = (v) => T + ph - (v / max) * ph;
    const ms = s.map(([ts]) => Date.parse(ts));
    const marks = (k.phase_marks ?? []).map(([ts, p]) => [Date.parse(ts), p]);
    const phaseAt = (m) => { let p = marks[0]?.[1] ?? "spec"; for (const [ts, q] of marks) if (ts <= m + 59000) p = q; return p; };
    const els = [];
    const layer = (path, color) => els.push(div().absolute().left(0).top(0).w(W).h(H).child(window.paint_path(path, color)));
    let start = 0;
    for (let i = 1; i <= n; i++) {
      if (i < n && phaseAt(ms[i]) === phaseAt(ms[start])) continue;
      const half = pw / Math.max(1, n - 1) / 2;
      const x1 = x(start) - (start ? half : 0), x2 = i < n ? x(i) - half : x(n - 1);
      const p = phaseAt(ms[start]);
      els.push(div().absolute().left(x1).top(T).w(Math.max(1, x2 - x1)).h(ph).bg(alpha(t.foreground, els.length % 4 ? "05" : "0a"))
        .border_l(1).border_color(alpha(t.border, "aa")));
      if (x2 - x1 > 38) els.push(div().absolute().left(x1 + 4).top(T + 2).text_size(10).text_color(t.dim).child(PHASE_NAME[p] ?? p));
      start = i;
    }
    for (const f of [0, 0.25, 0.5, 0.75, 1]) {
      const v = max * f, yy = y(v);
      els.push(div().absolute().left(L).top(yy).w(pw).h(1).bg(alpha(t.border, f ? "66" : "cc")));
      els.push(div().absolute().left(0).top(yy - 7).w(L - 6).text_right().text_size(10).font_family("monospace").text_color(t.dim).child(fmt(v)));
    }
    for (let i = 1; i < n; i++) if (ms[i] - ms[i - 1] > 10 * 60000) {
      const bx = (x(i - 1) + x(i)) / 2;
      layer(PathBuilder.stroke(1).dash_array([3, 3]).move_to(bx, T).line_to(bx, T + ph).build(), alpha(t.muted, "aa"));
    }
    if (n > 1) {
      const pts = s.map((r, i) => [x(i), y(r[vi])]);
      layer(PathBuilder.fill().add_polygon([[x(0), T + ph], ...pts, [x(n - 1), T + ph]], true).build(), alpha(t.accent, "26"));
      let pb = PathBuilder.stroke(2).move_to(pts[0][0], pts[0][1]);
      for (const [px, py] of pts.slice(1)) pb = pb.line_to(px, py);
      layer(pb.build(), t.accent);
    }
    els.push(div().absolute().left(L).top(H - 16).text_size(10).text_color(t.dim).child(hhmm(s[0][0])));
    els.push(div().absolute().right(R).top(H - 16).text_size(10).text_color(t.dim).child(`${MONTHS[new Date(ms[n - 1]).getMonth()]} ${new Date(ms[n - 1]).getDate()} ${hhmm(s[n - 1][0])}`));
    const hi = this.costHover;
    if (hi != null && hi >= 0 && hi < n) {
      const hx = x(hi), hy = y(s[hi][vi]), prev = hi ? s[hi - 1][vi] : 0;
      els.push(div().absolute().left(hx).top(T).w(1).h(ph).bg(alpha(t.foreground, "66")));
      els.push(div().absolute().left(hx - 4).top(hy - 4).size(8).rounded(4).bg(t.accent).border(2).border_color(t.chrome));
      const left = hx > W - 220 ? hx - 214 : hx + 10;
      els.push(v_flex().absolute().left(left).top(T + 16).w(204).p(8).gap(2).rounded(6).bg(t.chrome).border(1).border_color(t.border)
        .child(div().text_size(11).font_semibold().text_color(t.foreground).child(`${MONTHS[new Date(ms[hi]).getMonth()]} ${new Date(ms[hi]).getDate()} ${hhmm(s[hi][0])} · ${PHASE_NAME[phaseAt(ms[hi])] ?? ""}`))
        .child(div().text_size(11).text_color(t.muted).child(`so far ${fmt(s[hi][vi])} · this minute ${fmt(s[hi][vi] - prev)}`)));
    }
    const plot = div().id("cost-plot").relative().w(W).h(H).children(els)
      .on_mouse_move((e, cx) => {
        const lx = e.local_position?.x ?? 0;
        const i = n > 1 ? Math.round(((lx - L) / pw) * (n - 1)) : 0;
        const v = lx < L - 4 || lx > W - R + 4 ? null : Math.max(0, Math.min(n - 1, i));
        if (v !== this.costHover) { this.costHover = v; cx.notify(); }
      })
      .on_hover((h, cx) => { if (!h && this.costHover != null) { this.costHover = null; cx.notify(); } });
    return this.card(t, "cost-time")
      .on_size_change((sz, cx) => { if (Math.abs((this.costW ?? 0) - sz.width) > 2) { this.costW = sz.width; cx.notify(); } })
      .child(this.title(t, this.tk() ? "Cumulative tokens (this feature)" : "Cumulative cost (this feature)", `${n} active minutes · idle gaps cut (dashed) · hover for detail`))
      .child(plot);
  }

  // A horizontal bar made of segments (2px gaps), scaled to `max` over `w` pixels.
  stack(id, segs, max, w, h = 14) {
    const live = segs.filter((g) => g.v > 0);
    return h_flex().id(id).w(w).flex_none().h(h).gap(2).items_center()
      .children(live.map((g, i) => div().id(`${id}-${i}`).h(h).rounded(3).bg(g.col)
        .w(Math.max(2, Math.round((g.v / Math.max(1e-9, max)) * w) - 2)).tooltip(g.tip ?? "")));
  }

  legendRow(t, items) {
    return h_flex().gap(14).flex_wrap().items_center().text_size(11).text_color(t.dim)
      .children(items.map(([col, label]) => h_flex().gap(5).items_center().child(div().size(9).rounded(2).bg(col)).child(label)));
  }

  costSplit(t, k, P) {
    const models = k.by_model.map((m) => m.model), T = this.tk(), f = (v) => this.mf(v), total = this.mv(k);
    const pm = (p, m) => (T ? p.models_tokens?.[m] : p.models[m]) || 0;
    const who = (p) => `conductor ${f(T ? p.conductor_tokens : p.conductor)} · agents ${f(T ? p.agents_tokens : p.agents)}`;
    const BW = 220, maxP = Math.max(...k.by_phase.map((p) => this.mv(p)), 1e-9);
    const phase = this.card(t, "cost-phase").flex_1().min_w(380)
      .child(this.title(t, T ? "Tokens by phase" : "Cost by phase", "hover a bar for detail"))
      .child(this.legendRow(t, models.map((m) => [P.model(m), m])))
      .children(k.by_phase.map((p) => h_flex().id(`cp-${p.phase}`).gap(10).items_center()
        .child(div().w(72).text_size(12).text_color(t.foreground).child(PHASE_NAME[p.phase] ?? p.phase))
        .child(this.stack(`cps-${p.phase}`, models.map((m) => ({ v: pm(p, m), col: P.model(m),
          tip: `${PHASE_NAME[p.phase]} · ${m}: ${f(pm(p, m))}\n${who(p)}\n${usd(p.cost)} · ${tok(p.total_tokens)} tokens · cached ${pct(p.cache_hit)}` })), maxP, BW))
        .child(div().w(56).text_right().text_size(12).font_family("monospace").text_color(t.foreground).child(f(this.mv(p))))
        .child(div().w(36).text_right().text_size(11).text_color(t.dim).child(pct(this.mv(p) / total)))
        .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(t.dim).child(who(p)))));
    const maxM = Math.max(...k.by_model.map((m) => this.mv(m)), 1e-9);
    const model = this.card(t, "cost-model").flex_1().min_w(320)
      .child(this.title(t, T ? "Tokens by model" : "Cost by model", T ? "and what they cost" : "and what each model consumed"))
      .children(k.by_model.map((m) => v_flex().id(`cm-${m.model}`).gap(3)
        .child(h_flex().gap(10).items_center()
          .child(h_flex().w(84).gap(6).items_center().child(div().size(9).rounded(2).bg(P.model(m.model))).child(div().text_size(12).text_color(t.foreground).child(m.model)))
          .child(this.stack(`cms-${m.model}`, [{ v: this.mv(m), col: P.model(m.model), tip: `${m.model}: ${f(this.mv(m))}` }], maxM, 160))
          .child(div().w(56).text_right().text_size(12).font_family("monospace").text_color(t.foreground).child(f(this.mv(m))))
          .child(div().w(36).text_right().text_size(11).text_color(t.dim).child(pct(this.mv(m) / total))))
        .child(div().pl(94).text_size(11).text_color(t.dim).child(T
          ? `${usd(m.cost)} · ${m.turns} turns · cached ${pct(m.cache_hit)}`
          : `${tok(m.total_tokens)} tokens · ${m.turns} turns · cached ${pct(m.cache_hit)}`))));
    return h_flex().id("cost-split").gap(12).flex_wrap().items_start().child(phase).child(model);
  }

  // Tokens vs dollars by kind: the cache-read share of tokens is huge but cheap; writes and output
  // are where the money is.
  costKinds(t, k, P) {
    const W = Math.max(280, (this.costW ?? 900) - 112);
    const tot = Object.values(k.tokens).reduce((a, b) => a + b, 0) || 1;
    const bar = (id, label, val, total, fmt) => h_flex().id(id).gap(10).items_center()
      .child(div().w(70).text_size(12).text_color(t.foreground).child(label))
      .child(this.stack(`${id}-s`, KINDS.map(([kk, name]) => ({ v: val[kk], col: P.kind[kk],
        tip: `${name}: ${fmt(val[kk])} (${pct(val[kk] / total)})` })), total, W, 18));
    const labels = (val, total, fmt) => h_flex().pl(80).gap(14).flex_wrap().text_size(11).text_color(t.dim)
      .children(KINDS.map(([kk, name]) => div().child(`${name} ${fmt(val[kk])} · ${pct(val[kk] / total)}`)));
    return this.card(t, "cost-kinds")
      .child(this.title(t, "Tokens vs cost by kind", "share of all tokens, and of all dollars"))
      .child(this.legendRow(t, KINDS.map(([kk, name]) => [P.kind[kk], name])))
      .child(bar("ck-tok", "Tokens", k.tokens, tot, tok)).child(labels(k.tokens, tot, tok))
      .child(bar("ck-usd", "Cost", k.cost_by_kind, k.cost || 1, usd)).child(labels(k.cost_by_kind, k.cost || 1, usd));
  }

  costTypes(t, k, P) {
    const rows = [...k.by_type].sort((a, b) => this.mv(b) - this.mv(a)), total = this.mv(k);
    const max = Math.max(...rows.map((r) => this.mv(r)), 1e-9);
    return this.card(t, "cost-types")
      .child(this.title(t, this.tk() ? "Tokens by agent type" : "Cost by agent type", "total, runs and average per run"))
      .children(rows.map((r) => h_flex().id(`cty-${r.type}`).gap(10).items_center()
        .child(div().w(170).truncate().text_size(12).text_color(t.foreground).child(r.type))
        .child(this.stack(`ctys-${r.type}`, [{ v: this.mv(r), col: P.model(r.models[0] ?? ""), tip: `${r.type}: ${this.mf(this.mv(r))} · ${r.models.join(", ")}` }], max, 220))
        .child(div().w(56).text_right().text_size(12).font_family("monospace").text_color(t.foreground).child(this.mf(this.mv(r))))
        .child(div().w(36).text_right().text_size(11).text_color(t.dim).child(pct(this.mv(r) / total)))
        .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(t.dim)
          .child(`${r.runs} run${r.runs > 1 ? "s" : ""} · ${this.mf(this.mv(r) / r.runs)}/run · ${this.tk() ? usd(r.cost) : tok(r.total_tokens) + " tokens"} · ${r.models.join(", ")}`))));
  }

  costAgents(t, k, P) {
    const T = this.tk(), rows = [...k.agents].sort((a, b) => this.mv(b) - this.mv(a));
    const max = Math.max(...rows.map((r) => this.mv(r)), 1e-9);
    const head = (w, label, right) => div().w(w).flex_none().when(Boolean(right), (el) => el.text_right()).child(label);
    const ctx = (r) => r.window
      ? h_flex().w(120).flex_none().gap(6).items_center()
        .child(div().w(60).flex_none().child(this.gauge(t, r.peak_ctx / r.window)))
        .child(div().text_size(11).font_family("monospace").text_color(t.dim).child(tok(r.peak_ctx)))
      : div().w(120).flex_none();
    const phases = (r) => Object.entries(T ? r.phases_tokens ?? {} : r.phases).sort((a, b) => b[1] - a[1]).map(([p, v]) => `${PHASE_NAME[p] ?? p} ${this.mf(v)}`).join(" · ");
    return this.card(t, "cost-agents")
      .child(this.title(t, "Per agent", `${rows.length} entities, ${T ? "most tokens" : "costliest"} first · the conductor is the main session`))
      .child(h_flex().gap(10).px(6).text_size(10.5).font_semibold().text_color(t.dim)
        .child(div().flex_1().min_w(0).child("AGENT")).child(head(70, "MODEL")).child(head(150, T ? "TOKENS" : "COST"))
        .child(head(56, "", true)).child(head(64, T ? "COST" : "TOKENS", true)).child(head(48, "CACHED", true)).child(head(120, "PEAK CONTEXT")).child(head(150, "PHASES")))
      .children(rows.map((r, i) => h_flex().id(`cag-${i}`).gap(10).items_center().px(6).py(3).rounded(6).hover((x) => x.bg(t.hover))
        .tooltip(`${r.label}\n${KINDS.map(([kk, name]) => `${name}: ${tok(r.tokens[kk])} · ${usd(r.cost_by_kind[kk])}`).join("\n")}\n${r.turns} turns`)
        .child(div().flex_1().min_w(0).truncate().text_size(12).text_color(t.foreground)
          .when(r.type === "conductor", (el) => el.font_semibold()).child(r.type === "conductor" ? "◆ conductor" : r.label))
        .child(div().w(70).flex_none().truncate().text_size(11).text_color(t.muted).child(r.model || "–"))
        .child(this.stack(`cags-${i}`, [{ v: this.mv(r), col: P.model(r.model || "") }], max, 150, 10))
        .child(div().w(56).flex_none().text_right().text_size(12).font_family("monospace").text_color(t.foreground).child(this.mf(this.mv(r))))
        .child(div().w(64).flex_none().text_right().text_size(11).font_family("monospace").text_color(t.dim).child(T ? usd(r.cost) : tok(r.total_tokens)))
        .child(div().w(48).flex_none().text_right().text_size(11).text_color(t.dim).child(pct(r.cache_hit)))
        .child(ctx(r))
        .child(div().w(150).flex_none().truncate().text_size(11).text_color(t.dim).child(phases(r)))));
  }

  artifacts(t) {
    return h_flex().gap(6).flex_wrap().children(this.snap.artifacts.map((a) =>
      div().id(`art-${a.name}`).px(8).h(22).rounded(5).border(1).border_color(this.sel?.path === a.path ? t.accent : t.border)
        .text_size(11).text_color(t.muted).flex().items_center().cursor_pointer()
        .hover((s) => s.bg(t.hover).text_color(t.foreground))
        .on_click((_e, cx) => this.show(a.name, a.path, cx)).child(a.name)).map((el, i) => this.hot(el, `art-${this.snap.artifacts[i].name}`, t)));
  }

  tabs(t) {
    const tab = (id, label) => this.hot(div().id(`tab-${id}`).border(1).border_color(alpha(t.border, "00")).px(10).h(26).rounded(6).flex().items_center().cursor_pointer()
      .bg(this.tab === id ? t.hover : t.chrome).text_size(12)
      .text_color(this.tab === id ? t.foreground : t.muted)
      .on_click((_e, cx) => { this.tab = id; if (id === "cost" && !this.lim) this.loadLimits(cx); cx.notify(); }).child(label), `tab-${id}`, t);
    return h_flex().gap(4).child(tab("run", "Run")).child(tab("graph", "Graph")).child(tab("agents", "Agents")).child(tab("timeline", "Timeline")).child(tab("cost", "Cost"));
  }

  viewer(t) {
    const s = this.sel;
    return v_flex().id("viewer").when(Boolean(props()?.doc), (el) => el.flex_1())
      .when(!props()?.doc, (el) => el.flex_none().w(`${(this.viewFrac * 100).toFixed(2)}%`))
      .h_full().min_w(0).min_h(0).border_l(1).border_color(t.border).bg(t.surface ?? t.chrome)
      .child(h_flex().px(14).h(36).flex_none().items_center().gap(10).border_b(1).border_color(t.border)
        .child(div().flex_1().truncate().text_size(12).font_semibold().text_color(t.foreground).child(s.title))
        .child(div().text_size(11).text_color(t.dim).truncate().max_w(260).child(base(s.path)))
        .when(Boolean(s.rendering) && !this.srcMode, (el) => el.child(div().text_size(11).text_color(t.dim).child("rendering diagrams…")))
        .when(s.text != null, (el) => el.child(this.modeToggle(t)))
        .when(!props()?.doc, (el) => el
          .child(this.link(t, "v-tab", "Open in tab", () => run("tab.new", { mod: "factory-dashboard", name: s.title,
            props: { doc: s.path, plugin: this.plugin(), title: s.title } })))
          .child(this.link(t, "v-close", "✕", (cx) => { this.dropDoc(this.sel); this.sel = null; cx.notify(); }))))
      .child(s.text == null
        ? div().p(20).text_color(t.dim).child("Not written yet.")
        : this.srcMode && s.src
          ? div().id("v-src").flex_1().min_h(0).w_full().px(8).py(6).child(Editor.new(s.src).size_full())
        : this.tourD
          ? div().id("v-scroll").flex_1().min_h(0).overflow_y_scroll().track_scroll(this.tourD)
            .child(div().relative().top(-this.tourDY).child(this.doc(t, s)))
          : div().id("v-scroll").flex_1().min_h(0).overflow_y_scrollbar()
            .child(this.doc(t, s)));
  }

  // The grip between the run and the document: drag to resize, double-click for half and half.
  splitter(t) {
    return div().id("v-split").flex_none().w(5).h_full().cursor_col_resize()
      .bg(this.drag ? alpha(t.accent, "66") : alpha(t.accent, "00")).hover((s) => s.bg(alpha(t.accent, "40")))
      .on_mouse_down("left", (e, cx) => {
        cx.stop_propagation();
        if (e.click_count >= 2) { this.drag = null; this.setView(0.5); }
        else this.drag = { frac: this.viewFrac };
        cx.notify();
      });
  }
  setView(f) {
    this.viewFrac = clampView(f);
    try { setShared(VIEW_KEY, Number(this.viewFrac.toFixed(3))); } catch {}
  }
  // Pointer moves anywhere in the window while dragging. Positions are against the dashboard's own
  // box, so the share needs no zoom conversion.
  dragMove(e, cx) {
    if (!this.drag) return;
    if (e.pressed_button !== "left") { this.endDrag(cx); return; }
    const w = e.bounds?.width;
    if (!w) return;
    const f = clampView(1 - e.local_position.x / w);
    if (Math.abs(f - this.viewFrac) > 0.001) { this.viewFrac = f; cx.notify(); }
  }
  endDrag(cx) {
    if (!this.drag) return;
    this.drag = null;
    this.setView(this.viewFrac);
    cx.notify();
  }
  // Pinch to zoom: Herdr zooms the whole app (as Cmd+= / Cmd+- / Cmd+0 do), mods included.
  onPinch(e) {
    if (e.touch_phase === "started" || e.touch_phase === "ended" || e.touch_phase === "cancelled") { this.pinch = 0; return; }
    this.pinch += e.delta;
    while (this.pinch >= PINCH_STEP) { run("app.zoom_in"); this.pinch -= PINCH_STEP; }
    while (this.pinch <= -PINCH_STEP) { run("app.zoom_out"); this.pinch += PINCH_STEP; }
  }

  modeToggle(t) {
    const seg = (id, label, on) => div().id(`vm-${id}`).px(8).h(20).rounded(4).flex().items_center().cursor_pointer()
      .bg(on ? t.hover : t.chrome).text_size(11).text_color(on ? t.foreground : t.muted)
      .on_click((_e, cx) => { cx.stop_propagation(); this.srcMode = id === "source"; cx.notify(); }).child(label);
    return h_flex().id("v-mode").p(2).gap(2).rounded(6).border(1).border_color(t.border).bg(t.chrome)
      .child(seg("preview", "Preview", !this.srcMode)).child(seg("source", "Source", this.srcMode));
  }

  // The document: Markdown runs, code blocks as read-only coloured code views, and each
  // ```mermaid block as its rendered diagram (or its source plus the reason it didn't render).
  doc(t, s) {
    const md = (id, text) => TextView.markdown(id, text).selectable(true);
    const body = v_flex().px(props()?.doc ? 36 : 22).py(16).gap(4).text_size(13).text_color(t.foreground);
    if (!s.parts) return body.child(md("v-md", s.text ?? ""));
    const frame = (id, label, inner, actions) => v_flex().id(id).my(8).rounded(8).border(1).border_color(t.border).bg(t.chrome)
      .child(h_flex().px(10).h(24).border_b(1).border_color(t.border).items_center().gap(8)
        .child(div().flex_1().text_size(11).text_color(t.dim).child(label)).children(actions ?? []))
      .child(inner);
    return body.children(s.parts.map((p, i) => {
      if (p.kind === "md") return md(`v-md-${i}`, p.text);
      if (p.kind === "code") {
        const lines = p.code.split("\n").length;
        return frame(`v-code-${i}`, p.lang || "text",
          div().h(lines * CODE_LINE + CODE_PAD).px(10).py(6).child(Editor.new(p.ed).size_full()));
      }
      const g = s.diagrams?.[p.n];
      if (g?.kind === "image") {
        return frame(`v-dia-${i}`, "diagram",
          div().id(`v-dia-scroll-${i}`).overflow_x_scrollbar().p(12).child(image(g.path).flex_none().w(g.w).h(g.h)),
          [this.link(t, `v-dia-open-${i}`, "Open full size", () => exec("open", [g.abs]))]);
      }
      const why = !s.diagrams ? "rendering…" : `not rendered: ${g?.error ?? s.renderError ?? "unknown error"}`;
      return frame(`v-dia-${i}`, `mermaid · ${why}`, div().px(12).py(8).text_size(12).font_family("monospace")
        .text_color(t.muted).child(p.code));
    }));
  }

  // ---- Tour: a scripted walkthrough of every screen. Scrolling is simulated by shifting the
  // content inside its (non-scrolled) scroll area, since scroll areas can't be moved smoothly.
  startTour(cx) {
    this.autoscroll = false;
    this.tourV = ScrollHandle.new();   // left column
    this.tourD = ScrollHandle.new();   // document viewer
    this.tourY = 0; this.tourDY = 0; this.tourX = 0;
    const speed = Number(props()?.tour_speed ?? 1);
    const ease = (u) => (u < 0 ? 0 : u > 1 ? 1 : u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2);
    const maxY = (h) => { try { return Math.max(0, h.content_size().height - h.viewport_size().height); } catch { return 0; } };
    const maxX = () => { try { return Math.max(0, (this.tourW ?? 0) - this.gscroll.viewport_size().width); } catch { return 0; } };
    // [start, end, action(u)] in seconds; u runs 0 → 1 across the step.
    const steps = [
      [0, 2.2, () => { this.tab = "run"; this.tourCap = "Run: where the feature is, what's running now, and what's next"; }],
      [2.2, 6.7, (u) => { this.tourCap = "Run: review rounds, durations and build slices"; this.tourY = ease(u) * maxY(this.tourV); }],
      [6.7, 8.2, (u) => { this.tourCap = "Click a phase to open its artifact…"; this.tourY = (1 - ease(u)) * maxY(this.tourV); }],
      [8.2, 9.0, () => { this.tourY = 0; this.tourHot = "ph-design"; }],
      [9.0, 9.1, () => { if (!this.sel || !this.sel.path.endsWith("design.md")) this.show("Design", `${this.feature()}/design.md`, cx); this.tourHot = null; }],
      [9.1, 11.1, () => { this.tourCap = "…previewed beside the run: Mermaid diagrams rendered, code coloured"; this.tourDY = 0; }],
      [11.1, 15.1, (u) => { this.tourDY = ease(u) * maxY(this.tourD); }],
      [15.1, 15.9, () => { this.tourHot = "v-close"; this.tourCap = "Close the preview"; }],
      [15.9, 16.0, () => { this.dropDoc(this.sel); this.sel = null; this.tourHot = "tab-graph"; }],
      [16.0, 16.8, () => { this.tourCap = "Graph: every agent and hand-off"; }],
      [16.8, 16.9, () => { this.tab = "graph"; this.gview = "loop"; this.tourHot = null; this.tourX = 0; }],
      [16.9, 20.4, () => { this.tourCap = "Loop: the whole factory, with the FIX loop between approver and implementer"; }],
      [20.4, 21.0, () => { this.tourHot = "gv-flow"; }],
      [21.0, 25.8, (u) => { this.gview = "flow"; this.tourHot = null; this.tourCap = "Flow: one stage per column, left to right (follows the live end when running)"; this.tourX = ease(Math.max(0, u * 1.15 - 0.1)) * maxX(); }],
      [25.8, 26.4, () => { this.tourHot = "gv-lanes"; }],
      [26.4, 30.0, (u) => { if (this.gview !== "lanes") this.tourX = 0; this.gview = "lanes"; this.tourHot = null; this.tourCap = "Swimlanes: one row per role"; this.tourX = ease(Math.max(0, u * 1.3 - 0.15)) * maxX(); }],
      [30.0, 30.6, () => { this.tourHot = "tab-agents"; }],
      [30.6, 34.9, (u) => { this.tab = "agents"; this.tourHot = null; this.tourCap = "Agents: every subagent, its role, duration, report and transcript"; this.tourY = ease(Math.max(0, u * 1.25 - 0.2)) * maxY(this.tourV); }],
      [34.9, 35.5, () => { this.tourHot = "tab-timeline"; this.tourY = 0; }],
      [35.5, 39.9, (u) => { this.tab = "timeline"; this.tourHot = null; this.tourCap = "Timeline: the whole run, event by event"; this.tourY = ease(Math.max(0, u * 1.25 - 0.2)) * maxY(this.tourV); }],
      [39.9, 41.9, () => { this.tourCap = "Software factory · live dashboard in Herdr"; }],
    ];
    let t0 = null;
    cx.timer.every(33, (cx) => {
      if (!this.snap) return;
      if (t0 === null) {
        t0 = Date.now();
        // Lets a recorder sync to the tour's clock.
        if (props()?.tour_mark) exec("touch", [props().tour_mark]).catch(() => {});
      }
      const now = (Date.now() - t0) / 1000 * speed;
      for (const [a, b, f] of steps) if (now >= a) f(Math.min(1, (now - a) / (b - a)));
      cx.notify();
    });
  }
  hot(el, id, t) {
    return this.tourHot === id ? el.bg(alpha(t.accent, "33")).border_color(t.accent) : el;
  }

  render() {
    const t = theme();
    const c = this.colors(t);
    if (props()?.doc) return h_flex().id("doc-root").size_full().bg(t.surface ?? t.chrome)
      .on_pinch((e) => this.onPinch(e)).child(this.viewer(t));
    if (!this.snap) {
      return v_flex().size_full().bg(t.surface ?? t.chrome).p(24).gap(8)
        .child(div().text_color(t.foreground).font_semibold().child("Software factory"))
        .child(div().text_color(this.error ? c.fail : t.dim).text_size(12).child(this.error ?? `Loading ${this.feature()}…`));
    }
    const body = this.tab === "graph" ? [this.graph(t, c)]
      : this.tab === "agents" ? [this.agentList(t, c)]
      : this.tab === "timeline" ? [this.timeline(t)]
      : this.tab === "cost" ? this.costView(t, c)
      : (this.snap.state.phase === "review" || this.snap.state.phase === "learn" || this.snap.state.phase === "done"
          // The live phase's section first: review rounds while reviewing, slices while building.
          ? [this.pipeline(t, c), this.now(t, c), this.review(t, c), this.durations(t, c), this.build(t, c)]
          : [this.pipeline(t, c), this.now(t, c), this.build(t, c), this.review(t, c), this.durations(t, c)]).filter(Boolean);
    const left = v_flex().id("left").flex_1().h_full().min_w(0).min_h(0)
      .child(this.header(t, c))
      .child(h_flex().px(16).py(8).gap(12).items_center().border_b(1).border_color(t.border)
        .child(this.tabs(t)).child(div().flex_1()).child(this.artifacts(t)))
      .child(this.tourV
        ? div().id("left-scroll").flex_1().min_h(0).overflow_y_scroll().track_scroll(this.tourV)
          .child(v_flex().relative().top(-this.tourY).p(14).gap(12).children(body))
        : div().id("left-scroll").flex_1().min_h(0).overflow_y_scrollbar()
          .child(v_flex().p(14).gap(12).children(body)))
      .when(Boolean(this.error), (el) => el.child(div().px(16).py(6).text_size(11).text_color(c.fail).child(this.error)));
    const main = h_flex().id("main").size_full().items_start().bg(t.surface ?? t.chrome)
      .on_pinch((e) => this.onPinch(e))
      .on_window_mouse_move((e, cx) => this.dragMove(e, cx))
      .on_window_mouse_up("left", (_e, cx) => this.endDrag(cx))
      .when(Boolean(this.drag), (el) => el.cursor_col_resize())
      .child(left)
      .when(Boolean(this.sel), (el) => el.child(this.splitter(t)).child(this.viewer(t)));
    if (!this.tourCap) return main;
    return div().relative().size_full().child(main)
      .child(h_flex().absolute().left(0).bottom(18).w_full().justify_center()
        .child(div().px(16).py(8).rounded(10).bg(alpha(t.chrome, "f2")).border(1).border_color(t.accent)
          .text_size(14).font_semibold().text_color(t.foreground).child(this.tourCap)));
  }
}
