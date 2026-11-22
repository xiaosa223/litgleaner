(() => {
"use strict";
const { desk: D, icons: ICONS } = window.DESK_DATA;
const TODAY = "2026-11-22";
const EDGE = {
  support: { label: "支持", dir: true }, rebut: { label: "反驳", dir: true }, cause: { label: "导致", dir: true },
  premise: { label: "前提", dir: true }, contrast: { label: "对比", dir: false }, example: { label: "举例", dir: true },
  related: { label: "相关", dir: false },
};
const EDGE_KEYS = Object.keys(EDGE);
const GROUNDING = new Set(["support", "cause", "premise", "example", "related"]);
const TAG = {
  idea: { label: "想法", icon: "lightbulb" }, question: { label: "疑问", icon: "circle-help" },
  gap: { label: "空白", icon: "circle-dashed" }, conclusion: { label: "结论", icon: "flag" },
};
const OFF = 4000;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const ic = (name, cls = "") => '<svg class="i ' + cls + '" viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[name] || "") + "</svg>";
const PAPER = Object.fromEntries(D.papers.map((p) => [p.id, p]));
const narrowQ = () => window.matchMedia("(max-width: 900px)").matches;
const shortVenue = (v) => (v || "").replace(/International Conference on|IEEE|Proceedings of|\(.*?\)/g, "").replace(/\s+/g, " ").trim();
const newId = (p) => p + Math.random().toString(36).slice(2, 8);

let S = {
  nodes: D.nodes.map((n) => ({ ...n })),
  edges: D.edges.map((e) => ({ ...e })),
  view: { x: 0, y: 0, k: 1 },
  sel: [], selEdge: null, tool: "select", chain: false,
  shelfOpen: !narrowQ(), peek: null, overlay: null, editing: null,
  theme: window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
  query: "", reasons: true, hint: true, connectFrom: null,
  question: D.question,
};
const UNDO = [], REDO = [];
const SIZE = {};
let POS = {};
let drag = null;
let spaceDown = false;
const el = {};

const snapshot = () => JSON.stringify({ nodes: S.nodes, edges: S.edges });
function commit(patch, before = snapshot()) {
  UNDO.push(before); REDO.length = 0;
  S = { ...S, ...(typeof patch === "function" ? patch(S) : patch) };
  render();
}
function set(patch) { S = { ...S, ...(typeof patch === "function" ? patch(S) : patch) }; render(); }
function restore(json) { const { nodes, edges } = JSON.parse(json); S = { ...S, nodes, edges, sel: S.sel.filter((id) => nodes.some((n) => n.id === id)), selEdge: null, editing: null }; render(); }

let toastTimer = 0;
function toast(text) {
  const t = document.getElementById("toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 2400);
}

/* ---------- 图的纯函数 ---------- */
const nodeById = (id) => S.nodes.find((n) => n.id === id);
const pos = (n) => POS[n.id] || n;
const sizeOf = (n) => n.kind === "frame" ? { w: n.w, h: n.h } : (SIZE[n.id] || { w: 232, h: 100 });
const rectOf = (n) => { const p = pos(n); const s = sizeOf(n); return { x: p.x, y: p.y, w: s.w, h: s.h }; };
const centerOf = (r) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 });
const paperOfNode = (n) => (n.kind === "paper" || n.kind === "excerpt") ? PAPER[n.paper] : null;
const nodeName = (n) => n.kind === "paper" ? PAPER[n.paper].label : n.kind === "excerpt" ? "摘句 · " + PAPER[n.paper].label : n.kind === "frame" ? n.name : (n.text || "").slice(0, 18) || "空白想法";

function clip(r, from, to) {
  const c = centerOf(r);
  const dx = to.x - from.x, dy = to.y - from.y;
  if (!dx && !dy) return c;
  const tx = dx ? (r.w / 2 + 6) / Math.abs(dx) : Infinity;
  const ty = dy ? (r.h / 2 + 6) / Math.abs(dy) : Infinity;
  const t = Math.min(tx, ty);
  return { x: c.x + dx * t, y: c.y + dy * t };
}

function reach(start, forward) {
  const seen = new Set([start]);
  const edges = new Set();
  const queue = [start];
  while (queue.length) {
    const cur = queue.shift();
    for (const e of S.edges) {
      const from = forward ? e.from : e.to;
      const to = forward ? e.to : e.from;
      if (from !== cur) continue;
      edges.add(e.id);
      if (!seen.has(to)) { seen.add(to); queue.push(to); }
    }
  }
  return { nodes: seen, edges };
}

function grounded(id) {
  const seen = new Set([id]);
  const queue = [id];
  while (queue.length) {
    const cur = queue.shift();
    for (const e of S.edges) {
      if (e.to !== cur || !GROUNDING.has(e.type) || seen.has(e.from)) continue;
      const n = nodeById(e.from);
      if (n.kind === "paper" || n.kind === "excerpt") return true;
      seen.add(e.from); queue.push(e.from);
    }
  }
  return false;
}

function checks() {
  const notes = S.nodes.filter((n) => n.kind === "note");
  return {
    ungrounded: notes.filter((n) => n.tag === "conclusion" && !grounded(n.id)),
    conclusions: notes.filter((n) => n.tag === "conclusion"),
    rebuts: S.edges.filter((e) => e.type === "rebut" && !e.answered),
    open: notes.filter((n) => n.tag === "question" && !n.resolved),
    lonely: notes.filter((n) => !S.edges.some((e) => e.from === n.id || e.to === n.id)),
  };
}

function citesBetween(a, b) {
  if (!a || !b || a === b) return null;
  if (D.citations.some((c) => c.a === a && c.b === b)) return PAPER[a].label + " 引用了 " + PAPER[b].label;
  if (D.citations.some((c) => c.a === b && c.b === a)) return PAPER[b].label + " 引用了 " + PAPER[a].label;
  return null;
}

function bounds(nodes) {
  if (!nodes.length) return { x: 0, y: 0, w: 800, h: 600 };
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const n of nodes) { const r = rectOf(n); x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y - 24); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); }
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/* ---------- 顶栏、论文架 ---------- */
function renderTop() {
  return '<button class="iconbtn" data-act="back" aria-label="返回课题">' + ic("arrow-left") + "</button>" +
    '<button class="iconbtn" data-act="shelf" aria-pressed="' + S.shelfOpen + '" aria-label="论文架">' + ic("library") + "</button>" +
    '<div class="crumb"><span class="where">' + esc(D.topic.name) + " · 台面</span>" +
    '<div class="qtitle" contenteditable="true" spellcheck="false" role="textbox" aria-label="要想清楚的问题" data-edit="question">' + esc(S.question) + "</div>" +
    '<span class="goal" title="' + esc("目标 " + D.topic.goal.n + "：" + D.topic.goal.text) + '">' + ic("target", "s12") + "<span>目标 " + D.topic.goal.n + " · " + esc(D.topic.goal.text) + "</span></span></div>" +
    '<button class="iconbtn" data-act="undo" aria-label="撤销"' + (UNDO.length ? "" : " disabled") + ">" + ic("chevron-left") + "</button>" +
    '<button class="iconbtn" data-act="redo" aria-label="重做"' + (REDO.length ? "" : " disabled") + ">" + ic("chevron-right") + "</button>" +
    '<button class="iconbtn" data-act="display" aria-label="显示">' + ic("sliders-horizontal") + "</button>" +
    '<button class="iconbtn" data-act="help" aria-label="快捷键与图例">' + ic("keyboard") + "</button>";
}

function renderShelf() {
  const q = S.query.trim().toLowerCase();
  const onCanvas = new Set(S.nodes.filter((n) => n.kind === "paper").map((n) => n.paper));
  const item = (p) => {
    const on = onCanvas.has(p.id);
    return '<div class="sp-item' + (on ? " on" : "") + '" draggable="' + !on + '" data-shelf="' + p.id + '" title="' + (on ? "在画布上找到它" : "拖到画布上，或点右侧加号") + '">' +
      '<span class="ic">' + ic("file-text", "s14") + '</span><div style="min-width:0;flex:1"><div class="l">' + esc(p.label) + '</div><div class="ti">' + esc(p.title) + '</div><div class="st">' + esc(p.year) +
      (p.fulltext === "parsed" ? "" : " · 只有摘要") + "</div></div>" +
      (on ? "" : '<button class="iconbtn add" style="width:24px;height:24px" data-shelf-add="' + p.id + '" aria-label="放到画布中央">' + ic("plus", "s14") + "</button>") + "</div>";
  };
  const match = (p) => !q || (p.label + " " + p.title).toLowerCase().includes(q);
  const mine = D.papers.filter((p) => !p.candidate && match(p));
  const cands = D.papers.filter((p) => p.candidate && match(p));
  return '<div class="shelf-h"><div class="t">' + ic("library", "s14") + "论文架</div>" +
    '<label class="find">' + ic("search", "s14") + '<input id="shelf-q" placeholder="找论文" value="' + esc(S.query) + '" aria-label="在论文架里找"></label></div>' +
    '<div class="shelf-list"><div class="shelf-sec">这个课题 · ' + mine.length + "</div>" + mine.map(item).join("") +
    (cands.length ? '<div class="shelf-sec">文库里还有（提到 RflyMAD）</div>' + cands.map(item).join("") : "") + "</div>";
}

/* ---------- 画布内容 ---------- */
const handles = '<span class="handle n" data-handle></span><span class="handle e" data-handle></span><span class="handle s" data-handle></span><span class="handle w" data-handle></span>';

function nodeHtml(n) {
  const p = pos(n);
  const sel = S.sel.includes(n.id) ? " sel" : "";
  const style = 'style="left:' + p.x + "px;top:" + p.y + 'px"';
  if (n.kind === "frame") {
    return '<div class="frame' + sel + '" data-id="' + n.id + '" style="left:' + p.x + "px;top:" + p.y + "px;width:" + n.w + "px;height:" + n.h + 'px">' +
      '<div class="f-name" data-frame-name="' + n.id + '"' + (S.editing === n.id ? ' contenteditable="true"' : "") + ">" + esc(n.name) + '</div><span class="f-resize" data-resize="' + n.id + '"></span></div>';
  }
  if (n.kind === "paper") {
    const pp = PAPER[n.paper];
    return '<div class="node paper' + sel + '" data-id="' + n.id + '" tabindex="0" aria-label="论文 ' + esc(pp.label) + '" ' + style + ">" +
      '<div class="n-head"><span class="ic">' + ic("file-text", "s14") + "</span>" + esc(pp.label) + '<span class="rs ' + (pp.status || "") + '" title="' + (pp.status === "reading" ? "在读" : "未读") + '"></span></div>' +
      '<div class="n-title">' + esc(pp.title) + '</div><div class="n-meta">' + esc(pp.year) + " · " + esc(shortVenue(pp.venue)) + "</div>" + handles + "</div>";
  }
  if (n.kind === "excerpt") {
    const pp = PAPER[n.paper];
    const where = n.page != null ? "p." + (n.page + 1) : "摘要";
    return '<div class="node excerpt' + sel + '" data-id="' + n.id + '" tabindex="0" aria-label="摘句，来自 ' + esc(pp.label) + '" ' + style + ">" +
      '<div class="n-quote">“' + esc(n.quote) + '”</div><button class="n-src" data-src="' + n.id + '">' + ic("quote", "s12") + esc(pp.label) + " · " + where + "</button>" + handles + "</div>";
  }
  const t = TAG[n.tag];
  const editing = S.editing === n.id;
  const done = n.tag === "question" && n.resolved ? '<span class="done">· 已回答</span>' : "";
  const warn = n.tag === "conclusion" && !grounded(n.id) ? '<div class="n-warn">' + ic("circle-alert", "s12") + "还没有落到原文上</div>" : "";
  const change = n.tag === "conclusion" ? '<div class="n-change"><b>什么会让我改主意</b>' + (n.change ? esc(n.change) : '<span style="color:var(--faint)">还没写</span>') + "</div>" : "";
  return '<div class="node note tag-' + n.tag + sel + '" data-id="' + n.id + '" tabindex="0" aria-label="' + t.label + '" ' + style + ">" +
    '<div class="n-tag">' + ic(t.icon, "s12") + t.label + (n.date ? " · " + Number(n.date.slice(5, 7)) + "/" + Number(n.date.slice(8)) : "") + done + "</div>" +
    '<div class="n-text" data-text="' + n.id + '"' + (editing ? ' contenteditable="true"' : "") + ">" + esc(n.text) + "</div>" + change + warn + handles + "</div>";
}

function renderWorld() {
  const frames = S.nodes.filter((n) => n.kind === "frame");
  const cards = S.nodes.filter((n) => n.kind !== "frame");
  el.world.innerHTML = frames.map(nodeHtml).join("") +
    '<svg class="edges" style="left:' + -OFF + "px;top:" + -OFF + 'px;width:' + OFF * 3 + "px;height:" + OFF * 3 + 'px"><g id="edge-g" transform="translate(' + OFF + "," + OFF + ')"></g></svg>' +
    cards.map(nodeHtml).join("") + '<div id="labels"></div>';
  for (const node of el.world.querySelectorAll(".node")) SIZE[node.dataset.id] = { w: node.offsetWidth, h: node.offsetHeight };
  if (S.editing) { focusEditing(); setTimeout(focusEditing, 0); }
}

function focusEditing() {
  if (!S.editing) return;
  const t = el.world.querySelector('[data-text="' + S.editing + '"], [data-frame-name="' + S.editing + '"]');
  if (!t || document.activeElement === t) return;
  t.focus();
  const r = document.createRange(); r.selectNodeContents(t); r.collapse(false);
  const s = getSelection(); s.removeAllRanges(); s.addRange(r);
}

function edgeGeom(e) {
  const a = nodeById(e.from), b = nodeById(e.to);
  const ra = rectOf(a), rb = rectOf(b);
  const ca = centerOf(ra), cb = centerOf(rb);
  const pa = clip(ra, ca, cb), pb = clip(rb, cb, ca);
  return { pa, pb, mid: { x: (pa.x + pb.x) / 2, y: (pa.y + pb.y) / 2 } };
}

function arrow(pa, pb) {
  const ang = Math.atan2(pb.y - pa.y, pb.x - pa.x);
  const L = 10, W = 5;
  const bx = pb.x - Math.cos(ang) * L, by = pb.y - Math.sin(ang) * L;
  const nx = -Math.sin(ang) * W, ny = Math.cos(ang) * W;
  return "M" + pb.x + " " + pb.y + "L" + (bx + nx) + " " + (by + ny) + "L" + (bx - nx) + " " + (by - ny) + "Z";
}

function chainSets() {
  if (S.sel.length !== 1) return null;
  const id = S.sel[0];
  if (!S.chain) {
    const edges = new Set(S.edges.filter((e) => e.from === id || e.to === id).map((e) => e.id));
    return { nodes: new Set([id]), edges, dim: false };
  }
  const up = reach(id, false), down = reach(id, true);
  return { nodes: new Set([...up.nodes, ...down.nodes]), edges: new Set([...up.edges, ...down.edges]), dim: true };
}

function remeasure() {
  for (const node of el.world.querySelectorAll(".node")) SIZE[node.dataset.id] = { w: node.offsetWidth, h: node.offsetHeight };
  drawEdges();
}

function drawEdges() {
  const g = document.getElementById("edge-g");
  const labels = document.getElementById("labels");
  if (!g) return;
  const chain = chainSets();
  let svg = "", html = "";
  for (const e of S.edges) {
    const { pa, pb, mid } = edgeGeom(e);
    const on = chain?.edges.has(e.id) ? " on" : "";
    const sel = S.selEdge === e.id ? " sel" : "";
    const d = "M" + pa.x + " " + pa.y + "L" + pb.x + " " + pb.y;
    svg += '<g class="t-' + e.type + on + sel + '" data-edge="' + e.id + '"><path class="hit" d="' + d + '"/><path class="ln" d="' + d + '"/>' + (EDGE[e.type].dir ? '<path class="head" d="' + arrow(pa, pb) + '"/>' : "") + "</g>";
    const reason = S.reasons && e.reason ? '<span class="rs">· ' + esc(e.reason.length > 16 ? e.reason.slice(0, 16) + "…" : e.reason) + "</span>" : (e.reason ? ic("message-square-text", "s12") : "");
    const answered = e.type === "rebut" && e.answered ? '<span class="ok">' + ic("circle-check", "s12") + "</span>" : "";
    html += '<div class="elabel t-' + e.type + on + sel + '" data-edge="' + e.id + '" style="left:' + mid.x + "px;top:" + mid.y + 'px" title="' + esc(EDGE[e.type].label + (e.reason ? "：" + e.reason : "")) + '">' + answered + EDGE[e.type].label + reason + "</div>";
  }
  if (drag?.kind === "connect" && drag.to) {
    const a = rectOf(nodeById(drag.from));
    const c = centerOf(a);
    const p = clip(a, c, drag.to);
    svg += '<path class="draft" d="M' + p.x + " " + p.y + "L" + drag.to.x + " " + drag.to.y + '"/>';
  }
  g.innerHTML = svg;
  labels.innerHTML = html;
  el.canvas.classList.toggle("dimming", Boolean(chain?.dim));
  for (const n of el.world.querySelectorAll(".node, .frame")) n.classList.toggle("on", Boolean(chain?.nodes.has(n.dataset.id)));
}

function applyView() {
  const { x, y, k } = S.view;
  el.world.style.transform = "translate(" + x + "px," + y + "px) scale(" + k + ")";
  el.canvas.style.setProperty("--dot", 24 * k + "px");
  el.canvas.style.setProperty("--dx", x + "px");
  el.canvas.style.setProperty("--dy", y + "px");
  const far = k < 0.6;
  el.world.style.setProperty("--ik", String(Math.min(1 / k, 2.6)));
  if (far !== el.world.classList.contains("far") || far) { el.world.classList.toggle("far", far); remeasure(); }
  el.zoomPct && (el.zoomPct.textContent = Math.round(k * 100) + "%");
  renderMinimap();
  placeSelbar();
}

/* ---------- 浮动控件 ---------- */
function renderFloats() {
  const c = checks();
  const chips = [];
  chips.push(c.conclusions.length === 0 ? "" : c.ungrounded.length
    ? '<button class="chk warn" data-check="ungrounded">' + ic("circle-alert", "s12") + c.ungrounded.length + " 个结论没落到原文</button>"
    : '<span class="chk ok">' + ic("circle-check", "s12") + "结论都落到了原文</span>");
  if (c.rebuts.length) chips.push('<button class="chk warn" data-check="rebuts">' + c.rebuts.length + " 处反驳待回应</button>");
  if (c.open.length) chips.push('<button class="chk" data-check="open">' + c.open.length + " 个疑问未回答</button>");
  if (c.lonely.length) chips.push('<button class="chk" data-check="lonely">' + c.lonely.length + " 个想法没连线</button>");
  const tools = [["select", "mouse-pointer-2", "选择", "V"], ["hand", "hand", "平移", "H"]];
  return '<div class="float checks" role="status"><span class="ttl">' + ic("git-branch", "s14") + "推理检查</span>" + chips.join("") + "</div>" +
    (S.hint ? '<div class="float hint">双击空白写想法 · 从卡片边上的圆点拉线 · ⌘ + 滚轮缩放 <button class="iconbtn" style="width:20px;height:20px;display:inline-grid;vertical-align:middle" data-act="hide-hint" aria-label="知道了">' + ic("x", "s12") + "</button></div>" : "") +
    '<div class="float tools" role="toolbar" aria-label="工具">' +
    tools.map(([t, i, l, k]) => '<button class="iconbtn" data-tool="' + t + '" aria-pressed="' + (S.tool === t) + '" title="' + l + "（" + k + '）" aria-label="' + l + '">' + ic(i) + "</button>").join("") +
    '<span class="sep"></span><button class="iconbtn" data-act="new-note" title="写一个想法（N）" aria-label="写一个想法">' + ic("sticky-note") + "</button>" +
    '<button class="iconbtn" data-tool="frame" aria-pressed="' + (S.tool === "frame") + '" title="画一个区域（F）" aria-label="画一个区域">' + ic("frame") + "</button>" +
    '<button class="iconbtn" data-act="connect" aria-pressed="' + Boolean(S.connectFrom) + '" title="从选中的卡片连线（L）" aria-label="连线"' + (S.sel.length === 1 ? "" : " disabled") + ">" + ic("spline") + "</button>" +
    '<span class="sep"></span><button class="iconbtn" data-act="chain" aria-pressed="' + S.chain + '" title="只看选中卡片的推理链（R）" aria-label="推理链"' + (S.sel.length === 1 ? "" : " disabled") + ">" + ic("eye") + "</button></div>" +
    '<div class="float zoom"><button class="iconbtn" data-act="zoom-out" aria-label="缩小">' + ic("zoom-out") + '</button><button class="pct" data-act="zoom-100" id="zoom-pct" title="100%（⇧0）"></button>' +
    '<button class="iconbtn" data-act="zoom-in" aria-label="放大">' + ic("zoom-in") + '</button><button class="iconbtn" data-act="fit" title="看全部（⇧1）" aria-label="看全部">' + ic("maximize") + "</button></div>" +
    '<div class="float minimap" id="minimap" aria-hidden="true"></div><div id="selbar"></div>';
}

function renderMinimap() {
  const mm = document.getElementById("minimap");
  if (!mm) return;
  const all = bounds(S.nodes);
  const cw = el.canvas.clientWidth, ch = el.canvas.clientHeight;
  const vp = { x: -S.view.x / S.view.k, y: -S.view.y / S.view.k, w: cw / S.view.k, h: ch / S.view.k };
  const x0 = Math.min(all.x, vp.x) - 40, y0 = Math.min(all.y, vp.y) - 40;
  const x1 = Math.max(all.x + all.w, vp.x + vp.w) + 40, y1 = Math.max(all.y + all.h, vp.y + vp.h) + 40;
  mm.dataset.box = [x0, y0, x1 - x0, y1 - y0].join(",");
  mm.innerHTML = '<svg viewBox="' + x0 + " " + y0 + " " + (x1 - x0) + " " + (y1 - y0) + '" preserveAspectRatio="xMidYMid meet">' +
    S.nodes.map((n) => { const r = rectOf(n); return '<rect class="' + (n.kind === "frame" ? "mf" : "mn" + (n.kind === "note" ? " note" : "") + (S.sel.includes(n.id) ? " sel" : "")) + '" x="' + r.x + '" y="' + r.y + '" width="' + r.w + '" height="' + r.h + '" rx="' + (n.kind === "frame" ? 16 : 8) + '"/>'; }).join("") +
    '<rect class="vp" x="' + vp.x + '" y="' + vp.y + '" width="' + vp.w + '" height="' + vp.h + '" rx="6"/></svg>';
}

/* ---------- 选中后的工具条 ---------- */
function selbarHtml() {
  if (S.editing || (S.peek && S.sel.length === 1 && S.sel[0] === S.peek)) return "";
  if (S.selEdge) {
    const e = S.edges.find((x) => x.id === S.selEdge);
    if (!e) return "";
    const a = nodeById(e.from), b = nodeById(e.to);
    const fact = citesBetween(paperOfNode(a)?.id, paperOfNode(b)?.id);
    return EDGE_KEYS.map((k, i) => '<button class="b' + (k === "rebut" ? " warn" : "") + '" data-etype="' + k + '" aria-pressed="' + (e.type === k) + '" title="' + EDGE[k].label + "（" + (i + 1) + '）">' + EDGE[k].label + "</button>").join("") +
      '<span class="sep"></span>' + (EDGE[e.type].dir ? '<button class="b" data-act="flip" title="反过来">' + ic("arrow-left-right", "s14") + "</button>" : "") +
      '<input id="reason" placeholder="为什么？（可不写）" value="' + esc(e.reason || "") + '" aria-label="连线的理由">' +
      (e.type === "rebut" ? '<button class="b" data-act="answered" aria-pressed="' + Boolean(e.answered) + '">' + ic("circle-check", "s14") + "已回应</button>" : "") +
      (fact ? '<span class="sep"></span><span class="fact" title="来自引用数据，不是模型判断">' + ic("link-2", "s12") + esc(fact) + "</span>" : "") +
      '<span class="sep"></span><button class="b" data-act="delete" title="删除（⌫）">' + ic("trash-2", "s14") + "</button>";
  }
  if (!S.sel.length) return "";
  if (S.sel.length > 1) {
    return '<button class="b" data-act="wrap-frame">' + ic("frame", "s14") + "框成一个区域</button>" +
      '<span class="sep"></span><button class="b" data-act="delete">' + ic("trash-2", "s14") + "删除 " + S.sel.length + " 个</button>";
  }
  const n = nodeById(S.sel[0]);
  if (!n) return "";
  const chain = '<button class="b" data-act="chain" aria-pressed="' + S.chain + '" title="只看推理链（R）">' + ic("eye", "s14") + "推理链</button>";
  const del = '<button class="b" data-act="delete" title="' + (n.kind === "paper" ? "从画布移走，论文还在论文架上" : "删除（⌫）") + '">' + ic("trash-2", "s14") + "</button>";
  if (n.kind === "frame") return '<button class="b" data-act="rename">' + ic("pen-line", "s14") + "改名</button>" + '<span class="sep"></span><button class="b" data-act="delete" title="只删区域，卡片保留">' + ic("trash-2", "s14") + "删区域</button>";
  if (n.kind === "paper") return '<button class="b" data-act="peek">' + ic("book-open", "s14") + "看这篇<kbd>↵</kbd></button>" + chain + '<span class="sep"></span>' + del;
  if (n.kind === "excerpt") return '<button class="b" data-act="peek">' + ic("book-open", "s14") + "看原文<kbd>↵</kbd></button>" + chain + '<span class="sep"></span>' + del;
  return Object.entries(TAG).map(([k, t]) => '<button class="b" data-tag="' + k + '" aria-pressed="' + (n.tag === k) + '">' + ic(t.icon, "s14") + t.label + "</button>").join("") +
    '<span class="sep"></span>' + (n.tag === "question" ? '<button class="b" data-act="resolve" aria-pressed="' + Boolean(n.resolved) + '">' + ic("circle-check", "s14") + "已回答</button>" : "") +
    (n.tag === "conclusion" ? '<button class="b" data-act="change">改主意的条件</button>' : "") +
    '<button class="b" data-act="edit" title="编辑（↵）">' + ic("pen-line", "s14") + "</button>" + chain + del;
}

function placeSelbar() {
  const bar = document.getElementById("selbar");
  if (!bar) return;
  if (drag && drag.kind !== "connect") { bar.innerHTML = ""; return; }
  const html = selbarHtml();
  if (!html) { bar.className = ""; bar.innerHTML = ""; return; }
  let wx, wy;
  if (S.selEdge) {
    const e = S.edges.find((x) => x.id === S.selEdge);
    if (!e) return;
    const m = edgeGeom(e).mid; wx = m.x; wy = m.y - 10;
  } else {
    const rs = S.sel.map((id) => rectOf(nodeById(id)));
    wx = rs.reduce((s, r) => s + r.x + r.w / 2, 0) / rs.length;
    wy = Math.min(...rs.map((r) => r.y)) - (rs.length === 1 && nodeById(S.sel[0]).kind === "frame" ? 26 : 0);
  }
  const x = wx * S.view.k + S.view.x, y = Math.max(54, wy * S.view.k + S.view.y);
  if (bar.dataset.html !== html) { bar.innerHTML = html; bar.dataset.html = html; }
  bar.className = "selbar";
  const half = bar.offsetWidth / 2 + 8;
  bar.style.left = Math.min(Math.max(x, half), el.canvas.clientWidth - half) + "px";
  bar.style.top = y + "px";
}

/* ---------- 速览 ---------- */
function relationsOf(ids) {
  return S.edges.filter((e) => ids.includes(e.from) || ids.includes(e.to)).map((e) => {
    const out = ids.includes(e.from);
    const other = nodeById(out ? e.to : e.from);
    return '<button class="rel" data-goto="' + other.id + '"><span class="ty t-' + e.type + '">' + (out ? "" : "被") + EDGE[e.type].label + "</span>" + ic(out ? "chevron-right" : "chevron-left", "s12") + "<span>" + esc(nodeName(other)) + "</span></button>";
  }).join("");
}

function pageHtml(pp, page, bbox) {
  if (page == null || !(pp.pages || []).includes(page)) return "";
  const size = pp.page_size || [595, 842];
  return '<div class="page" data-act="open-original" data-page="' + page + '" style="aspect-ratio:' + size[0] + "/" + size[1] + '"><img alt="第 ' + (page + 1) + ' 页" src="pages/' + pp.id + "-" + page + '.png">' +
    (bbox ? '<div class="hl" style="left:' + bbox[0] / 10 + "%;top:" + bbox[1] / 10 + "%;width:" + (bbox[2] - bbox[0]) / 10 + "%;height:" + (bbox[3] - bbox[1]) / 10 + '%"></div>' : "") + "</div>" +
    '<div class="page-cap"><span>第 ' + (page + 1) + " 页" + (bbox ? " · 框出的是所在段落" : "") + "</span><span>点击在领读器里打开</span></div>";
}

function renderPeek() {
  const n = S.peek && nodeById(S.peek);
  if (!n) return "";
  const pp = paperOfNode(n);
  const head = '<div class="peek-h"><div class="t"><div class="l">' + esc(pp.label) + (n.kind === "excerpt" ? " · 摘句" : "") + '</div><div class="ti">' + esc(pp.title) + "</div></div>" +
    '<button class="iconbtn" data-act="close-peek" aria-label="关闭">' + ic("x") + "</button></div>";
  const ids = n.kind === "paper" ? [n.id, ...S.nodes.filter((x) => x.kind === "excerpt" && x.paper === n.paper).map((x) => x.id)] : [n.id];
  const rel = relationsOf(ids);
  const facts = n.kind === "paper" ? S.nodes.filter((x) => x.kind === "paper" && x.id !== n.id).map((x) => citesBetween(n.paper, x.paper)).filter(Boolean) : [];
  let body;
  if (n.kind === "excerpt") {
    body = '<section class="peek-sec"><h4>' + ic("quote", "s12") + "作者原话</h4><blockquote class=\"author\">“" + esc(n.quote) + "”</blockquote></section>" +
      '<section class="peek-sec">' + (pageHtml(pp, n.page, n.bbox) || '<div class="meta-line">摘自摘要</div>') + "</section>";
  } else {
    const authors = pp.authors.slice(0, 3).join(", ") + (pp.authors.length > 3 ? " 等" : "");
    body = '<section class="peek-sec"><div class="meta-line">' + esc(authors) + "<br>" + esc(pp.venue || "") + " · " + esc(pp.year) + "</div></section>" +
      '<section class="peek-sec"><h4>' + ic("quote", "s12") + '摘要 · 作者原文<span style="flex:1"></span><span style="font-weight:400">选中一段可以摘到画布</span></h4><div class="abstract" id="abstract">' + esc(pp.abstract || "没有摘要") + "</div></section>" +
      (pp.pages ? '<section class="peek-sec"><h4>' + ic("book-open", "s12") + "原文</h4>" + pageHtml(pp, 0, null) + "</section>" : '<section class="peek-sec"><div class="meta-line">还没有全文。</div></section>');
  }
  return head + '<div class="peek-b">' + body +
    '<section class="peek-sec"><h4>' + ic("git-branch", "s12") + "画布上的连线</h4>" + (rel ? '<div class="rels">' + rel + "</div>" : '<div class="meta-line">还没有连线。</div>') + "</section>" +
    (facts.length ? '<section class="peek-sec"><h4>' + ic("link-2", "s12") + "引用事实</h4>" + facts.map((f) => '<div class="fact">' + esc(f) + "</div>").join("") + "</section>" : "") + "</div>";
}

/* ---------- 浮层 ---------- */
function menuAt(o, inner) {
  const x = Math.min(o.x, window.innerWidth - 300), y = Math.min(o.y, window.innerHeight - 60);
  return '<div class="scrim clear" data-act="close-overlay"></div><div class="menu" role="menu" style="left:' + x + "px;top:" + y + 'px">' + inner + "</div>";
}
function sheet(title, body) {
  return '<div class="scrim" data-act="close-overlay"><div class="sheet" role="dialog" aria-modal="true" aria-label="' + esc(title) + '" data-stop>' +
    '<div class="sheet-h"><h2>' + esc(title) + '</h2><button class="iconbtn" data-act="close-overlay" aria-label="关闭">' + ic("x") + '</button></div><div class="sheet-b">' + body + "</div></div></div>";
}
function legendLine(type) {
  const dash = { premise: "7 5", contrast: "2 5", related: "2 6" }[type] || "";
  const color = type === "rebut" ? "var(--warn)" : "var(--muted)";
  return '<svg viewBox="0 0 64 12"><path d="M2 6L54 6" stroke="' + color + '" stroke-width="1.5" fill="none"' + (dash ? ' stroke-dasharray="' + dash + '"' : "") + "/>" + (EDGE[type].dir ? '<path d="M62 6L52 1L52 11Z" fill="' + color + '"/>' : "") + "</svg>";
}
function renderOverlay() {
  const o = S.overlay;
  if (!o) return "";
  if (o.kind === "display") {
    const seg = (name, cur, opts) => '<div class="seg">' + opts.map(([v, l]) => '<button data-' + name + '="' + v + '" aria-pressed="' + (cur === v) + '">' + l + "</button>").join("") + "</div>";
    return menuAt(o, '<div class="mrow">深浅' + seg("theme", S.theme, [["light", "浅"], ["dark", "深"]]) + "</div>" +
      '<div class="mrow">连线上的理由' + seg("reasons", String(S.reasons), [["true", "显示"], ["false", "收起"]]) + "</div>");
  }
  if (o.kind === "check") {
    const c = checks();
    const list = { ungrounded: c.ungrounded, open: c.open, lonely: c.lonely }[o.which];
    const items = o.which === "rebuts"
      ? c.rebuts.map((e) => '<button class="mi" data-goto-edge="' + e.id + '">' + esc(nodeName(nodeById(e.from))) + " 反驳 " + esc(nodeName(nodeById(e.to))) + "</button>").join("")
      : list.map((n) => '<button class="mi" data-goto="' + n.id + '">' + esc(nodeName(n)) + "</button>").join("");
    const tip = { ungrounded: "顺着“支持、导致、前提、举例、相关”往回找，找不到任何论文或摘句", rebuts: "回应后在连线上点“已回应”", open: "回答后在卡片上点“已回答”", lonely: "还没有和任何卡片连起来" }[o.which];
    return menuAt(o, '<div class="mlab">' + tip + "</div>" + items);
  }
  if (o.kind === "change") {
    const n = nodeById(o.id);
    return sheet("什么会让我改主意", '<div class="note-box">写具体：出现什么证据，你会推翻这个结论。以后有符合这一条的新论文进入文库，会提醒你回来看。</div>' +
      '<textarea id="change-text" style="width:100%;min-height:80px;border:0;border-radius:8px;background:var(--user-soft);border-left:2px solid var(--user);padding:8px 10px;outline:none;line-height:1.5">' + esc(n.change || "") + "</textarea>" +
      '<div style="display:flex;justify-content:flex-end;gap:8px"><button class="btn ghost" data-act="close-overlay">取消</button><button class="btn primary" data-act="change-save">保存</button></div>');
  }
  if (o.kind === "help") {
    const keys = [["双击空白处", "写一个想法"], ["从卡片边上的圆点拖出", "连线；拖到空白处就新建一个想法"], ["拖空白处", "框选"], ["滚轮 / ⌘ + 滚轮", "平移 / 缩放"], ["空格 + 拖", "平移"],
      ["N · F · L", "想法 · 区域 · 连线"], ["1–7（选中连线时）", "改关系类型"], ["R", "只看推理链"], ["↵", "编辑想法 / 看论文"], ["⌫", "删除"], ["⌘Z · ⇧⌘Z", "撤销 · 重做"], ["⇧1 · ⇧0", "看全部 · 100%"], ["Tab", "在卡片间移动"]];
    return sheet("快捷键与图例", '<div class="help-grid">' + keys.map(([a, b]) => "<span>" + b + "</span><kbd>" + a + "</kbd>").join("") + "</div>" +
      '<div class="legend">' + EDGE_KEYS.map((k) => "<b>" + EDGE[k].label + "</b>" + legendLine(k)).join("") + "</div>" +
      '<div class="note-box"><b>这是演示。</b>' + esc(D.demo_note) + "改动只留在当前页面，刷新后恢复原样。</div>");
  }
  return "";
}

/* ---------- 渲染 ---------- */
function render() {
  document.documentElement.dataset.theme = S.theme;
  el.top.innerHTML = renderTop();
  el.stage.classList.toggle("shelf-off", !S.shelfOpen);
  const shelfFocus = document.activeElement?.id === "shelf-q";
  el.shelf.innerHTML = renderShelf();
  if (shelfFocus) { const q = document.getElementById("shelf-q"); q.focus(); q.setSelectionRange(q.value.length, q.value.length); }
  el.canvas.className = "canvas tool-" + S.tool + (spaceDown ? " panning" : "");
  renderWorld();
  el.floats.innerHTML = renderFloats();
  el.zoomPct = document.getElementById("zoom-pct");
  drawEdges();
  applyView();
  el.peek.className = "peek" + (S.peek ? " open" : "");
  if (S.peek) el.peek.innerHTML = renderPeek();
  el.overlay.innerHTML = renderOverlay();
  const auto = el.overlay.querySelector("#change-text");
  if (auto && document.activeElement !== auto) auto.focus();
}

/* ---------- 视图 ---------- */
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function toWorld(cx, cy) {
  const r = el.canvas.getBoundingClientRect();
  return { x: (cx - r.left - S.view.x) / S.view.k, y: (cy - r.top - S.view.y) / S.view.k };
}
function setView(view) { S = { ...S, view }; applyView(); }
function zoomAt(cx, cy, f) {
  const r = el.canvas.getBoundingClientRect();
  const px = cx - r.left, py = cy - r.top;
  const { x, y, k } = S.view;
  const k2 = clamp(k * f, 0.2, 2.5);
  setView({ k: k2, x: px - (px - x) * (k2 / k), y: py - (py - y) * (k2 / k) });
}
function zoomCenter(f) { const r = el.canvas.getBoundingClientRect(); zoomAt(r.left + r.width / 2, r.top + r.height / 2, f); }
function fit() {
  const b = bounds(S.nodes);
  const cw = el.canvas.clientWidth, ch = el.canvas.clientHeight;
  const k = clamp(Math.min((cw - 80) / b.w, (ch - 150) / b.h), 0.2, 1.1);
  setView({ k, x: (cw - b.w * k) / 2 - b.x * k, y: (ch - b.h * k) / 2 - b.y * k + 6 });
}
function centerOn(wx, wy, k = S.view.k) {
  const cw = el.canvas.clientWidth, ch = el.canvas.clientHeight;
  setView({ k, x: cw / 2 - wx * k, y: ch / 2 - wy * k });
}
function focusNode(id) {
  const n = nodeById(id);
  if (!n) return;
  S = { ...S, sel: [id], selEdge: null, overlay: null };
  render();
  const c = centerOf(rectOf(n));
  centerOn(c.x, c.y, Math.max(S.view.k, 0.8));
}
function viewCenter() { const r = el.canvas.getBoundingClientRect(); return toWorld(r.left + r.width / 2, r.top + r.height / 2); }

/* ---------- 编辑操作 ---------- */
function addNote(at, extra = {}) {
  const n = { id: newId("n"), kind: "note", tag: "idea", text: "", x: Math.round(at.x - 112), y: Math.round(at.y - 30), fresh: true, ...extra };
  commit((s) => ({ nodes: [...s.nodes, n], sel: [n.id], selEdge: null, editing: n.id, tool: "select" }));
  return n;
}
function addEdge(from, to, type = "related") {
  if (from === to || !nodeById(from) || !nodeById(to) || S.edges.some((e) => e.from === from && e.to === to)) return null;
  const e = { id: newId("e"), from, to, type };
  commit((s) => ({ edges: [...s.edges, e], selEdge: e.id, sel: [] }));
  return e;
}
function patchNode(id, patch) { commit((s) => ({ nodes: s.nodes.map((n) => n.id === id ? { ...n, ...patch } : n) })); }
function patchEdge(id, patch) { commit((s) => ({ edges: s.edges.map((e) => e.id === id ? { ...e, ...patch } : e) })); }
function deleteSelection() {
  if (S.selEdge) { const id = S.selEdge; commit((s) => ({ edges: s.edges.filter((e) => e.id !== id), selEdge: null })); return; }
  if (!S.sel.length) return;
  const gone = new Set(S.sel);
  commit((s) => ({ nodes: s.nodes.filter((n) => !gone.has(n.id)), edges: s.edges.filter((e) => !gone.has(e.from) && !gone.has(e.to)), sel: [], peek: gone.has(s.peek) ? null : s.peek, chain: false }));
}
function finishEdit(target) {
  const id = S.editing;
  if (!id) return;
  const n = nodeById(id);
  const text = target ? target.innerText.replace(/\n+$/, "").trim() : "";
  S = { ...S, editing: null };
  if (!n) { render(); return; }
  if (n.kind === "frame") { if (text && text !== n.name) patchNode(id, { name: text }); else render(); return; }
  if (!text && n.fresh) { S = { ...S, nodes: S.nodes.filter((x) => x.id !== id), edges: S.edges.filter((e) => e.from !== id && e.to !== id), sel: [] }; UNDO.pop(); render(); return; }
  if (text !== n.text || n.fresh) patchNode(id, { text, fresh: undefined }); else render();
}
function wrapFrame() {
  const b = bounds(S.sel.map(nodeById));
  const f = { id: newId("f"), kind: "frame", name: "新区域", x: Math.round(b.x - 30), y: Math.round(b.y - 26), w: Math.round(b.w + 60), h: Math.round(b.h + 56) };
  commit((s) => ({ nodes: [f, ...s.nodes], sel: [f.id], editing: f.id }));
}
function inside(frame, n) { const c = centerOf(rectOf(n)); return c.x > frame.x && c.x < frame.x + frame.w && c.y > frame.y && c.y < frame.y + frame.h; }
function addPaper(pid, at) {
  if (S.nodes.some((n) => n.kind === "paper" && n.paper === pid)) { focusNode(S.nodes.find((n) => n.kind === "paper" && n.paper === pid).id); return; }
  const n = { id: newId("p"), kind: "paper", paper: pid, x: Math.round(at.x - 116), y: Math.round(at.y - 40) };
  commit((s) => ({ nodes: [...s.nodes, n], sel: [n.id], selEdge: null }));
}
function addExcerpt(pid, quote) {
  const host = S.nodes.find((n) => n.kind === "paper" && n.paper === pid);
  const at = host ? { x: rectOf(host).x + 270, y: rectOf(host).y + 20 * (1 + S.nodes.filter((n) => n.kind === "excerpt" && n.paper === pid).length) } : viewCenter();
  const n = { id: newId("x"), kind: "excerpt", paper: pid, quote, page: null, x: Math.round(at.x), y: Math.round(at.y) };
  commit((s) => ({ nodes: [...s.nodes, n], sel: [n.id] }));
  toast("摘到画布了，来源：" + PAPER[pid].label + " · 摘要");
}

/* ---------- 指针 ---------- */
const touches = new Map();
let lastDown = { key: "", t: 0, x: 0, y: 0 };
let pendingDouble = null;
function onDoubleClick() {
  const d = pendingDouble;
  pendingDouble = null;
  if (!d) return;
  if (d.key === "canvas") addNote(d.at);
  else if (nodeById(d.key)) openNode(d.key, d.onFrameName);
}
function isDouble(key, e) {
  const now = performance.now();
  const hit = lastDown.key === key && now - lastDown.t < 380 && Math.hypot(e.clientX - lastDown.x, e.clientY - lastDown.y) < 6;
  lastDown = hit ? { key: "", t: 0, x: 0, y: 0 } : { key, t: now, x: e.clientX, y: e.clientY };
  return hit;
}
function onPointerDown(e) {
  if (e.target.closest(".float, .selbar, #selbar")) return;
  if (S.editing && e.target.closest('[contenteditable="true"]')) return;
  if (e.target.closest(".n-src")) return;
  if (e.pointerType === "touch") touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (touches.size === 2) { const [a, b] = [...touches.values()]; drag = { kind: "pinch", d: Math.hypot(a.x - b.x, a.y - b.y), k: S.view.k }; return; }
  const w = toWorld(e.clientX, e.clientY);
  const nodeEl = e.target.closest(".node") || (e.target.closest(".f-name") && e.target.closest(".frame"));
  el.canvas.setPointerCapture(e.pointerId);
  if (S.connectFrom && nodeEl) { const from = S.connectFrom; S = { ...S, connectFrom: null }; addEdge(from, nodeEl.dataset.id); return; }
  if (e.target.closest("[data-handle]")) {
    if (S.editing) document.activeElement?.blur();
    if (nodeById(nodeEl.dataset.id)) drag = { kind: "connect", from: nodeEl.dataset.id, to: w };
    return;
  }
  if (e.target.closest("[data-resize]")) { const f = nodeById(e.target.closest("[data-resize]").dataset.resize); drag = { kind: "resize", id: f.id, start: w, w0: f.w, h0: f.h, before: snapshot() }; return; }
  const edgeEl = e.target.closest("[data-edge]");
  if (edgeEl) { set({ selEdge: edgeEl.dataset.edge, sel: [], chain: false }); return; }
  if (nodeEl) {
    const id = nodeEl.dataset.id;
    if (isDouble(id, e)) { e.preventDefault(); pendingDouble = { key: id, onFrameName: Boolean(e.target.closest(".f-name")) }; return; }
    let sel = S.sel;
    if (e.shiftKey) sel = sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id];
    else if (!sel.includes(id)) sel = [id];
    if (S.editing) document.activeElement?.blur();
    if (!nodeById(id)) return;
    sel = sel.filter((x) => nodeById(x));
    S = { ...S, sel, selEdge: null, chain: sel.length === 1 && S.chain && sel[0] === S.sel[0] };
    const moving = new Set(sel);
    for (const id2 of sel) { const n = nodeById(id2); if (n?.kind === "frame") for (const m of S.nodes) if (m.kind !== "frame" && inside(n, m)) moving.add(m.id); }
    const orig = {};
    for (const id2 of moving) { const n = nodeById(id2); orig[id2] = { x: n.x, y: n.y }; }
    drag = { kind: "move", start: w, orig, before: snapshot(), moved: false };
    render();
    return;
  }
  if (S.editing) document.activeElement?.blur();
  if (S.tool === "select" && !spaceDown && e.button === 0 && e.pointerType !== "touch" && isDouble("canvas", e)) { e.preventDefault(); pendingDouble = { key: "canvas", at: w }; return; }
  if (S.tool === "hand" || spaceDown || e.button === 1 || e.pointerType === "touch") { drag = { kind: "pan", sx: e.clientX, sy: e.clientY, vx: S.view.x, vy: S.view.y }; el.canvas.classList.add("panning", "down"); return; }
  if (S.tool === "frame") { drag = { kind: "frame", start: w, to: w }; return; }
  drag = { kind: "marquee", start: w, to: w, base: e.shiftKey ? S.sel : [] };
  if (!e.shiftKey && (S.sel.length || S.selEdge)) set({ sel: [], selEdge: null, chain: false });
}

function onPointerMove(e) {
  if (!drag) return;
  if (e.pointerType === "touch") touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
  const w = toWorld(e.clientX, e.clientY);
  if (drag.kind === "pinch" && touches.size === 2) { const [a, b] = [...touches.values()]; zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, (Math.hypot(a.x - b.x, a.y - b.y) / drag.d) * drag.k / S.view.k); return; }
  if (drag.kind === "pan") { setView({ ...S.view, x: drag.vx + e.clientX - drag.sx, y: drag.vy + e.clientY - drag.sy }); return; }
  if (drag.kind === "move") {
    const dx = w.x - drag.start.x, dy = w.y - drag.start.y;
    if (Math.abs(dx) + Math.abs(dy) > 2) drag.moved = true;
    if (!drag.moved) return;
    for (const [id, o] of Object.entries(drag.orig)) {
      POS[id] = { x: Math.round(o.x + dx), y: Math.round(o.y + dy) };
      const node = el.world.querySelector('[data-id="' + id + '"]');
      if (node) { node.style.left = POS[id].x + "px"; node.style.top = POS[id].y + "px"; }
    }
    document.getElementById("selbar").innerHTML = "";
    drawEdges(); renderMinimap();
    return;
  }
  if (drag.kind === "connect") {
    drag.to = w;
    el.world.querySelectorAll(".node.drop").forEach((n) => n.classList.remove("drop"));
    const over = document.elementFromPoint(e.clientX, e.clientY)?.closest(".node");
    if (over && over.dataset.id !== drag.from) over.classList.add("drop");
    drawEdges();
    return;
  }
  if (drag.kind === "resize") {
    const node = el.world.querySelector('[data-id="' + drag.id + '"]');
    drag.w = Math.max(160, Math.round(drag.w0 + w.x - drag.start.x)); drag.h = Math.max(100, Math.round(drag.h0 + w.y - drag.start.y));
    node.style.width = drag.w + "px"; node.style.height = drag.h + "px";
    return;
  }
  if (drag.kind === "marquee" || drag.kind === "frame") {
    drag.to = w;
    let box = el.world.querySelector(".marquee, .ghost-frame");
    if (!box) { box = document.createElement("div"); box.className = drag.kind === "marquee" ? "marquee" : "ghost-frame"; el.world.appendChild(box); }
    const x = Math.min(drag.start.x, w.x), y = Math.min(drag.start.y, w.y);
    Object.assign(box.style, { left: x + "px", top: y + "px", width: Math.abs(w.x - drag.start.x) + "px", height: Math.abs(w.y - drag.start.y) + "px" });
  }
}

function onPointerUp(e) {
  touches.delete(e.pointerId);
  const d = drag;
  drag = null;
  el.canvas.classList.remove("down");
  if (!spaceDown) el.canvas.classList.remove("panning");
  if (!d) return;
  if (d.kind === "move") {
    if (d.moved) { const moved = POS; POS = {}; UNDO.push(d.before); REDO.length = 0; S = { ...S, nodes: S.nodes.map((n) => moved[n.id] ? { ...n, ...moved[n.id] } : n) }; }
    render();
    return;
  }
  if (d.kind === "connect") {
    const over = document.elementFromPoint(e.clientX, e.clientY)?.closest(".node");
    if (over && over.dataset.id !== d.from) { addEdge(d.from, over.dataset.id); return; }
    const r = rectOf(nodeById(d.from));
    const c = centerOf(r);
    if (Math.hypot(d.to.x - c.x, d.to.y - c.y) > Math.max(r.w, r.h) / 2 + 30) {
      const before = snapshot();
      const n = { id: newId("n"), kind: "note", tag: "idea", text: "", x: Math.round(d.to.x - 112), y: Math.round(d.to.y - 20), fresh: true };
      const edge = { id: newId("e"), from: d.from, to: n.id, type: "related" };
      commit((s) => ({ nodes: [...s.nodes, n], edges: [...s.edges, edge], sel: [n.id], selEdge: null, editing: n.id }), before);
      return;
    }
    drawEdges();
    return;
  }
  if (d.kind === "resize") { if (d.w) commit((s) => ({ nodes: s.nodes.map((n) => n.id === d.id ? { ...n, w: d.w, h: d.h } : n) }), d.before); return; }
  if (d.kind === "marquee" || d.kind === "frame") {
    el.world.querySelector(".marquee, .ghost-frame")?.remove();
    const x0 = Math.min(d.start.x, d.to.x), y0 = Math.min(d.start.y, d.to.y), x1 = Math.max(d.start.x, d.to.x), y1 = Math.max(d.start.y, d.to.y);
    if (d.kind === "frame") {
      if (x1 - x0 > 60 && y1 - y0 > 40) {
        const f = { id: newId("f"), kind: "frame", name: "新区域", x: Math.round(x0), y: Math.round(y0), w: Math.round(x1 - x0), h: Math.round(y1 - y0) };
        commit((s) => ({ nodes: [f, ...s.nodes], sel: [f.id], editing: f.id, tool: "select" }));
      }
      return;
    }
    if (x1 - x0 < 4 && y1 - y0 < 4) return;
    const hit = S.nodes.filter((n) => {
      const r = rectOf(n);
      return n.kind === "frame" ? r.x >= x0 && r.y >= y0 && r.x + r.w <= x1 && r.y + r.h <= y1 : r.x < x1 && r.x + r.w > x0 && r.y < y1 && r.y + r.h > y0;
    }).map((n) => n.id);
    set({ sel: [...new Set([...d.base, ...hit])], selEdge: null });
  }
}

function onWheel(e) {
  if (!e.target.closest(".canvas") || e.target.closest(".float, #selbar")) return;
  e.preventDefault();
  if (e.ctrlKey || e.metaKey) zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * 0.01));
  else setView({ ...S.view, x: S.view.x - e.deltaX, y: S.view.y - e.deltaY });
}

function openNode(id, onFrameName) {
  const n = nodeById(id);
  drag = null;
  if (n.kind === "frame") { if (onFrameName) set({ editing: id, sel: [id] }); return; }
  if (n.kind === "note") set({ editing: id, sel: [id] });
  else set({ peek: id, sel: [id] });
}

/* ---------- 点击 ---------- */
const DEMO_MSG = { back: "会回到课题页；画布已保存", "open-original": "演示：会在领读器打开原文这一页，返回时回到画布" };
function onClick(e) {
  const t = e.target.closest("[data-act],[data-tool],[data-tag],[data-etype],[data-check],[data-goto],[data-goto-edge],[data-shelf-add],[data-shelf],[data-src],[data-theme],[data-reasons]");
  if (!t) return;
  const d = t.dataset;
  if (d.act === "close-overlay") { if (t.classList.contains("scrim") && e.target.closest("[data-stop]")) return; set({ overlay: null }); return; }
  if (d.tool) { set({ tool: d.tool }); return; }
  if (d.tag) { const id = S.sel[0]; patchNode(id, { tag: d.tag, ...(d.tag === "conclusion" && !nodeById(id).date ? { date: TODAY } : {}) }); return; }
  if (d.etype) { patchEdge(S.selEdge, { type: d.etype }); return; }
  if (d.check) { const r = t.getBoundingClientRect(); set({ overlay: { kind: "check", which: d.check, x: r.left, y: r.bottom + 6 } }); return; }
  if (d.goto) { S = { ...S, peek: S.peek && nodeById(S.peek) ? S.peek : null }; focusNode(d.goto); return; }
  if (d.gotoEdge) { const ed = S.edges.find((x) => x.id === d.gotoEdge); S = { ...S, overlay: null, selEdge: ed.id, sel: [] }; render(); const m = edgeGeom(ed).mid; centerOn(m.x, m.y, Math.max(S.view.k, 0.8)); return; }
  if (d.shelfAdd) { addPaper(d.shelfAdd, viewCenter()); return; }
  if (d.shelf && t.classList.contains("on")) { focusNode(S.nodes.find((n) => n.kind === "paper" && n.paper === d.shelf).id); return; }
  if (d.src) { set({ peek: d.src, sel: [d.src] }); return; }
  if (d.theme) { set({ theme: d.theme }); return; }
  if (d.reasons) { set({ reasons: d.reasons === "true" }); return; }
  const act = d.act;
  if (act === "shelf") return set({ shelfOpen: !S.shelfOpen });
  if (act === "undo") return undo();
  if (act === "redo") return redoAct();
  if (act === "display") { const r = t.getBoundingClientRect(); return set({ overlay: { kind: "display", x: r.right - 260, y: r.bottom + 6 } }); }
  if (act === "help") return set({ overlay: { kind: "help" } });
  if (act === "hide-hint") return set({ hint: false });
  if (act === "new-note") return addNote(viewCenter());
  if (act === "connect") { set({ connectFrom: S.sel[0] }); toast("点另一张卡片，连到它"); return; }
  if (act === "chain") return set({ chain: !S.chain });
  if (act === "zoom-in") return zoomCenter(1.25);
  if (act === "zoom-out") return zoomCenter(0.8);
  if (act === "zoom-100") return zoomCenter(1 / S.view.k);
  if (act === "fit") return fit();
  if (act === "flip") { const ed = S.edges.find((x) => x.id === S.selEdge); return patchEdge(ed.id, { from: ed.to, to: ed.from }); }
  if (act === "answered") { const ed = S.edges.find((x) => x.id === S.selEdge); return patchEdge(ed.id, { answered: !ed.answered }); }
  if (act === "resolve") { const n = nodeById(S.sel[0]); return patchNode(n.id, { resolved: !n.resolved }); }
  if (act === "change") return set({ overlay: { kind: "change", id: S.sel[0] } });
  if (act === "change-save") { const v = document.getElementById("change-text").value.trim(); const id = S.overlay.id; S = { ...S, overlay: null }; return patchNode(id, { change: v }); }
  if (act === "edit") return set({ editing: S.sel[0] });
  if (act === "rename") return set({ editing: S.sel[0] });
  if (act === "peek") return set({ peek: S.sel[0] });
  if (act === "close-peek") return set({ peek: null });
  if (act === "delete") return deleteSelection();
  if (act === "wrap-frame") return wrapFrame();
  if (act === "cut") { const text = pendingCut; const pid = paperOfNode(nodeById(S.peek)).id; hideCut(); getSelection().removeAllRanges(); if (text) addExcerpt(pid, text); return; }
  if (DEMO_MSG[act]) toast(DEMO_MSG[act]);
}

function undo() { if (!UNDO.length) return; REDO.push(snapshot()); restore(UNDO.pop()); }
function redoAct() { if (!REDO.length) return; UNDO.push(snapshot()); restore(REDO.pop()); }

/* ---------- 键盘 ---------- */
function readingOrder() { return S.nodes.filter((n) => n.kind !== "frame").sort((a, b) => (a.y - b.y) || (a.x - b.x)); }
function onKey(e) {
  const typing = e.target.closest("input, textarea, [contenteditable='true']");
  if (typing) {
    if (e.key === "Escape" || (e.key === "Enter" && !e.shiftKey && e.target.matches("[contenteditable='true'], #reason"))) { e.preventDefault(); e.target.blur(); }
    return;
  }
  const meta = e.metaKey || e.ctrlKey;
  if (e.key === " ") { e.preventDefault(); if (!spaceDown) { spaceDown = true; el.canvas.classList.add("panning"); } return; }
  if (meta && e.key.toLowerCase() === "z") { e.preventDefault(); return e.shiftKey ? redoAct() : undo(); }
  if (meta && e.key.toLowerCase() === "a") { e.preventDefault(); return set({ sel: S.nodes.filter((n) => n.kind !== "frame").map((n) => n.id), selEdge: null }); }
  if (meta) return;
  if (e.key === "Escape") {
    if (S.overlay) return set({ overlay: null });
    if (S.connectFrom) return set({ connectFrom: null });
    if (S.peek) return set({ peek: null });
    if (S.chain) return set({ chain: false });
    if (S.tool !== "select") return set({ tool: "select" });
    return set({ sel: [], selEdge: null });
  }
  if (S.overlay) return;
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); return deleteSelection(); }
  if (e.key === "Tab") {
    e.preventDefault();
    const order = readingOrder();
    const i = order.findIndex((n) => n.id === S.sel[0]);
    const next = order[(i + (e.shiftKey ? -1 : 1) + order.length) % order.length];
    focusNode(next.id);
    el.world.querySelector('[data-id="' + next.id + '"]')?.focus({ preventScroll: true });
    return;
  }
  if (e.key === "Enter" && S.sel.length === 1) { e.preventDefault(); const n = nodeById(S.sel[0]); return n.kind === "note" || n.kind === "frame" ? set({ editing: n.id }) : set({ peek: n.id }); }
  if (e.key.startsWith("Arrow") && S.sel.length) {
    e.preventDefault();
    const step = e.shiftKey ? 40 : 8;
    const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
    const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
    const ids = new Set(S.sel);
    return commit((s) => ({ nodes: s.nodes.map((n) => ids.has(n.id) ? { ...n, x: n.x + dx, y: n.y + dy } : n) }));
  }
  if (S.selEdge && /^[1-7]$/.test(e.key)) return patchEdge(S.selEdge, { type: EDGE_KEYS[Number(e.key) - 1] });
  if (e.shiftKey && e.code === "Digit1") return fit();
  if (e.shiftKey && e.code === "Digit0") return zoomCenter(1 / S.view.k);
  const k = e.key.toLowerCase();
  if (k === "n") { e.preventDefault(); return addNote(viewCenter()); }
  if (k === "v") return set({ tool: "select" });
  if (k === "h") return set({ tool: "hand" });
  if (k === "f") return set({ tool: "frame" });
  if (k === "l" && S.sel.length === 1) { set({ connectFrom: S.sel[0] }); return toast("点另一张卡片，连到它"); }
  if (k === "r" && S.sel.length === 1) return set({ chain: !S.chain });
  if (k === "=" || k === "+") return zoomCenter(1.25);
  if (k === "-") return zoomCenter(0.8);
  if (e.key === "?") return set({ overlay: { kind: "help" } });
}
function onKeyUp(e) { if (e.key === " ") { spaceDown = false; if (!drag) el.canvas.classList.remove("panning"); } }

function onFocusOut(e) {
  const t = e.target;
  if (t.dataset?.edit === "question") { S = { ...S, question: t.textContent.trim() || D.question }; return; }
  if (t.matches?.("[data-text], [data-frame-name]") && S.editing) { finishEdit(t); return; }
  if (t.id === "reason" && S.selEdge) { const v = t.value.trim(); const ed = S.edges.find((x) => x.id === S.selEdge); if (ed && v !== (ed.reason || "")) patchEdge(ed.id, { reason: v || undefined }); }
}
function onInput(e) { if (e.target.id === "shelf-q") set({ query: e.target.value }); }

/* ---------- 论文架拖放、摘句 ---------- */
function onDragStart(e) { const it = e.target.closest("[data-shelf]"); if (it) { e.dataTransfer.setData("text/x-paper", it.dataset.shelf); e.dataTransfer.effectAllowed = "copy"; } }
function onDragOver(e) { if (e.target.closest(".canvas") && e.dataTransfer.types.includes("text/x-paper")) e.preventDefault(); }
function onDrop(e) { const pid = e.dataTransfer.getData("text/x-paper"); if (pid && e.target.closest(".canvas")) { e.preventDefault(); addPaper(pid, toWorld(e.clientX, e.clientY)); } }

let pendingCut = "";
function hideCut() { pendingCut = ""; document.getElementById("cutbar")?.remove(); }
function onMouseUp(e) {
  if (!e.target.closest("#abstract")) { if (!e.target.closest("#cutbar")) hideCut(); return; }
  const s = getSelection();
  if (!s.toString().trim()) { hideCut(); return; }
  const r = s.getRangeAt(0).getBoundingClientRect();
  hideCut();
  pendingCut = s.toString().replace(/\s+/g, " ").trim();
  const bar = document.createElement("div");
  bar.id = "cutbar"; bar.className = "selbar cutbar";
  bar.style.left = r.left + r.width / 2 + "px"; bar.style.top = r.top + "px";
  bar.innerHTML = '<button class="b" data-act="cut">' + ic("scissors", "s14") + "摘到画布</button>";
  bar.addEventListener("mousedown", (ev) => ev.preventDefault());
  document.body.appendChild(bar);
}

function onMinimap(e) {
  const mm = e.target.closest("#minimap");
  if (!mm) return;
  const [x0, y0, w, h] = mm.dataset.box.split(",").map(Number);
  const r = mm.getBoundingClientRect();
  const s = Math.min(r.width / w, r.height / h);
  const ox = (r.width - w * s) / 2, oy = (r.height - h * s) / 2;
  centerOn(x0 + (e.clientX - r.left - ox) / s, y0 + (e.clientY - r.top - oy) / s);
}

function init() {
  document.body.innerHTML = '<div class="app"><header class="top" id="top"></header><div class="stage" id="stage"><aside class="shelf" id="shelf" aria-label="论文架"></aside>' +
    '<main class="canvas" id="canvas" aria-label="画布"><div class="world" id="world"></div><div id="floats"></div></main>' +
    '<aside class="peek" id="peek" aria-label="速览"></aside></div></div><div id="overlay"></div><div class="toast" id="toast" role="status" hidden></div>';
  Object.assign(el, { top: document.getElementById("top"), stage: document.getElementById("stage"), shelf: document.getElementById("shelf"), canvas: document.getElementById("canvas"), world: document.getElementById("world"), floats: document.getElementById("floats"), peek: document.getElementById("peek"), overlay: document.getElementById("overlay") });
  const q = new URLSearchParams(location.search);
  if (q.get("theme")) S = { ...S, theme: q.get("theme") };
  if (q.get("sel")) S = { ...S, sel: [q.get("sel")] };
  if (q.get("chain")) S = { ...S, chain: true };
  if (q.get("peek")) S = { ...S, peek: q.get("peek") };
  if (q.get("shelf") === "0") S = { ...S, shelfOpen: false };
  render();
  fit();
  el.canvas.addEventListener("pointerdown", onPointerDown);
  el.canvas.addEventListener("dblclick", onDoubleClick);
  el.canvas.addEventListener("mousedown", (e) => { if (!e.target.closest('[contenteditable="true"], input, textarea')) e.preventDefault(); });
  el.canvas.addEventListener("pointermove", onPointerMove);
  el.canvas.addEventListener("pointerup", onPointerUp);
  el.canvas.addEventListener("pointercancel", onPointerUp);
  el.canvas.addEventListener("wheel", onWheel, { passive: false });
  el.canvas.addEventListener("click", onMinimap);
  document.addEventListener("click", onClick);
  document.addEventListener("keydown", onKey);
  document.addEventListener("keyup", onKeyUp);
  document.addEventListener("focusout", onFocusOut);
  document.addEventListener("input", onInput);
  document.addEventListener("dragstart", onDragStart);
  document.addEventListener("dragover", onDragOver);
  document.addEventListener("drop", onDrop);
  document.addEventListener("mouseup", onMouseUp);
  window.addEventListener("resize", () => applyView());
}
init();
})();
