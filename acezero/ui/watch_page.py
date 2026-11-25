# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The page `ace watch` serves (#128 pass 3).

One HTML document with inline style and script, nothing loaded from
elsewhere, so it works under watch_server's Content-Security-Policy
(default-src 'none'; inline script and style; fetch to the same origin).
It reads the token from its own URL and polls watch_server's /files and
/events?after=<seq> endpoints: live, it follows the newest build event
log; for replay, pick a file and step or play through it.

Every value from the log (model output, code, diffs, scenario names) is
put on the page as text with textContent, never as HTML: the log holds
LLM-written text. Hand-written: ace tdd cannot test browser code; the
server it talks to is built and tested (features/watch_server.feature).
"""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ACE watch</title>
<style>
:root {
  --bg: #f7f7f5; --panel: #ffffff; --ink: #1d1d1b; --muted: #6b6b66;
  --line: #e2e2dc; --red: #c4342d; --green: #1f7a3a; --amber: #a86400;
  --blue: #2457a6; --sel: #e9eefa; --code: #f1f1ec;
  --add: #e3f4e6; --del: #fbe6e4; --hunk: #eef0f7;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #161615; --panel: #1f1f1d; --ink: #e8e8e3; --muted: #9a9a93;
    --line: #34342f; --red: #ef6b61; --green: #5cc27a; --amber: #e0a43c;
    --blue: #7ea6ef; --sel: #26324a; --code: #262623;
    --add: #1c3524; --del: #3d2120; --hunk: #262b3a;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
#issues { display: flex; gap: 6px; font-weight: 600; }
#issues a { color: var(--blue); text-decoration: none; }
#issues a:hover { text-decoration: underline; }
header { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center;
  padding: 10px 16px; border-bottom: 1px solid var(--line); background: var(--panel);
  position: sticky; top: 0; z-index: 1; }
header h1 { font-size: 15px; margin: 0; font-weight: 600; }
header .grow { flex: 1; }
select, button { font: inherit; color: inherit; background: var(--bg);
  border: 1px solid var(--line); border-radius: 6px; padding: 3px 8px; }
button { cursor: pointer; min-width: 32px; }
button[aria-pressed="true"] { background: var(--sel); border-color: var(--blue); }
#summary { padding: 8px 16px; color: var(--muted); border-bottom: 1px solid var(--line);
  display: flex; flex-wrap: wrap; gap: 4px 18px; }
#summary b { color: var(--ink); font-weight: 600; }
main { display: grid; grid-template-columns: minmax(260px, 380px) 1fr; min-height: calc(100vh - 90px); }
#timeline { border-right: 1px solid var(--line); overflow: auto; max-height: calc(100vh - 90px); }
#detail { overflow: auto; max-height: calc(100vh - 90px); padding: 12px 16px; }
.cycle { border-bottom: 1px solid var(--line); }
.cycle h2 { font-size: 13px; margin: 0; padding: 8px 12px 4px; font-weight: 600; }
.cycle h2 small { color: var(--muted); font-weight: 400; margin-right: 6px; }
.ev { display: flex; gap: 8px; align-items: baseline; padding: 3px 12px 3px 22px;
  cursor: pointer; border-left: 3px solid transparent; }
.ev:hover { background: var(--sel); }
.ev.sel { background: var(--sel); border-left-color: var(--blue); }
.ev .tag { font-size: 11px; font-weight: 700; min-width: 66px; letter-spacing: .02em; }
.ev .txt { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ev .t { color: var(--muted); font-size: 12px; }
.ev.minor { padding-left: 38px; color: var(--muted); }
.RED { color: var(--red); } .GREEN { color: var(--green); }
.REFACTOR { color: var(--blue); } .LEARN { color: var(--amber); }
.ok { color: var(--green); } .bad { color: var(--red); }
#detail h3 { margin: 0 0 4px; font-size: 15px; }
#detail .meta { color: var(--muted); margin-bottom: 12px; }
#detail h4 { margin: 16px 0 6px; font-size: 13px; color: var(--muted); font-weight: 600; }
pre { background: var(--code); border: 1px solid var(--line); border-radius: 6px;
  padding: 10px; overflow: auto; margin: 0;
  font: 12.5px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
pre .add { background: var(--add); display: block; }
pre .del { background: var(--del); display: block; }
pre .hunk { background: var(--hunk); color: var(--muted); display: block; }
table { border-collapse: collapse; font-size: 13px; }
td, th { border-bottom: 1px solid var(--line); padding: 3px 10px 3px 0; text-align: left; }
th { color: var(--muted); font-weight: 600; }
.empty { color: var(--muted); padding: 24px 16px; }
#progress { padding: 8px 16px 10px; border-bottom: 1px solid var(--line); background: var(--panel); }
#progress .line { display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: baseline; }
#progress .line b { font-weight: 600; }
.bar { display: flex; height: 8px; border-radius: 4px; overflow: hidden; background: var(--line); margin-top: 6px; }
.bar span { display: block; height: 100%; border-right: 1px solid var(--panel); }
.bar .s-ok { background: var(--green); } .bar .s-bad { background: var(--red); }
.bar .s-skip { background: var(--muted); } .bar .s-run { background: var(--amber); }
.strip { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; margin-top: 6px; font-size: 12.5px; }
.strip .label { color: var(--muted); font-weight: 600; margin-right: 4px; }
.chip { display: inline-flex; gap: 4px; align-items: baseline; border: 1px solid var(--line);
  border-radius: 999px; padding: 1px 9px; background: var(--bg); cursor: pointer; white-space: nowrap; }
.chip.ok { border-color: var(--green); } .chip.bad { border-color: var(--red); color: var(--red); }
.chip.warn { border-color: var(--amber); color: var(--amber); }
.arrow { color: var(--muted); }
.gates { display: flex; flex-wrap: wrap; gap: 3px; padding: 0 12px 5px 38px; font-size: 11.5px; }
.gates .chip { padding: 0 7px; cursor: default; }
.gatelist { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; align-items: baseline; }
.gatelist .note { color: var(--muted); font-size: 12.5px; }
.secbar { display: inline-block; height: 8px; background: var(--blue); border-radius: 2px; vertical-align: middle; }
@media (max-width: 760px) {
  main { grid-template-columns: 1fr; }
  #timeline { border-right: 0; border-bottom: 1px solid var(--line); max-height: 45vh; }
  #detail { max-height: none; }
}
</style>
</head>
<body>
<header>
  <h1>ACE watch</h1>
  <span id="issues"></span>
  <select id="file" aria-label="Build event log"></select>
  <button id="live" aria-pressed="true" title="Follow the newest build as it runs">Live</button>
  <span class="grow"></span>
  <button id="first" title="First event">&#x23EE;</button>
  <button id="back" title="Previous event">&#x25C0;</button>
  <button id="play" title="Play from here">&#x25B6;</button>
  <button id="fwd" title="Next event">&#x25B6;&#x25B6;</button>
  <select id="speed" aria-label="Replay speed">
    <option value="1500">slow</option><option value="600" selected>normal</option>
    <option value="150">fast</option>
  </select>
  <span id="pos" class="t"></span>
</header>
<div id="summary"></div>
<div id="progress"></div>
<main>
  <section id="timeline" aria-label="Timeline"></section>
  <section id="detail" aria-label="Selected event"><div class="empty">Waiting for a build…</div></section>
</main>
<script>
"use strict";
const token = new URLSearchParams(location.search).get("token") || "";
const $ = (id) => document.getElementById(id);
const state = { file: null, events: [], cursor: -1, selected: -1, live: true, timer: null };

function el(tag, attrs, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") node.className = v; else node.setAttribute(k, v);
  }
  for (const kid of kids) {
    if (kid === null || kid === undefined) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

async function getJSON(path, params) {
  const q = new URLSearchParams(Object.assign({ token }, params || {}));
  const resp = await fetch(path + "?" + q.toString(), { cache: "no-store" });
  if (!resp.ok) throw new Error(path + ": HTTP " + resp.status);
  return resp.json();
}

async function refreshFiles() {
  const { files } = await getJSON("/files");
  const sel = $("file");
  const current = state.file;
  sel.replaceChildren(...files.map((f) => el("option", { value: f }, f)));
  if (state.live && files.length && files[0] !== current) {
    loadFile(files[0]);
  } else if (current) {
    sel.value = current;
  }
}

function loadFile(name) {
  state.file = name; state.events = []; state.cursor = -1; state.selected = -1;
  $("file").value = name;
  render();
}

async function poll() {
  if (!state.file) return;
  const after = state.events.length ? state.events[state.events.length - 1].seq : -1;
  const data = await getJSON("/events", { file: state.file, after: String(after) });
  if (data.file !== state.file || !data.events.length) return;
  const atEnd = state.cursor === state.events.length - 1;
  state.events.push(...data.events);
  if (state.live || atEnd) state.cursor = state.events.length - 1;
  if (state.live && (state.selected === -1 || state.selected === state.events.length - data.events.length - 1)) {
    state.selected = state.cursor;
  }
  render();
}

function visible() { return state.events.slice(0, state.cursor + 1); }

// The issues the feature's header names (build_start "issues"), linked
// when build_start's "issue_url" is an https URL; plain text otherwise, so
// a log can never turn a link into script.
function issueLinks(start) {
  const nums = (start && Array.isArray(start.data.issues)) ? start.data.issues : [];
  let base = null;
  try {
    const u = new URL(String(start && start.data.issue_url));
    if (u.protocol === "https:" && !u.username && !u.password) base = u.href.endsWith("/") ? u.href : u.href + "/";
  } catch (e) { base = null; }
  return nums.filter((n) => Number.isInteger(n) && n > 0).map((n) => base
    ? el("a", { href: base + n, target: "_blank", rel: "noopener noreferrer" }, "#" + n)
    : el("span", {}, "#" + n));
}

// "Scenario 3 of 7 · 2 passed …" and a bar, from scenario_start and
// scenario_end; logs from before those events count the scenarios seen.
function progress(events) {
  const starts = events.filter((e) => e.kind === "scenario_start");
  const ends = events.filter((e) => e.kind === "scenario_end");
  const parts = [];
  if (starts.length) {
    const last = starts[starts.length - 1];
    const total = last.data.total || starts.length;
    const okNames = ends.filter((e) => e.data.outcome === "passed" || e.data.outcome === "already satisfied");
    const failed = ends.filter((e) => e.data.outcome === "failed").length;
    const firstTry = ends.filter((e) => e.data.outcome === "passed" && e.data.green_attempts === 1).length;
    const running = starts.length > ends.length;
    const pct = ends.length ? Math.round(100 * okNames.length / ends.length) : null;
    parts.push(el("div", { class: "line" },
      el("span", {}, "scenario ", el("b", {}, (running ? last.data.position : ends.length) + " of " + total)),
      el("span", { class: "ok" }, okNames.length + " passed"),
      el("span", { class: failed ? "bad" : "" }, failed + " failed"),
      pct === null ? null : el("span", {}, el("b", {}, pct + "%"), " of finished"),
      el("span", {}, firstTry + " first try")));
    const bar = el("div", { class: "bar", title: "one segment per scenario" });
    for (let n = 0; n < total; n++) {
      const end = ends[n];
      const cls = end ? (end.data.outcome === "failed" ? "s-bad" : end.data.outcome === "skipped" ? "s-skip" : "s-ok")
        : (n === ends.length && running ? "s-run" : "");
      bar.append(el("span", { class: cls, style: "width:" + (100 / total) + "%" }));
    }
    parts.push(bar);
  } else {
    const seen = new Set(events.filter((e) => e.scenario).map((e) => e.scenario));
    if (seen.size) parts.push(el("div", { class: "line" }, el("span", {}, seen.size + " scenario(s) so far (this log has no scenario counts)")));
  }
  for (const stage of ["prepare", "finish"]) {
    const steps = [];
    events.forEach((e, i) => { if (e.kind === "build_step" && e.data.stage === stage) steps.push([e, i]); });
    if (!steps.length) continue;
    const strip = el("div", { class: "strip" }, el("span", { class: "label" }, stage === "prepare" ? "Preparing" : "Finishing"));
    steps.forEach(([e, i], n) => {
      if (n) strip.append(el("span", { class: "arrow" }, "→"));
      const d = e.data;
      const chip = el("span", { class: "chip " + (d.passed === true ? "ok" : d.passed === false ? "bad" : ""), title: d.detail, role: "button", tabindex: "0" },
        (d.passed === true ? "✓ " : d.passed === false ? "✗ " : "") + d.step + ": " + d.detail);
      chip.addEventListener("click", () => { state.selected = i; render(); });
      strip.append(chip);
    });
    parts.push(strip);
  }
  const guards = events.find((e) => e.kind === "guard_selection");
  if (guards) {
    const d = guards.data;
    parts.push(el("div", { class: "strip" }, el("span", { class: "label" }, "Guards"),
      el("span", {}, (d.guards || []).length + " test file(s) guard " + d.target + "; " + (d.skipped || []).length + " skipped (fail before the build)")));
  }
  $("progress").replaceChildren(...parts);
  $("progress").hidden = !parts.length;
}

function summary(events) {
  const start = events.find((e) => e.kind === "build_start");
  const end = events.find((e) => e.kind === "build_end");
  $("issues").replaceChildren(...issueLinks(start));
  let cost = 0, calls = 0, inTok = 0;
  const cycles = new Set();
  for (const e of events) {
    if (e.cycle !== null) cycles.add(e.cycle);
    if (e.kind === "phase_end") for (const c of e.data.calls || []) {
      calls++; inTok += c.input_tokens || 0; cost += c.cost_usd || 0;
    }
  }
  const parts = [];
  if (start) {
    parts.push(el("span", {}, "feature ", el("b", {}, start.data.feature)));
    parts.push(el("span", {}, "model ", el("b", {}, start.data.model || "default")));
    parts.push(el("span", {}, "implementation ", el("b", {}, shortPath(start.data.implementation, state.events))));
  }
  parts.push(el("span", {}, "cycles ", el("b", {}, cycles.size)));
  parts.push(el("span", {}, "LLM calls ", el("b", {}, calls), " · ", inTok.toLocaleString(), " tokens in · $", cost.toFixed(4)));
  parts.push(end ? el("span", { class: end.data.success ? "ok" : "bad" }, end.data.success ? "build passed" : "build failed")
                 : el("span", {}, state.events.length ? "running…" : ""));
  $("summary").replaceChildren(...parts);
}

// Logs written before paths were made project-relative hold absolute ones.
// The project root is the absolute test path minus a test_code event's
// relative path for the same file.
function shortPath(path, events) {
  if (!path || !path.startsWith("/")) return path;
  const start = events.find((e) => e.kind === "build_start");
  const code = events.find((e) => e.kind === "test_code");
  const test = start && start.data.test;
  if (!test || !code || !test.endsWith("/" + code.data.path)) return path;
  const root = test.slice(0, test.length - code.data.path.length);
  return path.startsWith(root) ? path.slice(root.length) : path;
}

// What an attempt's outcome means. RED's result "passed" is the new test's
// own result: failing is what RED wants. RED is rejected only when its
// result carries a rejection code (RED_INVALID:, RED_UNPARSEABLE:,
// ForbiddenImport:, …), not pytest's stderr.
function redRejected(d) { return typeof d.error === "string" && /^[A-Z][A-Za-z_]*(:| \()/.test(d.error); }
function attemptOk(e) {
  const d = e.data || {};
  if (e.phase === "RED") return !redRejected(d);
  return d.passed === true;
}
function outcome(e) {
  const d = e.data || {};
  if (e.phase === "RED") return redRejected(d) ? "test rejected" : d.passed ? "new test already passes" : "new test fails, as it should";
  return d.passed ? "tests pass" : "tests fail";
}
function firstLine(text) { return String(text || "").split("\n")[0].slice(0, 200); }

// What each gate guards against, shown beside it on the page.
const GATE_NOTES = {
  "model reply": "the model answered, and its reply parses as code",
  "trace": "the model stated the spec's rules and the test's assertions before writing code",
  "patch applied": "every SEARCH block matched exactly one place in the file",
  "protected signatures": "a scaffolded module's signatures were not rewritten",
  "valid Python": "the rewritten file still parses",
  "import filter": "no new import of a blocked module (subprocess, os, sockets…)",
  "red guard": "exactly one new test, and no existing test changed",
  "refactor scope": "REFACTOR changed only what this cycle's GREEN wrote",
  "fails for the right reason": "the new test fails on the missing behaviour, not on a broken test",
  "tests": "the tests run in the sandbox: no network, read-only workspace, dropped capabilities",
  "security scan": "bandit scans the files sent, after the tests; a HIGH-severity finding fails the attempt",
  "hash check": "checks the sandbox ran exactly the code that was sent",
  "mutation": "checks the tests catch small changes to the lines this cycle wrote",
};

function gateClass(g) { return g.passed === true ? "ok" : g.passed === false ? "bad" : ""; }
function gateMark(g) { return g.passed === true ? "✓" : g.passed === false ? "✗" : "–"; }

// Pairs each pulse start with its end and gives every streamed line to the
// run it belongs to (the open start of the same cycle and phase).
function pulseRuns(events) {
  const open = new Map(), runs = new Map(), lineOf = new Map();
  events.forEach((e, i) => {
    if (e.kind !== "pulse") return;
    const key = [e.cycle, e.phase].join("|");
    const stage = (e.data || {}).stage;
    if (stage === "start") { const r = { start: i, end: null, lines: [] }; open.set(key, r); runs.set(i, r); }
    else if (stage === "end") { const r = open.get(key); if (r) { r.end = i; runs.set(i, r); open.delete(key); } }
    else if (stage === "line") { const r = open.get(key); if (r) { r.lines.push(e.data.line); lineOf.set(i, r); } }
  });
  return { runs, lineOf };
}

// Rows the timeline does not show: a finished attempt's phase_start (its
// phase_end row stands for it), a finished sandbox run's start, streamed
// lines (they are in the run's detail), and steps and scenario starts
// (they are in the strips and the progress bar above).
function hiddenRows(events) {
  const ended = new Set();
  for (const e of events) if (e.kind === "phase_end") ended.add([e.cycle, e.phase, e.data.attempt].join("|"));
  const { runs } = pulseRuns(events);
  const hidden = new Set();
  events.forEach((e, i) => {
    const d = e.data || {};
    if (e.kind === "phase_start" && ended.has([e.cycle, e.phase, d.attempt].join("|"))) hidden.add(i);
    if (e.kind === "pulse" && d.stage === "line") hidden.add(i);
    if (e.kind === "pulse" && d.stage === "start" && runs.get(i) && runs.get(i).end !== null) hidden.add(i);
    if (e.kind === "build_step" || e.kind === "scenario_start") hidden.add(i);
  });
  return hidden;
}

function sandboxWhere(sb) {
  if (!sb) return "";
  const bits = [sb.runner, sb.container, sb.network === "none" ? "no network" : null,
    sb.workspace ? "read-only workspace" : null];
  return bits.filter(Boolean).join(" · ");
}

function testsGate(gates) { return (gates || []).find((g) => g.gate === "tests"); }

function label(e) {
  const d = e.data || {};
  switch (e.kind) {
    case "phase_start": return [e.phase, "attempt " + d.attempt + " running…", "minor"];
    case "phase_end": {
      const ok = attemptOk(e);
      const why = !ok && d.error ? " — " + firstLine(d.error) : "";
      return [e.phase, (ok ? "✓ " : "✗ ") + "attempt " + d.attempt + ": " + outcome(e) + why, "", d.seconds + "s", ok ? "ok" : "bad"];
    }
    case "test_code": return ["test", d.path, "minor"];
    case "code_diff": return ["diff", d.path + (d.kept === false ? " (not kept)" : ""), "minor"];
    case "red_rejected": return ["rejected", d.reason, "minor", "", "bad"];
    case "bullets_retrieved": return ["bullets", d.ids.length + " retrieved", "minor"];
    case "bullet_learned": return ["learned", d.content, "minor"];
    case "record_written": return ["record", d.store + ": " + d.event_type, "minor"];
    case "pulse": {
      if (d.stage === "start") return ["sandbox", d.purpose + " · running…", "minor"];
      const failing = (d.gates || []).find((g) => g.passed === false);
      const tg = testsGate(d.gates);
      const note = !d.passed && failing && failing.gate !== "tests" ? failing.gate + " " + failing.detail
        : tg && tg.detail ? tg.detail : firstLine(d.error);
      return ["sandbox", (d.passed ? "✓ " : "✗ ") + d.purpose + (note ? " · " + note : ""),
        "minor", d.seconds + "s", d.passed ? "" : "bad"];
    }
    case "prompt_context": return ["prompt", d.method + " · " + Number(d.chars).toLocaleString() + " chars (~" + Number(d.approx_tokens).toLocaleString() + " tokens)", "minor"];
    case "guard_selection": return ["guards", (d.guards || []).length + " kept, " + (d.skipped || []).length + " skipped of " + (d.candidates || []).length, "minor"];
    case "scenario_end": return ["scenario", d.outcome + (d.green_attempts ? " · " + d.green_attempts + " GREEN attempt" + (d.green_attempts > 1 ? "s" : "") : ""),
      "", d.seconds + "s", d.outcome === "passed" || d.outcome === "already satisfied" ? "ok" : d.outcome === "failed" ? "bad" : ""];
    case "build_step": return ["step", d.stage + ": " + d.step + " · " + d.detail, "minor"];
    default: return [e.kind, "", "minor"];
  }
}

function renderTimeline(events) {
  const box = $("timeline");
  if (!events.length) { box.replaceChildren(el("div", { class: "empty" }, "No events yet.")); return; }
  const groups = [];
  const hidden = hiddenRows(events);
  for (let i = 0; i < events.length; i++) {
    if (hidden.has(i) && i !== state.selected) continue;
    const e = events[i];
    let g = groups[groups.length - 1];
    const key = e.kind === "scenario_end" && g && g.scenario === e.scenario ? g.key
      : e.cycle === null ? "build" : "cycle " + e.cycle;
    if (!g || g.key !== key) { g = { key, scenario: e.scenario, items: [] }; groups.push(g); }
    if (e.scenario && !g.scenario) g.scenario = e.scenario;
    g.items.push(i);
  }
  const nodes = groups.map((g) => {
    const head = el("h2", {}, el("small", {}, g.key), g.scenario || "");
    const rows = g.items.map((i) => {
      const e = events[i];
      const [tag, text, minor, t, cls] = label(e);
      const row = el("div", { class: "ev" + (minor ? " minor" : "") + (i === state.selected ? " sel" : ""), role: "button", tabindex: "0" },
        el("span", { class: "tag " + (e.phase || "") }, e.phase && tag !== e.phase ? tag : tag),
        el("span", { class: "txt " + (cls || "") }, text),
        runningClock(e, t));
      row.addEventListener("click", () => { state.selected = i; render(); });
      row.addEventListener("keydown", (k) => { if (k.key === "Enter") { state.selected = i; render(); } });
      const gates = e.kind === "phase_end" && Array.isArray(e.data.gates) ? e.data.gates : [];
      if (!gates.length) return row;
      const strip = el("div", { class: "gates" });
      gates.forEach((g, n) => {
        if (n) strip.append(el("span", { class: "arrow" }, "→"));
        strip.append(el("span", { class: "chip " + gateClass(g), title: (g.detail || "") + (GATE_NOTES[g.gate] ? "\n" + GATE_NOTES[g.gate] : "") }, gateMark(g) + " " + g.gate));
      });
      return el("div", {}, row, strip);
    });
    return el("div", { class: "cycle" }, head, ...rows);
  });
  box.replaceChildren(...nodes);
  const sel = box.querySelector(".ev.sel");
  if (sel && state.live) sel.scrollIntoView({ block: "nearest" });
}

// A running attempt's time column ticks while following live; finished
// attempts (and replays) show the logged seconds instead.
function runningClock(e, t) {
  const running = e.kind === "phase_start" || (e.kind === "pulse" && (e.data || {}).stage === "start");
  if (!running || !state.live) return el("span", { class: "t" }, t || "");
  const span = el("span", { class: "t clock", "data-start": e.time });
  tickClock(span);
  return span;
}

function tickClock(span) {
  const seconds = Math.max(0, (Date.now() - Date.parse(span.getAttribute("data-start"))) / 1000);
  span.textContent = seconds < 60 ? Math.floor(seconds) + "s" : Math.floor(seconds / 60) + "m " + Math.floor(seconds % 60) + "s";
}

function diffPre(text) {
  const pre = el("pre");
  for (const line of text.split("\n")) {
    const cls = line.startsWith("@@") ? "hunk" : line.startsWith("+") && !line.startsWith("+++") ? "add"
              : line.startsWith("-") && !line.startsWith("---") ? "del" : null;
    pre.append(cls ? el("span", { class: cls }, line) : document.createTextNode(line + "\n"));
  }
  return pre;
}

// Each gate with its outcome, what it guards against, and for the security
// scan every bandit finding.
function gateList(gates) {
  const box = el("div", { class: "gatelist" });
  for (const g of gates) {
    box.append(el("span", { class: gateClass(g) }, gateMark(g) + " " + g.gate),
      el("span", {}, g.detail || "", GATE_NOTES[g.gate] ? el("div", { class: "note" }, GATE_NOTES[g.gate]) : null));
    if (g.gate === "security scan" && (g.findings || []).length) {
      box.append(el("span", {}), el("table", {}, el("tr", {}, el("th", {}, "rule"), el("th", {}, "severity"), el("th", {}, "where"), el("th", {}, "issue")),
        ...g.findings.map((f) => el("tr", {}, el("td", {}, f.test_id + " " + (f.test_name || "")),
          el("td", { class: f.severity === "HIGH" ? "bad" : "" }, f.severity + " / " + f.confidence),
          el("td", {}, f.file + ":" + f.line), el("td", {}, f.text + (f.cwe ? " (CWE-" + f.cwe + ")" : ""))))));
    }
  }
  return box;
}

function renderDetail(events) {
  const box = $("detail");
  const e = events[state.selected];
  if (!e) { box.replaceChildren(el("div", { class: "empty" }, events.length ? "Select an event." : "Waiting for a build…")); return; }
  const d = e.data || {};
  const parts = [
    el("h3", {}, (e.phase ? e.phase + " · " : "") + e.kind.replace(/_/g, " ")),
    el("div", { class: "meta" }, [e.scenario, e.cycle !== null ? "cycle " + e.cycle : null, e.time, "seq " + e.seq].filter(Boolean).join(" · ")),
  ];
  if (e.kind === "phase_end") {
    parts.push(el("div", { class: attemptOk(e) ? "ok" : "bad" }, outcome(e), " · ", d.seconds + "s"));
    if ((d.calls || []).length) {
      parts.push(el("h4", {}, "Model calls"));
      parts.push(el("table", {}, el("tr", {}, el("th", {}, "model"), el("th", {}, "tokens in"), el("th", {}, "out"), el("th", {}, "cost")),
        ...d.calls.map((c) => el("tr", {}, el("td", {}, c.model || "?"), el("td", {}, c.input_tokens), el("td", {}, c.output_tokens),
          el("td", {}, c.cost_usd === null ? "—" : "$" + Number(c.cost_usd).toFixed(4))))));
    }
    let gates = d.gates || [];
    if (!gates.length) {
      // GREEN and RED attempts do not list their own gates yet: show the
      // gates of this attempt's last sandbox run.
      for (let i = state.selected - 1; i >= 0; i--) {
        const p = events[i];
        if (p.kind === "phase_start" && p.cycle === e.cycle && p.phase === e.phase) break;
        if (p.kind === "pulse" && p.cycle === e.cycle && p.phase === e.phase && p.data.stage === "end") { gates = p.data.gates || []; break; }
      }
    }
    if (gates.length) { parts.push(el("h4", {}, "Gates this attempt passed through")); parts.push(gateList(gates)); }
    if (d.error) { parts.push(el("h4", {}, "Error, as the next attempt sees it")); parts.push(el("pre", {}, d.error)); }
    if (d.output) { parts.push(el("h4", {}, "Test output (tail)")); parts.push(el("pre", {}, d.output)); }
    if (d.files) {
      parts.push(el("h4", {}, "Files after this phase (sha256)"));
      parts.push(el("table", {}, ...Object.entries(d.files).map(([p, h]) => el("tr", {}, el("td", {}, p), el("td", { class: "t" }, h ? h.slice(0, 12) : "missing")))));
    }
  } else if (e.kind === "test_code") {
    parts.push(el("h4", {}, d.path)); parts.push(el("pre", {}, d.code));
  } else if (e.kind === "code_diff") {
    parts.push(el("h4", {}, d.path + (d.kept === false ? " — produced but not kept" : "")));
    parts.push(diffPre(d.diff));
  } else if (e.kind === "pulse") {
    const { runs, lineOf } = pulseRuns(events);
    const run = runs.get(state.selected) || lineOf.get(state.selected);
    const start = run ? events[run.start] : e;
    const end = run && run.end !== null ? events[run.end] : null;
    const sd = start.data || {};
    parts.push(el("div", {}, "Why: ", el("b", {}, sd.purpose || "?"), " · ", sd.files + " file(s) sent · tests: " + (sd.tests || []).join(", ")));
    if (sd.sandbox) {
      parts.push(el("h4", {}, "Where it ran"));
      parts.push(el("table", {}, ...Object.entries(sd.sandbox).map(([k, v]) => el("tr", {}, el("td", {}, k), el("td", {}, String(v))))));
    }
    if (end) {
      const ed = end.data;
      parts.push(el("div", { class: ed.passed ? "ok" : "bad" }, (ed.passed ? "passed" : "failed") + (ed.error ? " — " + firstLine(ed.error) : "") + " · " + ed.seconds + "s"));
      if ((ed.gates || []).length) { parts.push(el("h4", {}, "Sandbox gates")); parts.push(gateList(ed.gates)); }
    } else {
      parts.push(el("div", {}, "running…"));
    }
    if (run && run.lines.length) {
      parts.push(el("h4", {}, "Output, live (" + run.lines.length + " line" + (run.lines.length > 1 ? "s" : "") + ")"));
      parts.push(el("pre", {}, run.lines.join("\n")));
    } else if (end && end.data.output) {
      parts.push(el("h4", {}, "Output (tail)")); parts.push(el("pre", {}, end.data.output));
    }
  } else if (e.kind === "prompt_context") {
    parts.push(el("div", {}, Number(d.chars).toLocaleString() + " characters, about " + Number(d.approx_tokens).toLocaleString() + " tokens"));
    parts.push(el("h4", {}, "Sections"));
    const max = Math.max(1, ...(d.sections || []).map((x) => x.chars));
    parts.push(el("table", {}, ...(d.sections || []).map((x) => el("tr", {},
      el("td", {}, x.name), el("td", { class: "t" }, Number(x.chars).toLocaleString()),
      el("td", {}, el("span", { class: "secbar", style: "width:" + Math.max(2, Math.round(160 * x.chars / max)) + "px" }))))));
    if ((d.bullet_ids || []).length) { parts.push(el("h4", {}, "Playbook bullets in the prompt")); parts.push(el("pre", {}, d.bullet_ids.join("\n"))); }
    if ((d.curated_ids || []).length) { parts.push(el("h4", {}, "Curated rules it must acknowledge")); parts.push(el("pre", {}, d.curated_ids.join("\n"))); }
  } else if (e.kind === "guard_selection") {
    parts.push(el("div", {}, (d.guards || []).length + " of " + (d.candidates || []).length + " test file(s) guard " + d.target + ": they run with every GREEN and REFACTOR, so a change that breaks them is caught."));
    const found = d.found_by || {};
    parts.push(el("h4", {}, "Kept"));
    parts.push(el("table", {}, ...(d.guards || []).map((k) => el("tr", {}, el("td", {}, k),
      el("td", { class: "t" }, (found[k] || []).map((f) => "imports " + f.module + " (" + f.role + ")").join(", "))))));
    if ((d.skipped || []).length) {
      parts.push(el("h4", {}, "Skipped: they fail before the build changes anything"));
      for (const sk of d.skipped) { parts.push(el("div", {}, el("b", {}, sk.path), sk.error ? " — " + sk.error : "")); if (sk.output) parts.push(el("pre", {}, sk.output)); }
    }
  } else if (e.kind === "build_step" || e.kind === "scenario_end" || e.kind === "scenario_start") {
    parts.push(el("pre", {}, JSON.stringify(d, null, 2)));
  } else if (e.kind === "bullets_retrieved") {
    parts.push(el("h4", {}, "Playbook bullets in this attempt's prompt"));
    parts.push(el("pre", {}, d.ids.join("\n")));
  } else {
    parts.push(el("pre", {}, JSON.stringify(d, null, 2)));
  }
  box.replaceChildren(...parts);
}

function render() {
  const events = visible();
  if (state.selected > state.cursor) state.selected = state.cursor;
  summary(events);
  progress(events);
  renderTimeline(events);
  renderDetail(events);
  $("pos").textContent = state.events.length ? (state.cursor + 1) + " / " + state.events.length : "";
  $("live").setAttribute("aria-pressed", String(state.live));
  $("play").textContent = state.timer ? "⏸" : "▶";
}

function step(delta) {
  state.live = false;
  state.cursor = Math.max(-1, Math.min(state.events.length - 1, state.cursor + delta));
  state.selected = state.cursor;
  render();
}

function togglePlay() {
  if (state.timer) { clearInterval(state.timer); state.timer = null; render(); return; }
  state.live = false;
  if (state.cursor >= state.events.length - 1) state.cursor = -1;
  state.timer = setInterval(() => {
    if (state.cursor >= state.events.length - 1) { clearInterval(state.timer); state.timer = null; render(); return; }
    step(1);
  }, Number($("speed").value));
  render();
}

$("file").addEventListener("change", (ev) => { state.live = false; loadFile(ev.target.value); poll().catch(report); });
$("live").addEventListener("click", () => {
  state.live = !state.live;
  if (state.live) { state.cursor = state.events.length - 1; state.selected = state.cursor; refreshFiles().catch(report); }
  render();
});
$("first").addEventListener("click", () => { state.live = false; state.cursor = 0; state.selected = 0; render(); });
$("back").addEventListener("click", () => step(-1));
$("fwd").addEventListener("click", () => step(1));
$("play").addEventListener("click", togglePlay);

function report(err) { $("pos").textContent = String(err.message || err); }

refreshFiles().then(poll).catch(report);
setInterval(() => poll().catch(report), 1000);
setInterval(() => { for (const span of document.querySelectorAll(".clock")) tickClock(span); }, 1000);
setInterval(() => { if (state.live) refreshFiles().catch(report); }, 3000);
</script>
</body>
</html>
"""
