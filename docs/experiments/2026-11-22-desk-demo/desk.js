(() => {
"use strict";
const { desk: D, icons: ICONS } = window.DESK_DATA;
const TODAY = "2026-11-22";
const TIER = { must_read: "必读", digest: "周报", drop: "不推送", need_fulltext: "需全文" };
const VERDICT = {
  yes: { icon: "check", label: "是" }, partial: { icon: "circle-dashed", label: "初步" },
  no: { icon: "x", label: "否" }, unknown: { icon: "minus", label: "未说明" }, na: { icon: "circle-slash", label: "不适用" },
};
const VERDICT_ORDER = ["yes", "partial", "unknown", "no", "na"];
const CLAIM_TYPE = {
  finding: { icon: "lightbulb", label: "发现" }, question: { icon: "circle-help", label: "疑问" },
  gap: { icon: "circle-dashed", label: "空白" }, hypothesis: { icon: "flask-conical", label: "假设" },
};
const EXTRA_FIELDS = [
  { field: "method", label: "方法" }, { field: "datasets", label: "数据" }, { field: "results", label: "关键结果" },
  { field: "metrics", label: "指标" }, { field: "limitations", label: "不足" }, { field: "prior_gap", label: "前人不足" },
  { field: "innovation", label: "创新" },
];
const CONF = { low: 1, mid: 2, high: 3 };
const CONF_LABEL = { low: "低", mid: "中", high: "高" };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const ic = (name, cls = "") => '<svg class="i ' + cls + '" viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[name] || "") + "</svg>";
const byId = Object.fromEntries(D.papers.map((p) => [p.id, p]));
const fmtDate = (iso) => { const [, m, d] = iso.split("-"); return Number(m) + " 月 " + Number(d) + " 日"; };
const shortDate = (iso) => { const [, m, d] = iso.split("-"); return Number(m) + "/" + Number(d); };
const narrow = () => window.matchMedia("(max-width: 640px)").matches;

let S = {
  view: "matrix",
  rows: D.papers.map((p) => ({ id: p.id, pile: p.pile })),
  piles: D.piles.map((p) => ({ ...p })),
  axes: D.axes.map((a) => ({ ...a, cells: { ...(a.cells || {}) } })),
  hidden: [],
  pilotDone: {},
  filling: [],
  focus: null,
  peek: null,
  selected: [],
  pin: null,
  collapsed: [],
  density: "cozy",
  theme: "light",
  claims: D.claims.map((c) => ({ ...c, evidence: [...c.evidence] })),
  decision: { ...D.decision },
  history: [...D.history],
  overrides: {},
  flagged: [],
  overlay: null,
  composer: false,
  query: "",
  thinkOpen: false,
  done: [],
  feedAdded: [],
  sort: null,
  filter: null,
};
const set = (patch) => { S = { ...S, ...(typeof patch === "function" ? patch(S) : patch) }; render(); };

let toastTimer = 0;
function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text; el.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
}

/* ---------- 数据投影：纯函数 ---------- */
const extItems = (p, field) => {
  const v = p.extraction?.[field];
  if (v == null) return [];
  if (typeof v === "string") return [{ text: v, quote: null, page: null, verified: false, model: true }];
  return Array.isArray(v) ? v : [v];
};
const axisById = (id) => S.axes.find((a) => a.id === id);
const visibleAxes = () => S.axes.filter((a) => !S.hidden.includes(a.id));
const hasExtraction = (pid) => Boolean(byId[pid]?.extraction);
const pilotPending = (axis, pid) => axis.pilot && !S.pilotDone[axis.id] && !axis.pilot.includes(pid);
const cellOf = (axis, pid) => axis.cells?.[pid] || null;
const overrideKey = (pid, axisId) => pid + "|" + axisId;

function cellSummary(axis, pid) {
  const p = byId[pid];
  if (axis.kind === "extraction") {
    const it = extItems(p, axis.field);
    return it.length ? it.map((x) => x.text).join("；") : "提取结果没有这一项";
  }
  if (axis.kind === "question") {
    const c = cellOf(axis, pid);
    if (!c || pilotPending(axis, pid)) return "还没填";
    return (c.verdict ? VERDICT[c.verdict].label + "：" : "") + c.text;
  }
  if (axis.kind === "rubric") return p.score ? p.score.score + " 分 · " + TIER[p.score.tier] : "没有评分";
  if (axis.kind === "relations") return relations(pid).map((r) => (r.dir === "out" ? "引用 " : "被引 ") + byId[r.other]?.label).join("，") || "无";
  return "";
}

function relations(pid) {
  const onDesk = new Set(S.rows.map((r) => r.id));
  const out = [];
  for (const c of D.citations) {
    if (c.a === pid && onDesk.has(c.b)) out.push({ dir: "out", other: c.b, n: c.n });
    if (c.b === pid && onDesk.has(c.a)) out.push({ dir: "in", other: c.a, n: c.n });
  }
  return out;
}

function evidenceOf(axis, pid) {
  if (axis.kind === "extraction") return extItems(byId[pid], axis.field).filter((x) => x.quote);
  if (axis.kind === "question") return cellOf(axis, pid)?.evidence || [];
  return [];
}

function orderedRows(pileId) {
  let rows = S.rows.filter((r) => r.pile === pileId);
  const q = S.query.trim().toLowerCase();
  if (q) rows = rows.filter((r) => (byId[r.id].label + " " + byId[r.id].title).toLowerCase().includes(q));
  if (S.filter) {
    const ax = axisById(S.filter.axis);
    rows = rows.filter((r) => cellOf(ax, r.id)?.verdict === S.filter.value);
  }
  if (S.sort) {
    const ax = axisById(S.sort.axis);
    const key = (pid) => ax.kind === "rubric" ? -(byId[pid].score?.score ?? -1)
      : VERDICT_ORDER.indexOf(cellOf(ax, pid)?.verdict ?? "na");
    rows = [...rows].sort((a, b) => key(a.id) - key(b.id));
  }
  return rows;
}

function claimTargets(claim) {
  const cells = new Set();
  const rows = new Set();
  for (const ev of claim.evidence) {
    if (ev.paper) { cells.add(overrideKey(ev.paper, ev.axis)); rows.add(ev.paper); continue; }
    for (const r of S.rows) {
      if (!hasExtraction(r.id)) continue;
      cells.add(overrideKey(r.id, ev.axis)); rows.add(r.id);
    }
  }
  return { cells, rows };
}

function tally(claim) {
  const papers = new Set(claim.evidence.filter((e) => e.paper).map((e) => e.paper));
  const cols = claim.evidence.filter((e) => !e.paper).length;
  return { papers: papers.size, cols };
}

/* ---------- 顶栏 ---------- */
function renderTop() {
  const views = [["matrix", "table-2", "矩阵", "1"], ["piles", "kanban", "分堆", "2"], ["compare", "columns-2", "并排", "3"]];
  return '<button class="iconbtn" data-act="back" aria-label="返回课题">' + ic("arrow-left") + "</button>" +
    '<button class="iconbtn think-toggle" data-act="think" aria-label="论断与决策" aria-pressed="' + !thinkHidden() + '">' + ic("lightbulb") + "</button>" +
    '<div class="crumb"><span class="where"><b>' + esc(D.topic.name) + "</b> · 台面</span>" +
    '<div class="qtitle" contenteditable="true" spellcheck="false" role="textbox" aria-label="要决定的问题" data-edit="question">' + esc(S.question ?? D.question) + "</div>" +
    '<span class="goal" title="' + esc("目标 " + D.topic.goal.n + "：" + D.topic.goal.text) + '">' + ic("target", "s12") + "<span>目标 " + D.topic.goal.n + " · " + esc(D.topic.goal.text) + "</span></span></div>" +
    '<div class="seg" role="group" aria-label="视图">' + views.map(([v, i, l, k]) =>
      '<button data-view="' + v + '" aria-pressed="' + (S.view === v) + '" title="' + l + "（" + k + '）">' + ic(i, "s14") + '<span class="lbl">' + l + "</span></button>").join("") + "</div>" +
    '<button class="btn" data-act="add-paper">' + ic("plus", "s14") + '<span class="lbl">论文</span></button>' +
    '<button class="btn" data-act="add-axis">' + ic("plus", "s14") + '<span class="lbl">一列</span></button>' +
    '<button class="iconbtn" data-act="display" aria-label="显示">' + ic("sliders-horizontal") + "</button>" +
    '<button class="iconbtn" data-act="help" aria-label="快捷键与说明">' + ic("keyboard") + "</button>";
}
const thinkHidden = () => (window.matchMedia("(max-width: 980px)").matches ? !S.thinkOpen : S.thinkOff);

/* ---------- 思考栏 ---------- */
function renderThink() {
  return renderClaims() + renderDecision() + renderFeed();
}

function evChip(ev, claim) {
  if (!ev.paper) {
    const ax = axisById(ev.axis);
    return '<button class="evchip whole" data-ev-axis="' + ev.axis + '" data-claim="' + claim.id + '" title="整列都是依据">' + ic("layers", "s12") + "整列 · " + esc(ax?.label) + "</button>";
  }
  const p = byId[ev.paper];
  const ax = axisById(ev.axis);
  return '<button class="evchip" data-ev-paper="' + ev.paper + '" data-ev-axis2="' + ev.axis + '" data-ev-quote="' + esc(ev.quote || "") + '" title="' + esc(ax?.label) + '">' +
    "<span>" + esc(p.label) + "</span>" + (ev.page != null ? '<span class="pg">p.' + (ev.page + 1) + "</span>" : '<span class="pg">' + esc(ax?.label) + "</span>") + "</button>";
}

function renderClaims() {
  const cards = S.claims.map((c, idx) => {
    const t = CLAIM_TYPE[c.type];
    const ta = tally(c);
    const pinned = S.pin === c.id;
    const tallyText = c.evidence.length === 0 ? '<span class="tally none">还没有依据</span>'
      : '<span class="tally">' + (ta.papers ? ta.papers + " 篇" : "") + (ta.papers && ta.cols ? " · " : "") + (ta.cols ? ta.cols + " 整列" : "") + "</span>";
    return '<article class="card claim' + (pinned ? " on" : "") + '" data-claim-card="' + c.id + '">' +
      '<div class="claim-head"><span class="ctype">' + ic(t.icon, "s12") + t.label + " " + (idx + 1) + "</span>" +
      (c.goal ? '<span class="tag">' + ic("target", "s12") + "目标 " + D.topic.goal.n + "</span>" : "") +
      '<span class="sp"></span>' + tallyText +
      '<button class="iconbtn" style="width:24px;height:24px" data-pin="' + c.id + '" aria-pressed="' + pinned + '" title="在台面上看依据">' + ic("eye", "s14") + "</button></div>" +
      '<div class="claim-text">' + esc(c.text) + "</div>" +
      '<div class="chips">' + c.evidence.map((e) => evChip(e, c)).join("") + "</div></article>";
  }).join("");
  const composer = S.composer
    ? '<div class="card composer"><div class="pick" role="group" aria-label="类型">' +
      Object.entries(CLAIM_TYPE).map(([k, v]) => '<button data-ctype="' + k + '" aria-pressed="' + ((S.composerType || "finding") === k) + '">' + ic(v.icon, "s12") + v.label + "</button>").join("") +
      '</div><textarea id="claim-input" placeholder="写下你在台面上看到的……" aria-label="论断"></textarea>' +
      '<div class="hint">依据：在矩阵里点一格，按 C 放进这条论断。可以先不挂依据，会标出“还没有依据”。</div>' +
      '<div class="row"><span style="flex:1"></span><button class="btn small ghost" data-act="cancel-claim">取消</button><button class="btn small primary" data-act="save-claim">记下</button></div></div>'
    : '<button class="add-claim" data-act="new-claim">' + ic("plus", "s14") + "写一条论断<kbd style=\"margin-left:auto\">N</kbd></button>";
  return '<section aria-label="论断"><div class="sec-h">论断<span class="n">' + S.claims.length + '</span><span class="sp"></span></div>' + cards + '<div style="margin-top:8px">' + composer + "</div></section>";
}

function renderDecision() {
  const d = S.decision;
  const made = d.status === "made";
  const opts = d.options.map((pid) => {
    const pile = S.piles.find((p) => p.id === pid);
    const n = S.rows.filter((r) => r.pile === pid).length;
    return '<div class="opt' + (d.choice === pid ? " chosen" : "") + '"><span class="radio"></span>' + esc(pile?.name) + '<span class="cnt">' + n + " 篇</span></div>";
  }).join("");
  const conf = '<span class="conf" aria-label="把握' + CONF_LABEL[d.confidence] + '">' + [1, 2, 3].map((i) => "<i" + (i <= CONF[d.confidence] ? ' class="on"' : "") + "></i>").join("") + "</span>";
  const basis = d.basis.map((cid) => {
    const i = S.claims.findIndex((c) => c.id === cid);
    return i < 0 ? "" : '<button class="evchip" data-pin="' + cid + '">' + ic(CLAIM_TYPE[S.claims[i].type].icon, "s12") + "论断 " + (i + 1) + "</button>";
  }).join("");
  const tl = [
    ...(made ? [{ date: d.date, text: d.text, current: true }] : []),
    ...S.history,
  ].map((h) => '<div class="tl"><span class="d">' + shortDate(h.date) + "</span><span>" +
    (h.current ? esc(h.text) : "<s>" + esc(h.text) + "</s> " + esc(h.reason || "")) + "</span></div>").join("");
  return '<section aria-label="决策"><div class="sec-h">决策<span class="sp"></span>' +
    '<span class="dstate' + (made ? " made" : "") + '"><span class="dot"></span>' + (made ? "已定 · " + fmtDate(d.date) : "草稿，未定") + "</span></div>" +
    '<div class="card decision"><div class="opts">' + opts + "</div>" +
    '<div class="dfield"><b>我的选择与理由</b><div class="u">' + esc(d.text) + "</div></div>" +
    '<div class="dfield"><b>依据</b><div class="chips">' + basis + "</div></div>" +
    '<div class="dfield"><b>把握</b>' + conf + " " + CONF_LABEL[d.confidence] + "</div>" +
    '<div class="dfield"><b>什么会让我改主意</b><div class="u">' + esc(d.change_mind) + "</div></div>" +
    '<div class="dfield"><b>回看</b>' + fmtDate(d.revisit) + "，或出现上面的情况时提醒我</div>" +
    '<div style="display:flex;gap:6px"><button class="btn small primary" data-act="decide">' + ic("flag", "s14") + (made ? "改主意" : "定下来") + '</button>' +
    (made ? '<button class="btn small" data-act="suggest">据此调整课题</button>' : "") + "</div>" +
    (tl ? '<div class="timeline">' + tl + "</div>" : "") + "</div></section>";
}

function renderFeed() {
  const cands = D.candidates.filter((c) => !S.feedAdded.includes(c.id));
  const missing = S.rows.filter((r) => !hasExtraction(r.id)).length;
  const items = cands.map((c) =>
    '<div class="feed-item"><span class="ic">' + ic("radar", "s14") + '</span><div style="flex:1;min-width:0"><div class="t">' + esc(c.title) + "</div>" +
    '<div class="s">' + esc(c.why) + ' · <span class="tag">' + esc(c.signal) + '</span> <span class="tag">候选，未核实</span></div>' +
    '<div style="margin-top:6px"><button class="btn small" data-feed-add="' + c.id + '">放上台面</button></div></div></div>').join("") +
    (missing ? '<div class="feed-item"><span class="ic">' + ic("file-up", "s14") + '</span><div style="flex:1"><div class="t">' + missing + " 篇只有摘要</div>" +
      '<div class="s">补上全文后才能提取和作答</div><div style="margin-top:6px"><button class="btn small" data-act="fill-pdf">逐篇补 PDF</button></div></div></div>' : "") +
    '<div class="feed-item"><span class="ic">' + ic("history", "s14") + '</span><div><div class="t">' + fmtDate(S.decision.revisit) + " 回看这个决策</div>" +
    '<div class="s">到时首页和周报会提醒</div></div></div>';
  return '<section aria-label="台面动态"><div class="sec-h">台面动态<span class="sp"></span></div><div class="card feed">' + items + "</div></section>";
}

/* ---------- 工作区：工具条 ---------- */
function renderBar() {
  const n = S.rows.length;
  const pilotAxis = S.axes.find((a) => a.pilot && !S.pilotDone[a.id] && !S.hidden.includes(a.id));
  const rest = pilotAxis ? S.rows.filter((r) => hasExtraction(r.id) && pilotPending(pilotAxis, r.id)).length : 0;
  const pinned = S.claims.find((c) => c.id === S.pin);
  const pinIdx = S.claims.indexOf(pinned);
  let left = '<span class="count">' + n + " 篇 · " + S.piles.filter((p) => S.rows.some((r) => r.pile === p.id)).length + " 堆</span>";
  if (S.filter) left += '<span class="focus-banner">' + ic("sliders-horizontal", "s12") + "<span>只看“" + esc(axisById(S.filter.axis).short || axisById(S.filter.axis).label) + "” 为 " + VERDICT[S.filter.value].label + '</span><button class="iconbtn" style="width:20px;height:20px" data-act="clear-filter" aria-label="清除筛选">' + ic("x", "s12") + "</button></span>";
  if (pinned) left += '<span class="focus-banner">' + ic("eye", "s12") + "<span>正在看论断 " + (pinIdx + 1) + ' 的依据</span><button class="iconbtn" style="width:20px;height:20px" data-act="unpin" aria-label="退出">' + ic("x", "s12") + "</button></span>";
  if (pilotAxis && S.filling.length === 0) left += '<span class="focus-banner" style="background:var(--model-soft);color:var(--model)">' + ic("sparkles", "s12") + "<span>“" + esc(pilotAxis.short || pilotAxis.label) + "” 先试了 " + pilotAxis.pilot.length + " 篇 · 其余 " + rest + ' 篇约 $0.004</span><button class="btn small ghost" style="color:var(--model)" data-act="pilot-go" data-axis="' + pilotAxis.id + '">看过了，继续填</button></span>';
  if (S.filling.length) left += '<span class="focus-banner" style="background:var(--model-soft);color:var(--model)">' + ic("sparkles", "s12") + "<span>正在填 " + S.filling.length + " 格……</span></span>";
  return left + '<span class="sp"></span><label class="find">' + ic("search", "s14") + '<input id="find" placeholder="在台面上找论文" value="' + esc(S.query) + '" aria-label="在台面上找论文"></label>';
}

/* ---------- 矩阵 ---------- */
function srcIcon(axis) {
  if (axis.kind === "question") return '<span class="src model" title="你的问题，模型逐格作答并附原文">' + ic("sparkles", "s12") + "</span>";
  if (axis.kind === "rubric") return '<span class="src" title="评分准则，零费用">' + ic("gauge", "s12") + "</span>";
  if (axis.kind === "relations") return '<span class="src" title="引用事实，零费用">' + ic("link-2", "s12") + "</span>";
  return '<span class="src" title="提取结果，零费用">' + ic("file-text", "s12") + "</span>";
}

function cellFoot(axis, pid, cell) {
  const ev = evidenceOf(axis, pid);
  const unverified = ev.some((e) => e.verified === false) || cell?.unverified;
  const parts = [];
  if (axis.kind === "question") {
    parts.push(cell?.source === "infer"
      ? '<span class="inf" title="模型推断">' + ic("circle-help", "s12") + "</span>"
      : '<span class="m" title="模型概括">' + ic("sparkles", "s12") + "</span>");
  }
  if (ev.length) parts.push("<span>原文 " + ev.length + " 处" + (ev[0].page != null ? " · p." + (ev[0].page + 1) : "") + "</span>");
  else if (cell?.scope) parts.push("<span>" + esc(cell.scope) + "</span>");
  if (unverified) parts.push('<span class="unv">有未核验</span>');
  if (S.flagged.includes(overrideKey(pid, axis.id))) parts.push('<span class="unv">你标了有误</span>');
  return parts.length ? '<div class="cfoot">' + parts.join("") + "</div>" : "";
}

function cellBody(axis, pid) {
  const p = byId[pid];
  const ov = S.overrides[overrideKey(pid, axis.id)];
  if (ov) return '<div class="ctext" style="border-left:2px solid var(--user);padding-left:7px">' + esc(ov) + '</div><div class="cfoot"><span style="color:var(--user);display:inline-flex">' + ic("pen-line", "s12") + "</span><span>你改的</span></div>";
  if (axis.kind === "extraction") {
    const it = extItems(p, axis.field);
    if (!it.length) return '<span class="empty">提取结果没有这一项</span>';
    if (it.length === 1) return '<div class="ctext">' + esc(it[0].text) + "</div>" + cellFoot(axis, pid);
    const max = S.density === "compact" ? 2 : 3;
    return '<ul class="clist">' + it.slice(0, max).map((x) => "<li>" + esc(x.text) + "</li>").join("") + "</ul>" +
      (it.length > max ? '<div class="more">还有 ' + (it.length - max) + " 条</div>" : "") + cellFoot(axis, pid);
  }
  if (axis.kind === "question") {
    if (S.filling.includes(overrideKey(pid, axis.id))) return '<div class="skeleton"><i></i><i></i><i></i></div>';
    const c = cellOf(axis, pid);
    if (!c || pilotPending(axis, pid)) return '<div class="notrun">—<span class="act">' + (axis.pilot ? "等试填确认" : "填这一格") + "</span></div>";
    const v = c.verdict ? '<span class="verdict ' + c.verdict + '">' + ic(VERDICT[c.verdict].icon, "s12") + VERDICT[c.verdict].label + "</span>" : "";
    return v + '<div class="' + (c.verdict ? "vtext" : "ctext") + '">' + esc(c.text) + "</div>" + cellFoot(axis, pid, c);
  }
  if (axis.kind === "rubric") {
    if (!p.score) return '<span class="empty">没有评分</span>';
    return '<div class="score">' + p.score.score + "<small>/100</small></div><span class=\"tier\">" + TIER[p.score.tier] + (p.score.provisional ? " · 临时" : "") + "</span>";
  }
  if (axis.kind === "relations") {
    const rel = relations(pid);
    if (!rel.length) return '<span class="empty">台面内没有引用</span>';
    return '<div class="rel">' + rel.map((r) => '<span class="relitem" data-rel="' + r.other + '">' + ic(r.dir === "out" ? "arrow-right" : "arrow-left", "s12") +
      (r.dir === "out" ? "引用 " : "被 ") + "<b>" + esc(byId[r.other]?.label) + "</b>" + (r.dir === "in" ? " 引用" : "") + "</span>").join("") + "</div>";
  }
  return "";
}

function paperCell(pid) {
  const p = byId[pid];
  const venue = (p.venue || "").replace(/International Conference on|IEEE|Proceedings of/g, "").replace(/\s+/g, " ").trim();
  const checked = S.selected.includes(pid);
  return '<td class="paper"><div class="pcell">' +
    '<span class="grip" draggable="true" data-drag="' + pid + '" title="拖到别的堆">' + ic("grip-vertical", "s14") + "</span>" +
    '<input type="checkbox" class="sel" data-select="' + pid + '"' + (checked ? " checked" : "") + ' aria-label="选中 ' + esc(p.label) + '">' +
    '<div class="pmain"><div class="plabel">' + esc(p.label) + "</div>" +
    '<div class="ptitle" title="' + esc(p.title) + '">' + esc(p.title) + "</div>" +
    '<div class="pmeta"><span class="rs ' + (p.status || "") + '" title="' + (p.status === "reading" ? "在读" : "未读") + '"></span>' + esc(p.year) + " · " + esc(venue.slice(0, 34)) + "</div></div></div></td>";
}

function renderMatrix() {
  const axes = visibleAxes();
  const paperW = 268;
  const total = paperW + axes.reduce((s, a) => s + a.width, 0);
  const colgroup = '<colgroup><col style="width:' + paperW + 'px">' + axes.map((a) => '<col style="width:' + a.width + 'px">').join("") + "</colgroup>";
  const head = '<thead><tr><th scope="col"><div class="axis-h" style="cursor:default;padding-left:44px"><span class="lbl" style="color:var(--muted)">论文</span></div></th>' +
    axes.map((a) => {
      const pilot = a.pilot && !S.pilotDone[a.id] ? ' <span class="tag" style="background:var(--model-soft);color:var(--model)">试 ' + a.pilot.length + "</span>" : "";
      const sorted = S.sort?.axis === a.id ? ic("chevron-down", "s12") : "";
      return '<th scope="col" aria-sort="' + (S.sort?.axis === a.id ? "descending" : "none") + '"><button class="axis-h" data-axis-menu="' + a.id + '" title="' + esc(a.label) + '">' + srcIcon(a) + '<span class="lbl">' + esc(a.label) + "</span>" + pilot + sorted + '<span class="src">' + ic("chevron-down", "s12") + "</span></button></th>";
    }).join("") + "</tr></thead>";
  let body = "";
  let rowIndex = 1;
  for (const pile of S.piles) {
    const rows = orderedRows(pile.id);
    if (!rows.length && !S.dragging) continue;
    const collapsed = S.collapsed.includes(pile.id);
    body += '<tr class="pile" data-pile-row="' + pile.id + '"><td class="pile-cell" colspan="' + (axes.length + 1) + '">' +
      '<div class="pile-stick"><div class="pile-h' + (collapsed ? " collapsed" : "") + '"><button class="iconbtn" style="width:22px;height:22px" data-collapse="' + pile.id + '" aria-expanded="' + !collapsed + '" aria-label="收起或展开">' + '<span class="caret">' + ic("chevron-down", "s14") + "</span></button>" +
      '<span class="name" contenteditable="true" spellcheck="false" data-edit-pile="' + pile.id + '">' + esc(pile.name) + '</span><span class="n">' + rows.length + "</span></div>" +
      (pile.note && !collapsed ? '<div class="pile-note"><span class="badge b-user">' + ic("pen-line", "s12") + '你</span><span class="u">' + esc(pile.note) + "</span></div>" : "") + "</div></td></tr>";
    if (collapsed) continue;
    for (const r of rows) {
      rowIndex += 1;
      const pid = r.id;
      let cells;
      if (!hasExtraction(pid)) {
        const p = byId[pid];
        cells = '<td colspan="' + axes.length + '"><div class="nofull">' + ic("file-text", "s14") + '<span style="white-space:nowrap">没有全文，只读了摘要</span><span class="abs">' + esc(p.abstract || "") + '</span><button class="btn small" data-act="fill-pdf">补 PDF</button></div></td>';
      } else {
        cells = axes.map((a, ci) => {
          const k = overrideKey(pid, a.id);
          const isPeek = S.peek && S.peek.pid === pid && S.peek.axis === a.id;
          return '<td role="gridcell" data-cell="' + k + '"' + (isPeek ? ' class="peeking"' : "") + '><div class="cell" tabindex="' + (S.focus === k || (!S.focus && rowIndex === 2 && ci === 0) ? 0 : -1) + '" data-pid="' + pid + '" data-axis="' + a.id + '">' + cellBody(a, pid) + "</div></td>";
        }).join("");
      }
      body += '<tr class="prow" data-row="' + pid + '" aria-rowindex="' + rowIndex + '">' + paperCell(pid) + cells + "</tr>";
    }
  }
  return '<table class="grid" style="width:' + total + 'px" role="grid" aria-label="对照矩阵" aria-rowcount="' + (S.rows.length + 1) + '">' + colgroup + head + "<tbody>" + body + "</tbody></table>";
}

/* ---------- 窄屏卡片 ---------- */
function renderCards() {
  const axes = visibleAxes().filter((a) => a.kind !== "relations");
  let out = '<div class="cards">';
  for (const pile of S.piles) {
    const rows = orderedRows(pile.id);
    if (!rows.length) continue;
    out += '<div class="mcard-pile">' + esc(pile.name) + " · " + rows.length + "</div>";
    for (const r of rows) {
      const p = byId[r.id];
      out += '<div class="mcard" data-row="' + r.id + '"><div class="plabel">' + esc(p.label) + '</div><div class="ptitle">' + esc(p.title) + "</div>";
      if (!hasExtraction(r.id)) out += '<div class="empty" style="margin-top:8px">没有全文，只读了摘要</div>';
      else out += axes.map((a) => '<button class="ax" data-open-peek="' + r.id + "|" + a.id + '"><span class="k">' + esc(a.label) + '</span><span class="vtext" style="-webkit-line-clamp:2">' + esc(cellSummary(a, r.id)) + "</span></button>").join("");
      out += "</div>";
    }
  }
  return out + "</div>";
}

/* ---------- 分堆 ---------- */
function renderBoard() {
  const verdictAxes = S.axes.filter((a) => a.answer === "verdict" && !S.hidden.includes(a.id));
  const lanes = S.piles.map((pile) => {
    const rows = orderedRows(pile.id);
    const cards = rows.map((r) => {
      const p = byId[r.id];
      const m = extItems(p, "method")[0]?.text;
      const vs = verdictAxes.map((a) => {
        const c = cellOf(a, r.id);
        return c?.verdict ? '<span class="verdict ' + c.verdict + '" title="' + esc(a.label) + '">' + ic(VERDICT[c.verdict].icon, "s12") + esc(a.short || a.label) + " · " + VERDICT[c.verdict].label + "</span>" : "";
      }).join("");
      return '<div class="pcard" draggable="true" data-drag="' + r.id + '" data-row="' + r.id + '"><div class="plabel">' + esc(p.label) + '<span style="flex:1"></span><span class="pmeta">' + esc(p.year) + "</span></div>" +
        (m ? '<div class="m">' + esc(m) + "</div>" : '<div class="m empty">没有全文，只读了摘要</div>') + (vs ? '<div class="vs">' + vs + "</div>" : "") + "</div>";
    }).join("");
    return '<section class="lane" data-lane="' + pile.id + '"><div class="lane-h"><span contenteditable="true" spellcheck="false" data-edit-pile="' + pile.id + '">' + esc(pile.name) + '</span><span class="n">' + rows.length + "</span></div>" +
      (pile.note ? '<div class="lane-note">' + esc(pile.note) + "</div>" : "") + cards + "</section>";
  }).join("");
  return '<div class="board">' + lanes + '<button class="lane lane-new" style="width:200px" data-act="new-pile">' + ic("plus", "s14") + "新建一堆</button></div>";
}

/* ---------- 并排 ---------- */
function renderCompare() {
  if (S.selected.length < 2) {
    return '<div class="blank"><div><div class="ic">' + ic("columns-2", "s20") + "</div><h3>选 2–3 篇并排看</h3>" +
      "<p>在矩阵里勾选论文（或把光标放在一行上按 X），这里会按列逐项对齐，不一样的地方标出来。</p>" +
      '<button class="btn" data-view="matrix">回到矩阵</button></div></div>';
  }
  const ids = S.selected.slice(0, 3);
  const rank = { question: 0, extraction: 1, rubric: 2, relations: 3 };
  const axes = [...visibleAxes()].sort((a, b) => rank[a.kind] - rank[b.kind]);
  const rel = [];
  for (const a of ids) for (const b of ids) { const c = D.citations.find((x) => x.a === a && x.b === b); if (c) rel.push(byId[a].label + " 引用了 " + byId[b].label); }
  const rows = axes.map((a) => {
    const vals = ids.map((pid) => cellSummary(a, pid));
    const verdicts = ids.map((pid) => cellOf(a, pid)?.verdict);
    const diff = a.answer === "verdict" && new Set(verdicts).size > 1;
    return '<tr><th scope="row">' + esc(a.label) + (diff ? '<div class="difftag">' + ic("columns-2", "s12") + "回答不同</div>" : "") + "</th>" +
      ids.map((pid) => '<td class="' + (diff ? "diff" : "") + '"><button style="text-align:left;width:100%" data-open-peek="' + pid + "|" + a.id + '">' +
        (hasExtraction(pid) ? cellBody(a, pid) : '<span class="empty">没有全文</span>') + "</button></td>").join("") + "</tr>";
  }).join("");
  return '<div class="compare">' + (rel.length ? '<div class="note" style="margin-bottom:10px">' + ic("link-2", "s12") + " " + esc(rel.join("；")) + "</div>" : "") +
    '<table class="cmp"><thead><tr><th scope="row"></th>' + ids.map((pid) => "<th>" + esc(byId[pid].label) + '<div class="ptitle" style="font-weight:400">' + esc(byId[pid].title) + "</div></th>").join("") + "</tr></thead><tbody>" + rows + "</tbody></table></div>";
}

/* ---------- 速览 ---------- */
function renderPeek() {
  if (!S.peek) return "";
  const { pid, axis: axisId, qi } = S.peek;
  const p = byId[pid];
  const axis = axisById(axisId);
  const cell = cellOf(axis, pid);
  const ev = evidenceOf(axis, pid);
  const cur = ev[Math.min(qi, ev.length - 1)];
  const ov = S.overrides[overrideKey(pid, axisId)];
  let answer;
  if (axis.kind === "extraction") {
    answer = '<div class="answer"><span class="badge b-model">' + ic("sparkles", "s12") + "模型概括</span> " + esc(extItems(p, axis.field).map((x) => x.text).join("；")) + "</div>";
  } else if (axis.kind === "question") {
    const kind = cell?.source === "infer" ? '<span class="badge b-infer">' + ic("circle-help", "s12") + "模型推断</span>" : '<span class="badge b-model">' + ic("sparkles", "s12") + "模型概括</span>";
    answer = cell && !pilotPending(axis, pid)
      ? '<div class="answer">' + kind + " " + (cell.verdict ? "<b>" + VERDICT[cell.verdict].label + "。</b>" : "") + esc(cell.text) + "</div>" + (cell.scope ? '<div class="unv-note" style="color:var(--muted)">' + ic("circle-alert", "s12") + esc(cell.scope) + "，没读全文</div>" : "")
      : '<div class="empty">这一格还没填。</div>';
  } else {
    answer = '<div class="answer">' + esc(cellSummary(axis, pid)) + "</div>";
  }
  if (ov) answer += '<div class="answer" style="margin-top:8px;border-left:2px solid var(--user);padding-left:8px;background:var(--user-soft);border-radius:0 6px 6px 0"><span class="badge b-user">' + ic("pen-line", "s12") + "你</span> " + esc(ov) + "</div>";
  let quoteSec = "";
  if (ev.length) {
    const i = Math.min(qi, ev.length - 1);
    const size = p.page_size || [595, 842];
    const img = cur.page != null && (p.pages || []).includes(cur.page)
      ? '<div class="page" data-act="open-original" data-page="' + cur.page + '" style="aspect-ratio:' + size[0] + "/" + size[1] + '"><img alt="第 ' + (cur.page + 1) + ' 页" src="pages/' + pid + "-" + cur.page + '.png">' +
        (cur.bbox ? '<div class="hl" style="left:' + cur.bbox[0] / 10 + "%;top:" + cur.bbox[1] / 10 + "%;width:" + (cur.bbox[2] - cur.bbox[0]) / 10 + "%;height:" + (cur.bbox[3] - cur.bbox[1]) / 10 + '%"></div>' : "") + "</div>" +
        '<div class="page-cap"><span>第 ' + (cur.page + 1) + " 页" + (cur.bbox ? " · 框出的是所在段落" : "") + "</span><span>点击在领读器里打开</span></div>"
      : "";
    quoteSec = '<section class="peek-sec"><h4>' + ic("quote", "s12") + "作者原话<span class=\"sp\"></span>" +
      (ev.length > 1 ? '<span class="qnav"><button data-q="-1" aria-label="上一处"' + (i === 0 ? " disabled" : "") + ">" + ic("chevron-left", "s14") + "</button>" + (i + 1) + " / " + ev.length + '<button data-q="1" aria-label="下一处"' + (i === ev.length - 1 ? " disabled" : "") + ">" + ic("chevron-right", "s14") + "</button></span>" : "") +
      "</h4><blockquote class=\"author\">“" + esc(cur.quote) + "”</blockquote>" +
      (cur.verified === false ? '<div class="unv-note">' + ic("circle-alert", "s12") + "这句没有在原文里逐字核对通过，按模型引用看待</div>" : "") +
      '<div style="margin-top:10px">' + img + "</div></section>";
  } else if (axis.kind === "question" || axis.kind === "extraction") {
    quoteSec = '<section class="peek-sec"><h4>' + ic("quote", "s12") + '作者原话</h4><div class="note">这一格没有原文依据。' + (cell?.scope ? "范围：" + esc(cell.scope) + "。" : "") + "缺少依据不等于论文没做，只说明在已读的材料里没找到。</div></section>";
  }
  const actions = '<div class="peek-actions"><button class="btn small" data-act="to-claim">' + ic("lightbulb", "s14") + "放进论断<kbd>C</kbd></button>" +
    '<button class="btn small" data-act="override">' + ic("pen-line", "s14") + "我来写<kbd>E</kbd></button>" +
    (axis.kind === "question" ? '<button class="btn small ghost" data-act="flag">' + (S.flagged.includes(overrideKey(pid, axisId)) ? "取消有误" : "标为有误") + "</button>" : "") + "</div>";
  const others = visibleAxes().filter((a) => a.id !== axisId).map((a) =>
    '<button class="other" data-open-peek="' + pid + "|" + a.id + '"><span class="k">' + esc(a.label) + '</span><span class="v">' + esc(cellSummary(a, pid)) + "</span></button>").join("");
  return '<div class="peek-h"><div class="t"><div class="l">' + esc(p.label) + " · " + esc(axis.label) + '</div><div class="ti">' + esc(p.title) + "</div></div>" +
    '<button class="btn small" data-act="open-original" data-page="' + (cur?.page ?? 0) + '">' + ic("book-open", "s14") + "打开原文<kbd>↵</kbd></button>" +
    '<button class="iconbtn" data-act="close-peek" aria-label="关闭">' + ic("x") + "</button></div>" +
    '<div class="peek-b"><section class="peek-sec"><h4>这一格</h4>' + answer + "</section>" + quoteSec + actions +
    '<section class="peek-sec"><h4>这篇的其他列</h4><div class="others">' + others + "</div></section></div>";
}

/* ---------- 浮层 ---------- */
function menuAt(o, inner) {
  const x = Math.min(o.x, window.innerWidth - 260), y = Math.min(o.y, window.innerHeight - 40);
  return '<div class="scrim clear" data-act="close-overlay"></div><div class="menu" role="menu" style="left:' + x + "px;top:" + y + 'px">' + inner + "</div>";
}
function sheet(title, body, foot, wide) {
  return '<div class="scrim" data-act="close-overlay"><div class="sheet" role="dialog" aria-modal="true" aria-label="' + esc(title) + '"' + (wide ? ' style="width:min(640px,calc(100vw - 24px))"' : "") + ' data-stop>' +
    '<div class="sheet-h"><h2>' + esc(title) + '</h2><button class="iconbtn" data-act="close-overlay" aria-label="关闭">' + ic("x") + "</button></div>" +
    '<div class="sheet-b">' + body + "</div>" + (foot ? '<div class="sheet-f">' + foot + "</div>" : "") + "</div></div>";
}

function axisMenu(o) {
  const a = axisById(o.axis);
  const src = a.kind === "question" ? "你的问题 · 模型逐格作答，每格附原文" : a.kind === "rubric" ? "评分准则算出 · 零费用" : a.kind === "relations" ? "引用事实 · 零费用" : "提取结果 · 零费用";
  let items = '<div class="mlab">' + esc(src) + "</div>";
  if (a.answer === "verdict" || a.kind === "rubric") items += '<button class="mi" data-sort="' + a.id + '">' + ic("chevron-down", "s14") + (a.kind === "rubric" ? "按分数排（每堆内）" : "按回答排（每堆内）") + "</button>";
  if (a.answer === "verdict") items += ["yes", "partial", "no", "unknown"].map((v) => '<button class="mi" data-filter="' + a.id + "|" + v + '">' + ic(VERDICT[v].icon, "s14") + "只看“" + VERDICT[v].label + "”</button>").join("");
  if (a.kind === "question") items += '<div class="msep"></div><button class="mi" data-act="demo-only" data-msg="会先预览费用，再按改过的问题重新作答；旧答案保留">' + ic("pencil", "s14") + "改问题…</button>";
  items += '<div class="msep"></div><button class="mi" data-hide="' + a.id + '">' + ic("eye", "s14") + "隐藏这一列</button>";
  return menuAt(o, items);
}

function displayMenu(o) {
  const seg = (name, cur, opts) => '<div class="seg">' + opts.map(([v, l]) => '<button data-' + name + '="' + v + '" aria-pressed="' + (cur === v) + '">' + l + "</button>").join("") + "</div>";
  return menuAt(o, '<div class="mrow">密度' + seg("density", S.density, [["cozy", "舒展"], ["compact", "紧凑"]]) + "</div>" +
    '<div class="mrow">深浅' + seg("theme", S.theme, [["light", "浅"], ["dark", "深"]]) + "</div>" +
    '<div class="msep"></div><div class="mlab">列</div>' +
    S.axes.map((a) => '<label class="mi"><input type="checkbox" data-toggle-axis="' + a.id + '"' + (S.hidden.includes(a.id) ? "" : " checked") + "> " + esc(a.label) + "</label>").join(""));
}

function axisSheet(o) {
  const tab = o.tab || "q";
  const tabs = '<div class="tabs" role="tablist">' + [["q", "我的问题"], ["ext", "提取字段"], ["desk", "台面信息"]].map(([k, l]) => '<button role="tab" data-axis-tab="' + k + '" aria-selected="' + (tab === k) + '">' + l + "</button>").join("") + "</div>";
  if (tab === "ext") {
    const list = EXTRA_FIELDS.map((f) => {
      const a = S.axes.find((x) => x.kind === "extraction" && x.field === f.field);
      const on = a && !S.hidden.includes(a.id);
      return '<label><input type="checkbox" data-ext-field="' + f.field + '"' + (on ? " checked" : "") + "> " + f.label + '<span class="d">每篇的提取结果，附原文</span></label>';
    }).join("");
    return sheet("加一列", tabs + '<div class="checklist">' + list + '</div><div class="note">提取字段来自已有的提取结果，不花模型费用。</div>', '<span class="sp"></span><button class="btn primary" data-act="close-overlay">完成</button>');
  }
  if (tab === "desk") {
    const list = S.axes.filter((a) => a.kind === "rubric" || a.kind === "relations").map((a) => '<label><input type="checkbox" data-toggle-axis="' + a.id + '"' + (S.hidden.includes(a.id) ? "" : " checked") + "> " + esc(a.label) + '<span class="d">' + (a.kind === "rubric" ? "当前评分准则" : "引用事实") + "</span></label>").join("");
    return sheet("加一列", tabs + '<div class="checklist">' + list + "</div>", '<span class="sp"></span><button class="btn primary" data-act="close-overlay">完成</button>');
  }
  const n = S.rows.filter((r) => hasExtraction(r.id)).length;
  return sheet("加一列", tabs +
    '<div class="field"><label for="axis-q">想对每篇问什么？</label><textarea id="axis-q" placeholder="例：用了哪些传感器通道？">' + esc(o.draft || "") + "</textarea>" +
    '<div class="help">问具体、能在原文里找到答案的问题。每篇单独作答，答案必须附原文引文。</div></div>' +
    '<div class="field"><span class="lab">回答的样子</span><div class="pick" role="group"><button data-atype="verdict" aria-pressed="' + ((o.atype || "verdict") === "verdict") + '">是 / 否 + 一句说明</button><button data-atype="text" aria-pressed="' + (o.atype === "text") + '">一句说明</button></div></div>' +
    '<div class="note">先试 3 篇，你看过答得对不对，再决定其余 ' + Math.max(n - 3, 0) + " 篇要不要填。只读已有提取结果；不够时在预算内读原文片段。没通过核验的引文会标出。</div>",
    '<span class="cost">试 3 篇 · 约 $0.003（按价目表估算）</span><span class="sp"></span><button class="btn ghost" data-act="close-overlay">取消</button><button class="btn primary" data-act="axis-try">先试 3 篇</button>');
}

function addPaperSheet() {
  const cands = D.candidates.filter((c) => !S.feedAdded.includes(c.id));
  const list = cands.map((c) => '<div class="sg"><div style="min-width:0"><div class="t">' + esc(c.title) + '</div><div class="d">' + esc(c.year) + " · " + esc(c.venue || "") + " · " + esc(c.why) + '</div></div><div class="acts"><button class="btn small" data-feed-add="' + c.id + '">放上台面</button></div></div>').join("");
  return sheet("把论文放上台面", '<div class="note">也可以在课题地图、阅读路线、文库和全局检索里多选，再点“放上台面”。下面是文库里可能相关、还不在台面上的论文。</div><div class="suggest">' + (list || '<div class="empty">没有更多候选了</div>') + "</div>", "");
}

function decisionSheet() {
  const d = S.decision;
  const piles = d.options.map((pid) => '<button data-dchoice="' + pid + '" aria-pressed="' + (d.choice === pid) + '">' + esc(S.piles.find((p) => p.id === pid)?.name) + "</button>").join("");
  const basis = S.claims.map((c, i) => '<label><input type="checkbox" data-dbasis="' + c.id + '"' + (d.basis.includes(c.id) ? " checked" : "") + "> " + CLAIM_TYPE[c.type].label + " " + (i + 1) + "：" + esc(c.text.slice(0, 40)) + "…</label>").join("");
  return sheet("把决策定下来", '<div class="field"><span class="lab">在这几条路里选一条</span><div class="pick" role="group">' + piles + "</div></div>" +
    '<div class="field"><label for="d-text">我的选择与理由</label><textarea class="user" id="d-text">' + esc(d.text) + "</textarea></div>" +
    '<div class="field"><span class="lab">依据（至少一条论断）</span><div class="checklist">' + basis + "</div></div>" +
    '<div class="field"><span class="lab">把握</span><div class="seg">' + ["low", "mid", "high"].map((k) => '<button data-dconf="' + k + '" aria-pressed="' + (d.confidence === k) + '">' + CONF_LABEL[k] + "</button>").join("") + "</div></div>" +
    '<div class="field"><label for="d-change">什么会让我改主意</label><textarea class="user" id="d-change">' + esc(d.change_mind) + '</textarea><div class="help">写具体。台面上出现符合这一条的新论文时会提醒你重审。</div></div>' +
    '<div class="field"><label for="d-revisit">回看日期</label><input type="date" id="d-revisit" value="' + d.revisit + '"></div>',
    '<span class="cost">记录只追加；以后改主意会保留这一版</span><span class="sp"></span><button class="btn ghost" data-act="close-overlay">取消</button><button class="btn primary" data-act="decide-save">定下来</button>');
}

function suggestSheet() {
  const items = D.suggestions.map((s) => '<div class="sg' + (S.done.includes(s.id) ? " done" : "") + '"><div><div class="t">' + esc(s.title) + '</div><div class="d">' + esc(s.detail) + "</div></div>" +
    '<div class="acts">' + (S.done.includes(s.id) ? '<span class="tag">已处理</span>' : '<button class="btn small" data-sg-open="' + s.id + '">打开' + esc(s.target) + '</button><button class="btn small ghost" data-sg-skip="' + s.id + '">忽略</button>') + "</div></div>").join("");
  return sheet("据此调整课题？", '<div class="note">都不会自动生效：每一项打开对应的设置并预填，你看过、确认后才保存。</div><div class="suggest">' + items + "</div>", '<span class="sp"></span><button class="btn primary" data-act="close-overlay">好了</button>');
}

function overrideSheet() {
  const { pid, axis } = S.peek;
  const cur = S.overrides[overrideKey(pid, axis)] || "";
  return sheet("我来写这一格", '<div class="note">' + esc(byId[pid].label) + " · " + esc(axisById(axis).label) + "。模型的版本保留，两者并排显示；台面上以你的为准。</div>" +
    '<div class="field"><label for="ov-text">你的版本</label><textarea class="user" id="ov-text">' + esc(cur) + "</textarea></div>",
    (cur ? '<button class="btn ghost" data-act="override-clear">删掉我的版本</button>' : "") + '<span class="sp"></span><button class="btn ghost" data-act="close-overlay">取消</button><button class="btn primary" data-act="override-save">保存</button>');
}

function pilePickMenu(o) {
  const cur = S.rows.find((r) => r.id === o.pid)?.pile;
  return menuAt(o, '<div class="mlab">把 ' + esc(byId[o.pid].label) + " 移到</div>" + S.piles.map((p) => '<button class="mi' + (p.id === cur ? " on" : "") + '" data-pile-pick="' + p.id + '">' + ic("layers", "s14") + esc(p.name) + "</button>").join(""));
}

function claimPickMenu(o) {
  return menuAt(o, '<div class="mlab">放进哪条论断</div>' + S.claims.map((c, i) => '<button class="mi" data-claim-pick="' + c.id + '">' + ic(CLAIM_TYPE[c.type].icon, "s14") + '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:240px">' + (i + 1) + "　" + esc(c.text) + "</span></button>").join("") +
    '<div class="msep"></div><button class="mi" data-claim-pick="new">' + ic("plus", "s14") + "新论断，带上这一格</button>");
}

function commands() {
  const cmds = [
    { g: "视图", l: "矩阵", k: "1", run: () => set({ view: "matrix" }) },
    { g: "视图", l: "分堆", k: "2", run: () => set({ view: "piles" }) },
    { g: "视图", l: "并排", k: "3", run: () => set({ view: "compare" }) },
    { g: "操作", l: "写一条论断", k: "N", run: () => set({ composer: true, thinkOpen: true, thinkOff: false }) },
    { g: "操作", l: "加一列", k: "A", run: () => set({ overlay: { kind: "axis" } }) },
    { g: "操作", l: "把论文放上台面", run: () => set({ overlay: { kind: "add-paper" } }) },
    { g: "操作", l: S.decision.status === "made" ? "改主意" : "把决策定下来", k: "D", run: () => set({ overlay: { kind: "decision" } }) },
    { g: "显示", l: S.density === "cozy" ? "紧凑显示" : "舒展显示", run: () => set({ density: S.density === "cozy" ? "compact" : "cozy" }) },
    { g: "显示", l: S.theme === "light" ? "深色" : "浅色", run: () => set({ theme: S.theme === "light" ? "dark" : "light" }) },
  ];
  for (const r of S.rows) if (hasExtraction(r.id)) cmds.push({ g: "跳到论文", l: byId[r.id].label + "　" + byId[r.id].title.slice(0, 48), run: () => set({ view: "matrix", peek: { pid: r.id, axis: visibleAxes()[0].id, qi: 0 }, overlay: null }) });
  return cmds;
}
function paletteList(o) {
  const q = (o.q || "").toLowerCase();
  const list = commands().filter((c) => c.l.toLowerCase().includes(q) || c.g.includes(q));
  let html = "", g = "";
  list.forEach((c, i) => {
    if (c.g !== g) { g = c.g; html += '<div class="grp">' + g + "</div>"; }
    html += '<button class="mi' + (i === (o.i || 0) ? " on" : "") + '" data-cmd="' + i + '">' + esc(c.l) + (c.k ? '<kbd class="k">' + c.k + "</kbd>" : "") + "</button>";
  });
  return { html: html || '<div class="empty" style="padding:10px">没有匹配的操作</div>', list };
}
function palette(o) {
  return '<div class="scrim" data-act="close-overlay" style="place-items:start center"><div class="palette menu" style="position:static;padding:0" role="dialog" aria-label="命令" data-stop>' +
    '<input id="palette-q" placeholder="要做什么？" value="' + esc(o.q || "") + '" aria-label="搜索操作"><div class="list" id="palette-list">' + paletteList(o).html + "</div></div></div>";
}

function helpSheet() {
  const keys = [["移动光标", "← → ↑ ↓"], ["打开 / 关闭速览", "空格"], ["打开原文", "↵"], ["把这一格放进论断", "C"], ["我来写这一格", "E"], ["选中这一行（用于并排）", "X"], ["把这一篇移到别的堆", "M"],
    ["矩阵 / 分堆 / 并排", "1 2 3"], ["写一条论断", "N"], ["加一列", "A"], ["定下决策", "D"], ["收起 / 展开思考栏", "T"], ["命令", "⌘K"], ["退出当前层", "Esc"]];
  return sheet("快捷键与说明", '<div class="help-grid">' + keys.map(([a, b]) => "<span>" + a + "</span><kbd>" + b + "</kbd>").join("") + "</div>" +
    '<div class="note"><b>这是演示。</b>' + esc(D.demo_note) + "不调用模型，不写数据库；关掉页面就恢复原样。</div>", "");
}

function renderOverlay() {
  const o = S.overlay;
  if (!o) return "";
  return ({ "axis-menu": axisMenu, display: displayMenu, axis: axisSheet, "add-paper": addPaperSheet, decision: decisionSheet, suggest: suggestSheet, override: overrideSheet, "claim-pick": claimPickMenu, "pile-pick": pilePickMenu, palette, help: helpSheet })[o.kind](o);
}

/* ---------- 渲染 ---------- */
const el = {};
let hoverClaim = null;
let wantFocus = null;

function render() {
  document.documentElement.dataset.theme = S.theme;
  el.top.innerHTML = renderTop();
  const mq = window.matchMedia("(max-width: 980px)").matches;
  el.body.classList.toggle("think-off", !mq && Boolean(S.thinkOff));
  el.body.classList.toggle("think-open", mq && S.thinkOpen);
  const thinkScroll = el.think.scrollTop;
  const composerText = document.getElementById("claim-input")?.value;
  el.think.innerHTML = renderThink();
  el.think.scrollTop = thinkScroll;
  if (S.composer) { const t = document.getElementById("claim-input"); if (composerText != null) t.value = composerText; }
  const findActive = document.activeElement?.id === "find";
  const caret = findActive ? document.activeElement.selectionStart : 0;
  el.bar.innerHTML = renderBar();
  if (findActive) { const f = document.getElementById("find"); f.focus(); f.setSelectionRange(caret, caret); }
  const sameView = el.scroll.dataset.view === S.view;
  const { scrollTop, scrollLeft } = sameView ? el.scroll : { scrollTop: 0, scrollLeft: 0 };
  el.scroll.dataset.view = S.view;
  el.scroll.classList.toggle("compact", S.density === "compact");
  el.scroll.innerHTML = S.view === "piles" ? renderBoard() : S.view === "compare" ? renderCompare() : narrow() ? renderCards() : renderMatrix();
  el.scroll.scrollTop = scrollTop; el.scroll.scrollLeft = scrollLeft;
  el.peek.className = "peek" + (S.peek ? " open" : "");
  el.peek.setAttribute("aria-hidden", String(!S.peek));
  el.peek.innerHTML = renderPeek();
  el.overlay.innerHTML = renderOverlay();
  applyFocus();
  if (wantFocus) {
    const c = el.scroll.querySelector('.cell[data-pid="' + wantFocus.split("|")[0] + '"][data-axis="' + wantFocus.split("|")[1] + '"]');
    c?.focus({ preventScroll: false });
    wantFocus = null;
  }
  const auto = el.overlay.querySelector("#palette-q, #axis-q, #ov-text");
  if (auto && document.activeElement !== auto) auto.focus();
}

function applyFocus() {
  const id = hoverClaim || S.pin;
  const claim = S.claims.find((c) => c.id === id);
  el.scroll.classList.toggle("focusing", Boolean(claim));
  el.scroll.querySelectorAll("tr.hit").forEach((n) => n.classList.remove("hit"));
  el.scroll.querySelectorAll("td.ev").forEach((n) => n.classList.remove("ev"));
  el.think.querySelectorAll(".claim.on").forEach((n) => n.classList.toggle("on", n.dataset.claimCard === S.pin));
  if (!claim) return;
  const { cells, rows } = claimTargets(claim);
  rows.forEach((pid) => el.scroll.querySelector('tr[data-row="' + pid + '"]')?.classList.add("hit"));
  cells.forEach((k) => el.scroll.querySelector('td[data-cell="' + CSS.escape(k) + '"]')?.classList.add("ev"));
  el.think.querySelector('[data-claim-card="' + id + '"]')?.classList.add("on");
}

function highlightCell(key, on) {
  el.scroll.querySelector('td[data-cell="' + CSS.escape(key) + '"]')?.classList.toggle("ev", on);
}

/* ---------- 动作 ---------- */
function openPeek(pid, axis, quote) {
  const ax = axisById(axis);
  const ev = ax ? evidenceOf(ax, pid) : [];
  const qi = Math.max(0, quote ? ev.findIndex((e) => e.quote === quote) : 0);
  set({ peek: { pid, axis, qi }, focus: overrideKey(pid, axis), thinkOpen: false });
}

function anchorOf(node) {
  const r = node.getBoundingClientRect();
  return { x: r.left, y: r.bottom + 4 };
}

function addEvidence(claimId) {
  const { pid, axis, qi } = S.peek;
  const ev = evidenceOf(axisById(axis), pid)[qi];
  const item = { paper: pid, axis, quote: ev?.quote, page: ev?.page ?? null };
  if (claimId === "new") { set({ composer: true, composerEvidence: [item], overlay: null, thinkOff: false, thinkOpen: true }); return; }
  set((s) => ({ overlay: null, claims: s.claims.map((c) => c.id === claimId ? { ...c, evidence: [...c.evidence, item] } : c) }));
  toast("已放进论断 " + (S.claims.findIndex((c) => c.id === claimId) + 1));
}

function movePaper(pid, pile, beforePid) {
  set((s) => {
    const rest = s.rows.filter((r) => r.id !== pid);
    const row = { id: pid, pile };
    const at = beforePid ? rest.findIndex((r) => r.id === beforePid) : -1;
    const rows = at < 0 ? [...rest, row] : [...rest.slice(0, at), row, ...rest.slice(at)];
    return { rows, dragging: null };
  });
}

function runPilot(axisId) {
  const ax = axisById(axisId);
  const keys = S.rows.filter((r) => hasExtraction(r.id) && pilotPending(ax, r.id)).map((r) => overrideKey(r.id, axisId));
  set({ filling: keys });
  setTimeout(() => { set((s) => ({ filling: [], pilotDone: { ...s.pilotDone, [axisId]: true } })); toast("演示：其余答案是预先写好的，没有调用模型"); }, 1500);
}

function addQuestionAxis() {
  const q = document.getElementById("axis-q").value.trim();
  if (!q) { toast("先写下要问的问题"); return; }
  const id = "q" + Date.now();
  const atype = S.overlay.atype || "verdict";
  set((s) => ({ overlay: null, axes: [...s.axes.slice(0, -2), { id, kind: "question", label: q, answer: atype, width: atype === "verdict" ? 196 : 236, cells: {}, demo: true }, ...s.axes.slice(-2)] }));
  toast("演示不调用模型：真实使用时会先填 3 格，你看过再决定其余");
}

function saveClaim() {
  const text = document.getElementById("claim-input").value.trim();
  if (!text) { toast("先写下论断"); return; }
  const c = { id: "c" + Date.now(), type: S.composerType || "finding", text, evidence: S.composerEvidence || [] };
  set((s) => ({ claims: [...s.claims, c], composer: false, composerEvidence: null }));
}

function saveDecision() {
  const text = document.getElementById("d-text").value.trim();
  const change = document.getElementById("d-change").value.trim();
  const basis = [...el.overlay.querySelectorAll("[data-dbasis]:checked")].map((n) => n.dataset.dbasis);
  if (!text || !basis.length) { toast(!text ? "写下你的选择与理由" : "至少选一条论断作为依据"); return; }
  set((s) => {
    const prev = s.decision.status === "made" ? [{ date: s.decision.date, choice: s.decision.choice, text: s.decision.text, reason: "改主意" }] : [];
    return {
      decision: { ...s.decision, text, change_mind: change, basis, revisit: document.getElementById("d-revisit").value || s.decision.revisit, status: "made", date: TODAY },
      history: [...prev, ...s.history], overlay: { kind: "suggest" },
    };
  });
}

const DEMO_MSG = {
  back: "会回到课题页的“台面”标签；台面的状态已保存",
  "fill-pdf": "会打开批量补 PDF：逐篇、每篇间隔 5 秒、单批最多 20 篇",
};

function onClick(e) {
  const t = e.target.closest("[data-act],[data-view],[data-axis-menu],[data-open-peek],[data-ev-paper],[data-ev-axis],[data-pin],[data-collapse],[data-select],[data-sort],[data-filter],[data-hide],[data-density],[data-theme],[data-toggle-axis],[data-axis-tab],[data-atype],[data-ext-field],[data-feed-add],[data-claim-pick],[data-ctype],[data-dchoice],[data-dconf],[data-sg-open],[data-sg-skip],[data-cmd],[data-q],[data-pile-pick],.cell");
  if (!t) return;
  const d = t.dataset;
  if (d.act === "close-overlay") { if (e.target.closest("[data-stop]") && t.classList.contains("scrim")) return; set({ overlay: null }); return; }
  if (d.view) { set({ view: d.view, overlay: null }); return; }
  if (d.axisMenu) { set({ overlay: { kind: "axis-menu", axis: d.axisMenu, ...anchorOf(t) } }); return; }
  if (d.openPeek) { const [pid, axis] = d.openPeek.split("|"); openPeek(pid, axis); return; }
  if (d.evPaper) { openPeek(d.evPaper, d.evAxis2, d.evQuote); return; }
  if (d.evAxis) { set({ pin: S.pin === d.claim ? null : d.claim }); return; }
  if (d.pin) { set({ pin: S.pin === d.pin ? null : d.pin }); return; }
  if (d.collapse) { set((s) => ({ collapsed: s.collapsed.includes(d.collapse) ? s.collapsed.filter((x) => x !== d.collapse) : [...s.collapsed, d.collapse] })); return; }
  if (d.select) { set((s) => ({ selected: t.checked ? [...s.selected, d.select].slice(-3) : s.selected.filter((x) => x !== d.select) })); return; }
  if (d.sort) { set({ sort: S.sort?.axis === d.sort ? null : { axis: d.sort }, overlay: null }); return; }
  if (d.filter) { const [axis, value] = d.filter.split("|"); set({ filter: { axis, value }, overlay: null }); return; }
  if (d.hide) { set((s) => ({ hidden: [...s.hidden, d.hide], overlay: null })); return; }
  if (d.density) { set({ density: d.density }); return; }
  if (d.theme) { set({ theme: d.theme }); return; }
  if (d.toggleAxis) { set((s) => ({ hidden: s.hidden.includes(d.toggleAxis) ? s.hidden.filter((x) => x !== d.toggleAxis) : [...s.hidden, d.toggleAxis] })); return; }
  if (d.axisTab) { set((s) => ({ overlay: { ...s.overlay, tab: d.axisTab, draft: document.getElementById("axis-q")?.value ?? s.overlay.draft } })); return; }
  if (d.atype) { set((s) => ({ overlay: { ...s.overlay, atype: d.atype, draft: document.getElementById("axis-q")?.value } })); return; }
  if (d.extField) {
    const f = EXTRA_FIELDS.find((x) => x.field === d.extField);
    const a = S.axes.find((x) => x.kind === "extraction" && x.field === f.field);
    if (a) set((s) => ({ hidden: s.hidden.includes(a.id) ? s.hidden.filter((x) => x !== a.id) : [...s.hidden, a.id] }));
    else set((s) => ({ axes: [...s.axes.slice(0, 3), { id: f.field, kind: "extraction", field: f.field, label: f.label, width: 236 }, ...s.axes.slice(3)] }));
    return;
  }
  if (d.feedAdd) {
    const c = D.candidates.find((x) => x.id === d.feedAdd);
    byId[c.id] = { id: c.id, label: c.title.split(/[:：]/)[0].slice(0, 18), title: c.title, abstract: c.abstract, year: c.year, venue: c.venue, status: null, extraction: null };
    set((s) => ({ feedAdded: [...s.feedAdded, c.id], rows: [...s.rows, { id: c.id, pile: "none" }] }));
    toast("已放进“还没归堆”");
    return;
  }
  if (d.claimPick) { addEvidence(d.claimPick); return; }
  if (d.pilePick) { const pid = S.overlay.pid; S = { ...S, overlay: null }; wantFocus = S.focus; movePaper(pid, d.pilePick, null); toast("已移到“" + S.piles.find((p) => p.id === d.pilePick).name + "”"); return; }
  if (d.ctype) { set({ composerType: d.ctype }); return; }
  if (d.dchoice) { set((s) => ({ decision: { ...s.decision, choice: d.dchoice } })); return; }
  if (d.dconf) { set((s) => ({ decision: { ...s.decision, confidence: d.dconf } })); return; }
  if (d.sgOpen) { const sg = D.suggestions.find((x) => x.id === d.sgOpen); set((s) => ({ done: [...s.done, sg.id] })); toast("会打开" + sg.target + "并预填，你确认后才保存"); return; }
  if (d.sgSkip) { set((s) => ({ done: [...s.done, d.sgSkip] })); return; }
  if (d.cmd) { const { list } = paletteList(S.overlay); S = { ...S, overlay: null }; list[Number(d.cmd)].run(); render(); return; }
  if (d.q) { set((s) => ({ peek: { ...s.peek, qi: s.peek.qi + Number(d.q) } })); return; }
  if (t.classList.contains("cell")) { openPeek(t.dataset.pid, t.dataset.axis); return; }
  const act = d.act;
  if (act === "think") { const mq = window.matchMedia("(max-width: 980px)").matches; set(mq ? { thinkOpen: !S.thinkOpen } : { thinkOff: !S.thinkOff }); return; }
  if (act === "add-paper") return set({ overlay: { kind: "add-paper" } });
  if (act === "add-axis") return set({ overlay: { kind: "axis" } });
  if (act === "display") return set({ overlay: { kind: "display", ...anchorOf(t), x: Math.max(8, t.getBoundingClientRect().right - 240) } });
  if (act === "help") return set({ overlay: { kind: "help" } });
  if (act === "new-claim") return set({ composer: true });
  if (act === "cancel-claim") return set({ composer: false, composerEvidence: null });
  if (act === "save-claim") return saveClaim();
  if (act === "decide") return set({ overlay: { kind: "decision" } });
  if (act === "decide-save") return saveDecision();
  if (act === "suggest") return set({ overlay: { kind: "suggest" } });
  if (act === "close-peek") return set({ peek: null });
  if (act === "to-claim") return set({ overlay: { kind: "claim-pick", ...anchorOf(t) } });
  if (act === "override") return set({ overlay: { kind: "override" } });
  if (act === "override-save") { const v = document.getElementById("ov-text").value.trim(); const k = overrideKey(S.peek.pid, S.peek.axis); return set((s) => ({ overrides: { ...s.overrides, [k]: v || undefined }, overlay: null })); }
  if (act === "override-clear") { const k = overrideKey(S.peek.pid, S.peek.axis); const { [k]: _, ...rest } = S.overrides; return set({ overrides: rest, overlay: null }); }
  if (act === "flag") { const k = overrideKey(S.peek.pid, S.peek.axis); set((s) => ({ flagged: s.flagged.includes(k) ? s.flagged.filter((x) => x !== k) : [...s.flagged, k] })); return; }
  if (act === "open-original") { toast("演示：会在领读器打开第 " + (Number(d.page) + 1) + " 页，返回时回到这一格"); return; }
  if (act === "unpin") return set({ pin: null });
  if (act === "clear-filter") return set({ filter: null });
  if (act === "pilot-go") return runPilot(d.axis);
  if (act === "axis-try") return addQuestionAxis();
  if (act === "new-pile") { const id = "p" + Date.now(); set((s) => ({ piles: [...s.piles.slice(0, -1), { id, name: "新的一堆" }, s.piles[s.piles.length - 1]] })); return; }
  if (act === "demo-only") { set({ overlay: null }); toast(d.msg); return; }
  if (DEMO_MSG[act]) toast(DEMO_MSG[act]);
}

function neighbor(cell, key) {
  const rows = [...el.scroll.querySelectorAll("tr.prow")].filter((r) => r.querySelector(".cell"));
  const row = cell.closest("tr");
  const cells = [...row.querySelectorAll(".cell")];
  const ci = cells.indexOf(cell);
  if (key === "ArrowRight") return cells[ci + 1];
  if (key === "ArrowLeft") return cells[ci - 1];
  const ri = rows.indexOf(row) + (key === "ArrowDown" ? 1 : -1);
  return rows[ri]?.querySelectorAll(".cell")[ci];
}

function onKey(e) {
  const typing = e.target.closest("input, textarea, [contenteditable='true']");
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); set({ overlay: { kind: "palette", q: "", i: 0 } }); return; }
  if (S.overlay?.kind === "palette" && ["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) {
    e.preventDefault();
    const { list } = paletteList(S.overlay);
    if (e.key === "Enter") { const c = list[S.overlay.i || 0]; S = { ...S, overlay: null }; c?.run(); render(); return; }
    const i = Math.max(0, Math.min(list.length - 1, (S.overlay.i || 0) + (e.key === "ArrowDown" ? 1 : -1)));
    S = { ...S, overlay: { ...S.overlay, i } };
    document.getElementById("palette-list").innerHTML = paletteList(S.overlay).html;
    return;
  }
  if (e.key === "Escape") {
    if (typing && e.target.matches("[contenteditable='true']")) { e.target.blur(); return; }
    if (S.overlay) return set({ overlay: null });
    if (S.peek) { const k = overrideKey(S.peek.pid, S.peek.axis); wantFocus = k; return set({ peek: null }); }
    if (S.pin) return set({ pin: null });
    if (S.composer) return set({ composer: false });
    return;
  }
  if (typing || S.overlay) return;
  const cell = e.target.closest(".cell");
  if (cell) {
    if (e.key.startsWith("Arrow")) { e.preventDefault(); const n = neighbor(cell, e.key); if (n) { S = { ...S, focus: overrideKey(n.dataset.pid, n.dataset.axis) }; cell.tabIndex = -1; n.tabIndex = 0; n.focus(); if (S.peek) openPeek(n.dataset.pid, n.dataset.axis); } return; }
    if (e.key === " ") { e.preventDefault(); const k = overrideKey(cell.dataset.pid, cell.dataset.axis); if (S.peek && overrideKey(S.peek.pid, S.peek.axis) === k) { wantFocus = k; set({ peek: null }); } else { wantFocus = k; openPeek(cell.dataset.pid, cell.dataset.axis); } return; }
    if (e.key === "Enter") { toast("演示：会在领读器打开这篇，返回时回到这一格"); return; }
    if (e.key.toLowerCase() === "x") { const pid = cell.dataset.pid; wantFocus = overrideKey(pid, cell.dataset.axis); set((s) => ({ selected: s.selected.includes(pid) ? s.selected.filter((x) => x !== pid) : [...s.selected, pid].slice(-3) })); return; }
    if (e.key.toLowerCase() === "m") { e.preventDefault(); const r = cell.getBoundingClientRect(); set({ focus: overrideKey(cell.dataset.pid, cell.dataset.axis), overlay: { kind: "pile-pick", pid: cell.dataset.pid, x: r.left, y: r.bottom + 4 } }); return; }
    if (e.key.toLowerCase() === "c" || e.key.toLowerCase() === "e") {
      if (!S.peek || overrideKey(S.peek.pid, S.peek.axis) !== overrideKey(cell.dataset.pid, cell.dataset.axis)) openPeek(cell.dataset.pid, cell.dataset.axis);
      const r = cell.getBoundingClientRect();
      set({ overlay: e.key.toLowerCase() === "c" ? { kind: "claim-pick", x: r.left, y: r.bottom + 4 } : { kind: "override" } });
      return;
    }
  } else if (S.peek && ["c", "e"].includes(e.key.toLowerCase())) {
    const btn = el.peek.querySelector('[data-act="to-claim"]');
    set({ overlay: e.key.toLowerCase() === "c" ? { kind: "claim-pick", ...anchorOf(btn) } : { kind: "override" } });
    return;
  }
  const k = e.key.toLowerCase();
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (["1", "2", "3", "n", "a", "d", "t", "?"].includes(k)) e.preventDefault();
  if (["1", "2", "3"].includes(k)) set({ view: ["matrix", "piles", "compare"][Number(k) - 1] });
  else if (k === "n") { e.preventDefault(); set({ composer: true, thinkOff: false, thinkOpen: true }); setTimeout(() => document.getElementById("claim-input")?.focus(), 0); }
  else if (k === "a") set({ overlay: { kind: "axis" } });
  else if (k === "d") set({ overlay: { kind: "decision" } });
  else if (k === "t") onClick({ target: el.top.querySelector('[data-act="think"]') });
  else if (e.key === "?") set({ overlay: { kind: "help" } });
}

function onInput(e) {
  if (e.target.id === "find") set({ query: e.target.value });
  if (e.target.id === "palette-q") { S = { ...S, overlay: { ...S.overlay, q: e.target.value, i: 0 } }; document.getElementById("palette-list").innerHTML = paletteList(S.overlay).html; }
}

function onBlur(e) {
  const t = e.target;
  if (t.dataset?.edit === "question") S = { ...S, question: t.textContent.trim() || D.question };
  if (t.dataset?.editPile) { const id = t.dataset.editPile; const name = t.textContent.trim(); S = { ...S, piles: S.piles.map((p) => p.id === id ? { ...p, name: name || p.name } : p) }; render(); }
}

function onOver(e) {
  const card = e.target.closest("[data-claim-card]");
  const id = card?.dataset.claimCard || null;
  if (id !== hoverClaim) { hoverClaim = id; applyFocus(); }
  const chip = e.target.closest("[data-ev-paper]");
  el.scroll.querySelectorAll("td.chip-ev").forEach((n) => { n.classList.remove("chip-ev"); if (!hoverClaim && !S.pin) n.classList.remove("ev"); });
  if (chip) { const td = el.scroll.querySelector('td[data-cell="' + CSS.escape(overrideKey(chip.dataset.evPaper, chip.dataset.evAxis2)) + '"]'); td?.classList.add("ev", "chip-ev"); }
  el.scroll.querySelectorAll("tr.relhit").forEach((n) => n.classList.remove("relhit"));
  const rel = e.target.closest("[data-rel]");
  if (rel) el.scroll.querySelector('tr[data-row="' + rel.dataset.rel + '"]')?.classList.add("relhit");
}

function onDragStart(e) {
  const d = e.target.closest("[data-drag]");
  if (!d) return;
  e.dataTransfer.setData("text/plain", d.dataset.drag);
  e.dataTransfer.effectAllowed = "move";
  S = { ...S, dragging: d.dataset.drag };
  requestAnimationFrame(() => el.scroll.querySelector('[data-row="' + d.dataset.drag + '"]')?.classList.add("dragging"));
}
function dropTarget(e) { return e.target.closest("tr.prow, tr.pile, .lane[data-lane], .pcard"); }
function onDragOver(e) {
  if (!S.dragging) return;
  const t = dropTarget(e);
  el.scroll.querySelectorAll(".pile-row-drop, .lane.drop").forEach((n) => n.classList.remove("pile-row-drop", "drop"));
  if (!t) return;
  e.preventDefault();
  (t.classList.contains("pcard") ? t.closest(".lane") : t).classList.add(t.matches(".lane, .pcard") ? "drop" : "pile-row-drop");
}
function onDrop(e) {
  const t = dropTarget(e);
  const pid = S.dragging;
  if (!t || !pid) return;
  e.preventDefault();
  if (t.dataset.pileRow) movePaper(pid, t.dataset.pileRow, null);
  else if (t.dataset.lane) movePaper(pid, t.dataset.lane, null);
  else { const before = t.dataset.row; if (before !== pid) movePaper(pid, S.rows.find((r) => r.id === before).pile, before); }
}
function onDragEnd() { if (S.dragging) set({ dragging: null }); }

function init() {
  document.body.innerHTML = '<div class="app"><header class="top" id="top"></header><div class="body" id="body"><aside class="think" id="think" aria-label="论断与决策"></aside>' +
    '<main class="work"><div class="bar" id="bar"></div><div class="scroll" id="scroll"></div></main>' +
    '<aside class="peek" id="peek" aria-label="速览"></aside></div></div><div id="overlay"></div><div class="toast" id="toast" role="status" hidden></div>';
  Object.assign(el, { top: document.getElementById("top"), body: document.getElementById("body"), think: document.getElementById("think"), bar: document.getElementById("bar"), scroll: document.getElementById("scroll"), peek: document.getElementById("peek"), overlay: document.getElementById("overlay") });
  S = { ...S, theme: window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light" };
  const params = new URLSearchParams(location.search);
  if (params.get("theme")) S = { ...S, theme: params.get("theme") };
  if (params.get("view")) S = { ...S, view: params.get("view") };
  if (params.get("pin")) S = { ...S, pin: params.get("pin") };
  if (params.get("select")) S = { ...S, selected: params.get("select").split(",").map((l) => D.papers.find((p) => p.label === l)?.id).filter(Boolean) };
  document.addEventListener("click", onClick);
  document.addEventListener("keydown", onKey);
  document.addEventListener("input", onInput);
  document.addEventListener("focusout", onBlur);
  document.addEventListener("mouseover", onOver);
  document.addEventListener("dragstart", onDragStart);
  document.addEventListener("dragover", onDragOver);
  document.addEventListener("drop", onDrop);
  document.addEventListener("dragend", onDragEnd);
  let w = window.innerWidth;
  window.addEventListener("resize", () => { if ((w > 640) !== (window.innerWidth > 640) || (w > 980) !== (window.innerWidth > 980)) render(); w = window.innerWidth; });
  render();
  if (params.get("peek")) { const [label, axis] = params.get("peek").split("|"); const p = D.papers.find((x) => x.label === label); if (p) openPeek(p.id, axis); }
  if (params.get("overlay")) set({ overlay: { kind: params.get("overlay") } });
}
init();
})();
