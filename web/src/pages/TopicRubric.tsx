import { useEffect, useState } from "react";
import { missingModel, navigate, paths, rubricApi } from "../rubricClient";
import { useModelSetup } from "../ModelSetup";
import {
  normalizeWeights,
  rebalanceWeight,
  rubricChangeKind,
  slugifyKey,
  totalWeight,
  toUpdateBody,
  validateRubricDraft,
  type DimensionSpec,
  type ExclusionRuleSpec,
  type PreprintPolicy,
  type RubricCatalogView,
  type RubricUpdateBody,
  type TopicRubricView,
} from "../rubricForm";
import { money } from "../topicView";
import { useToast } from "../ui";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";
import { RankingPreview } from "./RankingPreview";
import { gateHint, provisionalHint, tierHint, weightHint } from "../rubricHints";
import "./topicRubric.css";

function WeightSlider({ name, value, max, hint, onChange }: {
  name: string; value: number; max: number; hint: string; onChange: (value: number) => void;
}) {
  return (
    <label className="rubric-weight" title={hint}>
      <span>权重</span>
      <input type="range" aria-label={name} aria-valuetext={`${value}%`} aria-description={hint} min={1} max={max}
        value={value} onChange={(event) => onChange(event.target.valueAsNumber)} />
      <span className="rubric-weight-value">{value}%</span>
    </label>
  );
}

function PresetsBar({ catalog, onApply }: { catalog: RubricCatalogView; onApply: (next: RubricUpdateBody, name: string) => void }) {
  return (
    <section className="query-block">
      <h2 className="block-title">场景预设模板</h2>
      <p className="tag">可先选一套贴近当前研究阶段的评分模板，再按你的课题习惯微调各项权重与门槛。未保存前不会影响已有评分。</p>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10 }}>
        {catalog.presets.map((preset) => (
          <button
            key={preset.id}
            type="button"
            className="pcard"
            style={{ textAlign: "left", cursor: "pointer" }}
            onClick={() => onApply(toUpdateBody(preset.rubric), preset.name)}
          >
            <div className="pcard-top"><b>{preset.name}</b></div>
            <div className="tag" style={{ marginTop: 4 }}>{preset.summary}</div>
          </button>
        ))}
      </div>
    </section>
  );
}

function DimensionsEditor({
  draft,
  pool,
  onChange,
}: {
  draft: RubricUpdateBody;
  pool: DimensionSpec[];
  onChange: (next: RubricUpdateBody) => void;
}) {
  const existingKeys = new Set(draft.dimensions.map((d) => d.key));
  const availablePool = pool.filter((d) => !existingKeys.has(d.key));

  const updateDim = (idx: number, patch: Partial<DimensionSpec>) => {
    const next = draft.dimensions.map((d, i) => (i === idx ? { ...d, ...patch } : d));
    const gates = patch.requires_fulltext
      ? draft.gates.filter((g) => g.dimension !== draft.dimensions[idx].key)
      : draft.gates;
    onChange({ ...draft, dimensions: next, gates });
  };

  const updateAnchor = (idx: number, level: string, text: string) => {
    const anchors = { ...draft.dimensions[idx].anchors };
    if (text.trim()) anchors[level] = text;
    else delete anchors[level];
    updateDim(idx, { anchors });
  };

  const removeDim = (idx: number) => {
    const key = draft.dimensions[idx].key;
    onChange({
      ...draft,
      dimensions: draft.dimensions.filter((_, i) => i !== idx),
      gates: draft.gates.filter((g) => g.dimension !== key),
    });
  };

  const addFromPool = (key: string) => {
    const item = pool.find((d) => d.key === key);
    if (!item) return;
    onChange({
      ...draft,
      dimensions: [...draft.dimensions, { ...item, weight: 15, anchors: { ...item.anchors } }],
    });
  };

  const addCustom = () => {
    const key = slugifyKey("custom", draft.dimensions.map((d) => d.key));
    onChange({
      ...draft,
      dimensions: [
        ...draft.dimensions,
        {
          key,
          label: "自定义维度",
          weight: 10,
          requires_fulltext: true,
          question: "这篇论文在该维度上的表现如何？",
          anchors: { "0": "完全不满足", "3": "基本满足但有局限", "5": "表现卓越且证据充分" },
        },
      ],
    });
  };

  const gateFor = (key: string) => draft.gates.find((g) => g.dimension === key)?.min_level ?? null;
  const setGate = (key: string, minLevel: number | null) => {
    const others = draft.gates.filter((g) => g.dimension !== key);
    onChange({ ...draft, gates: minLevel === null ? others : [...others, { dimension: key, min_level: minLevel }] });
  };

  return (
    <section className="query-block">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 8 }}>
        <h2 className="block-title" style={{ marginBottom: 0 }}>你想先读哪类论文？</h2>
        <span className="tag">拖动一项权重，其余各项按比例让出，合计始终 100%。下方预览即时显示名次变化。</span>
      </div>
      {draft.dimensions.map((dim, idx) => {
        const gate = gateFor(dim.key);
        return (
          <div className="pcard" key={dim.key} style={{ marginTop: 10 }}>
            <div className="row" style={{ gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <input
                className="field"
                aria-label={`维度 ${idx + 1} 名称`}
                style={{ maxWidth: 180, fontWeight: 600 }}
                value={dim.label}
                onChange={(e) => updateDim(idx, { label: e.target.value })}
              />
              <span className="tag">标识：{dim.key}</span>
              <WeightSlider name={`${dim.label} 权重`} value={dim.weight} max={100} hint={weightHint(dim, draft.levels_max)}
                onChange={(weight) => onChange(rebalanceWeight(draft, { kind: "dim", index: idx }, weight))} />
              <label className="tag" style={{ display: "flex", gap: 5, alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={dim.requires_fulltext}
                  onChange={(e) => updateDim(idx, { requires_fulltext: e.target.checked })}
                />
                需全文
              </label>
              {!dim.requires_fulltext && (
                <label className="tag" style={{ display: "flex", gap: 5, alignItems: "center" }}>
                  最低门槛
                  <select
                    className="field"
                    aria-label={`${dim.label} 最低门槛`}
                    style={{ width: 88 }}
                    value={gate === null ? "" : String(gate)}
                    onChange={(e) => setGate(dim.key, e.target.value === "" ? null : Number.parseInt(e.target.value, 10))}
                  >
                    <option value="">不设</option>
                    {[1, 2, 3, 4].map((lvl) => <option key={lvl} value={lvl}>≥ {lvl} 分</option>)}
                  </select>
                </label>
              )}
              <p className="rubric-hint">{weightHint(dim, draft.levels_max)}{dim.requires_fulltext ? "" : " " + gateHint(gate)}</p>
              {draft.dimensions.length > 1 && (
                <button type="button" className="ghost sm" onClick={() => removeDim(idx)}>移除</button>
              )}
            </div>
            <div className="form-row" style={{ marginTop: 8 }}>
              <label>评判问题</label>
              <input
                className="field"
                aria-label={`${dim.label} 评判问题`}
                value={dim.question}
                onChange={(e) => updateDim(idx, { question: e.target.value })}
              />
            </div>
            <div className="rubric-anchors">
              {(["0", "3", String(draft.levels_max)] as string[]).map((lvl) => (
                <label key={lvl} className="tag" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span>{lvl} 分锚点判据</span>
                  <input
                    className="field"
                    value={dim.anchors[lvl] ?? ""}
                    onChange={(e) => updateAnchor(idx, lvl, e.target.value)}
                    placeholder={`${lvl} 分代表什么水平`}
                  />
                </label>
              ))}
            </div>
          </div>
        );
      })}
      <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
        {availablePool.length > 0 && (
          <select
            className="field"
            aria-label="从标准维度库添加维度"
            style={{ maxWidth: 260 }}
            value=""
            onChange={(e) => { if (e.target.value) addFromPool(e.target.value); }}
          >
            <option value="">+ 从标准维度库添加…</option>
            {availablePool.map((item) => (
              <option key={item.key} value={item.key}>{item.label} — {item.question}</option>
            ))}
          </select>
        )}
        <button type="button" className="ghost sm" onClick={addCustom}>+ 新增自定义维度</button>
      </div>
    </section>
  );
}

function BibliometricsEditor({
  draft,
  venueCount,
  onChange,
}: {
  draft: RubricUpdateBody;
  venueCount: number;
  onChange: (next: RubricUpdateBody) => void;
}) {
  const { venue_impact: venue, citation_impact: cite } = draft.bibliometrics;
  const patchVenue = (patch: Partial<typeof venue>) =>
    onChange({ ...draft, bibliometrics: { ...draft.bibliometrics, venue_impact: { ...venue, ...patch } } });
  const patchCite = (patch: Partial<typeof cite>) =>
    onChange({ ...draft, bibliometrics: { ...draft.bibliometrics, citation_impact: { ...cite, ...patch } } });

  const oldGateYears = cite.min_citations_after_years?.[0] ?? 2;
  const oldGateMin = cite.min_citations_after_years?.[1] ?? 5;

  return (
    <section className="query-block">
      <h2 className="block-title">期刊影响因子与被引数（客观声誉维度 · 零模型费用）</h2>
      <p className="tag">
        由代码根据发表刊物、影响因子/分区和实际被引数确定性计算，避免大模型编造指标；任何修改保存后立即免费重算全部已有论文。
      </p>

      <div className="pcard" style={{ marginTop: 8 }}>
        <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <label style={{ display: "flex", gap: 6, alignItems: "center", fontWeight: 600 }}>
            <input
              type="checkbox"
              checked={venue.enabled}
              onChange={(e) => patchVenue({ enabled: e.target.checked, weight: e.target.checked ? (venue.weight || 10) : 0 })}
            />
            启用“期刊 / 会议影响力”计分
          </label>
          {venue.enabled && <WeightSlider name="期刊影响力权重" value={venue.weight} max={50}
            hint="调高：分区或影响因子高的期刊论文排得更靠前；调低：发在哪里对排名的影响变小。"
            onChange={(weight) => onChange(rebalanceWeight(draft, { kind: "venue", index: 0 }, weight))} />}
        </div>
        <div className="tag" style={{ marginTop: 6 }}>
          当前已录入 {venueCount} 条期刊/会议分级与影响因子记录。
          {" "}
          <a href={`${paths.settings}#venues`} onClick={(e) => { e.preventDefault(); navigate(`${paths.settings}#venues`); }}>
            去设置页导入或更新 CSV 清单
          </a>
        </div>
        <div className="row" style={{ gap: 12, marginTop: 8, flexWrap: "wrap" }}>
          <label className="tag rubric-venue-policy">
            预印本（arXiv / bioRxiv）策略
            <select
              className="field"
              style={{ width: 200 }}
              value={venue.preprint_policy}
              onChange={(e) => patchVenue({ preprint_policy: e.target.value as PreprintPolicy })}
            >
              <option value="exempt">豁免刊物分（不扣分，推荐）</option>
              <option value="baseline">给基准等级（2/5 分）</option>
              <option value="reject">一票否决（仅保留正式刊物）</option>
            </select>
          </label>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            最低影响因子硬门槛（可选）
            <input
              type="number"
              step="0.5"
              min="0"
              className="field"
              style={{ width: 90 }}
              placeholder="不限"
              value={venue.min_impact_factor ?? ""}
              onChange={(e) => patchVenue({ min_impact_factor: e.target.value === "" ? null : Math.max(0, Number.parseFloat(e.target.value)) })}
            />
          </label>
          <label className="tag rubric-venue-policy">
            允许分区硬门槛（可选）
            <input className="field" placeholder="Q1、CCF-A" key={venue.allowed_tiers.join("、")}
              defaultValue={venue.allowed_tiers.join("、")}
              onBlur={(event) => patchVenue({ allowed_tiers: [...new Set(event.target.value.split(/[,，、]/u).map((tier) => tier.trim()).filter(Boolean))] })} />
          </label>
        </div>
      </div>

      <div className="pcard" style={{ marginTop: 10 }}>
        <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <label style={{ display: "flex", gap: 6, alignItems: "center", fontWeight: 600 }}>
            <input
              type="checkbox"
              checked={cite.enabled}
              onChange={(e) => patchCite({ enabled: e.target.checked, weight: e.target.checked ? (cite.weight || 10) : 0 })}
            />
            启用“被引影响力”计分
          </label>
          {cite.enabled && <WeightSlider name="被引影响力权重" value={cite.weight} max={50}
            hint="调高：被引多的论文排得更靠前，新论文受保护期豁免；调低：被引次数对排名的影响变小。"
            onChange={(weight) => onChange(rebalanceWeight(draft, { kind: "cite", index: 0 }, weight))} />}
        </div>
        <div className="row" style={{ gap: 12, marginTop: 8, flexWrap: "wrap" }}>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            新论文保护期（天）
            <input
              type="number"
              min={0}
              max={3650}
              className="field"
              style={{ width: 88 }}
              value={cite.grace_days}
              onChange={(e) => patchCite({ grace_days: Math.max(0, Number.parseInt(e.target.value || "0", 10) || 0) })}
            />
          </label>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input
              type="checkbox"
              checked={cite.use_topic_citations}
              onChange={(e) => patchCite({ use_topic_citations: e.target.checked })}
            />
            叠加“本课题内被高频共引”加分（精准识别细分奠基作）
          </label>
        </div>
        <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input
              type="checkbox"
              checked={cite.min_citations_after_years !== null}
              onChange={(e) => patchCite({ min_citations_after_years: e.target.checked ? [oldGateYears, oldGateMin] : null })}
            />
            启用低引旧文硬过滤：发表满
          </label>
          {cite.min_citations_after_years !== null && (
            <>
              <input
                type="number"
                min={1}
                max={20}
                className="field"
                style={{ width: 64 }}
                value={oldGateYears}
                onChange={(e) => patchCite({ min_citations_after_years: [Math.max(1, Number.parseInt(e.target.value || "2", 10) || 2), oldGateMin] })}
              />
              <span className="tag">年且总被引少于</span>
              <input
                type="number"
                min={1}
                max={500}
                className="field"
                style={{ width: 72 }}
                value={oldGateMin}
                onChange={(e) => patchCite({ min_citations_after_years: [oldGateYears, Math.max(1, Number.parseInt(e.target.value || "5", 10) || 5)] })}
              />
              <span className="tag">次（且课题内零共引）时直接不推送</span>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function ExclusionsEditor({ draft, onChange }: { draft: RubricUpdateBody; onChange: (next: RubricUpdateBody) => void }) {
  const update = (idx: number, patch: Partial<ExclusionRuleSpec>) =>
    onChange({ ...draft, exclusions: draft.exclusions.map((r, i) => (i === idx ? { ...r, ...patch } : r)) });

  const add = () => {
    const key = slugifyKey("exclude", draft.exclusions.map((r) => r.key));
    onChange({
      ...draft,
      exclusions: [
        ...draft.exclusions,
        { key, label: "排除条件", condition: "", requires_fulltext: true },
      ],
    });
  };

  return (
    <section className="query-block">
      <h2 className="block-title">硬性一票否决项（可选）</h2>
      <p className="tag">模型只有在论文原文中找到逐字匹配的证据（Quote 核验通过）时才会触发一票否决，避免误杀。</p>
      {draft.exclusions.map((rule, idx) => (
        <div className="pcard" key={rule.key} style={{ marginTop: 8 }}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <input
              className="field"
              style={{ maxWidth: 180 }}
              placeholder="简短名称，如：私有数据"
              value={rule.label}
              onChange={(e) => update(idx, { label: e.target.value })}
            />
            <input
              className="field"
              style={{ flex: 1, minWidth: 220 }}
              placeholder="具体触发条件，如：仅使用未公开临床私有数据且无法复现"
              value={rule.condition}
              onChange={(e) => update(idx, { condition: e.target.value })}
            />
            <label className="tag" style={{ display: "flex", gap: 4, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={rule.requires_fulltext}
                onChange={(e) => update(idx, { requires_fulltext: e.target.checked })}
              />
              需全文确认
            </label>
            <button
              type="button"
              className="ghost sm"
              onClick={() => onChange({ ...draft, exclusions: draft.exclusions.filter((_, i) => i !== idx) })}
            >
              删除
            </button>
          </div>
        </div>
      ))}
      <div style={{ marginTop: 8 }}>
        <button type="button" className="ghost sm" onClick={add}>+ 添加硬性排除条件</button>
      </div>
    </section>
  );
}

function TiersEditor({ draft, onChange }: { draft: RubricUpdateBody; onChange: (next: RubricUpdateBody) => void }) {
  const setTier = (key: string, score: number) =>
    onChange({
      ...draft,
      tiers: draft.tiers.map((t) => (t.key === key ? { ...t, min_score: Math.min(100, Math.max(0, score)) } : t)),
    });
  return (
    <section className="query-block">
      <h2 className="block-title">分档分数线</h2>
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        {draft.tiers.filter((t) => t.min_score > 0 || t.key !== "drop").map((tier) => (
          <label key={tier.key} className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }} title={tierHint(tier.label)}>
            {tier.label}（≥ 分）
            <input
              type="number"
              min={1}
              max={100}
              className="field"
              style={{ width: 72 }}
              value={tier.min_score}
              onChange={(e) => setTier(tier.key, Number.parseInt(e.target.value || "0", 10) || 0)}
            />
          </label>
        ))}
        <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }} title={provisionalHint()}>
          只有摘要时的提醒线（≥ 分）
          <input
            type="number"
            min={1}
            max={100}
            className="field"
            style={{ width: 72 }}
            value={draft.provisional.min_score}
            onChange={(e) => onChange({ ...draft, provisional: { ...draft.provisional, min_score: Math.min(100, Math.max(0, Number.parseInt(e.target.value || "0", 10) || 0)) } })}
          />
        </label>
      </div>
      <ul className="rubric-hints">
        {draft.tiers.filter((t) => t.key !== "drop").map((tier) => <li key={tier.key}>{tierHint(tier.label)}</li>)}
        <li>{provisionalHint()}</li>
      </ul>
    </section>
  );
}

export function RubricTab({ topicId, active, onChanged }: { topicId: string; active: boolean; onChanged: () => void }) {
  const toast = useToast();
  const requireModel = useModelSetup();
  const [loaded, reload] = useAsync(() => Promise.all([rubricApi.topicRubric(topicId), rubricApi.catalog()]), [topicId]);
  const [view, setView] = useState<TopicRubricView | null>(null);
  const [draft, setDraft] = useState<RubricUpdateBody | null>(null);
  const [busy, setBusy] = useState<"save" | "reassess" | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);

  useEffect(() => {
    if (loaded.state === "ready") {
      setView(loaded.data[0]);
      setDraft(toUpdateBody(loaded.data[0].rubric));
    }
  }, [loaded]);

  if (loaded.state === "loading" && !draft) return <div className="view-msg"><Wait>正在读取评分准则…</Wait></div>;
  if (loaded.state === "error" && !draft) {
    return <div className="view-msg">{loaded.message} <button className="ghost sm" onClick={reload}>重试</button></div>;
  }
  if (!view || !draft || loaded.state !== "ready") return null;

  const catalog = loaded.data[1];
  const sum = totalWeight(draft);
  const validationError = validateRubricDraft(draft);
  const changeKind = rubricChangeKind(view.rubric, draft);
  const edit = (next: RubricUpdateBody) => { setDraft(normalizeWeights(next)); setNote(null); };

  const save = async () => {
    const invalid = validateRubricDraft(draft);
    if (invalid) {
      setNote({ text: invalid, bad: true });
      return;
    }
    setBusy("save");
    setNote(null);
    try {
      const res = await rubricApi.saveTopicRubric(topicId, draft);
      setView(res.view);
      setDraft(toUpdateBody(res.view.rubric));
      toast("评分准则已保存");
      if (res.semantic_changed) {
        setNote({
          bad: false,
          text: "已保存新维度定义：之后发现的论文按新准则评估。已有论文不会自动花钱重评，如需统一排名可在下方确认重评。",
        });
      } else if (res.rescored > 0) {
        setNote({
          bad: false,
          text: `已保存并在本地零费用重算 ${res.rescored} 条评估记录，阅读路线与推荐排序已即时更新。`,
        });
      } else {
        setNote({ bad: false, text: "评分准则已保存，没有需要重算的论文。" });
      }
      onChanged();
    } catch (cause) {
      setNote({ text: cause instanceof Error ? cause.message : "保存失败", bad: true });
    } finally {
      setBusy(null);
    }
  };

  const queueReassess = async () => {
    setBusy("reassess");
    setNote(null);
    try {
      const { queued } = await rubricApi.reassessTopic(topicId);
      toast(queued > 0 ? `已排队重评 ${queued} 篇论文` : "没有需要重评的论文");
      reload();
      onChanged();
    } catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "assess", () => void queueReassess());
      else setNote({ text: cause instanceof Error ? cause.message : "提交重评失败", bad: true });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="rubric-layout">
      {active && <RankingPreview topicId={topicId} draft={draft} />}
      <div className="rubric-editor">
      {view.shared_with.length > 0 && (
        <p className="tag">
          当前与课题“{view.shared_with.join("、")}”共用默认评分准则；保存修改后会自动为本课题生成独立评分准则，不影响其他课题。
        </p>
      )}

      <PresetsBar
        catalog={catalog}
        onApply={(next, name) => {
          setDraft(next);
          setNote({ bad: false, text: `已载入“${name}”模板，检查无误后点底部“保存评分准则”生效。` });
        }}
      />

      <DimensionsEditor draft={draft} pool={catalog.dimension_pool} onChange={edit} />

      <BibliometricsEditor draft={draft} venueCount={view.venue_count} onChange={edit} />

      <ExclusionsEditor draft={draft} onChange={edit} />

      <TiersEditor draft={draft} onChange={edit} />

      <div className="pcard" style={{ marginTop: 14 }}>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div>
            <b>权重合计：{sum} / 100%</b>
            {changeKind && <span className="tag" style={{ marginLeft: 10 }}>
              {changeKind === "semantic" ? "保存后，旧论文不会自动重评" : "保存时可用已有评估零费用重算"}
            </span>}
          </div>
        </div>
        <div className={`hint-line${note?.bad || validationError ? " bad" : ""}`} role={note?.bad ? "alert" : "status"}>
          {validationError ?? note?.text}
        </div>
        <div className="dialog-actions" style={{ justifyContent: "flex-start", marginTop: 8 }}>
          <button type="button" className="primary" disabled={busy !== null || validationError !== null} onClick={() => void save()}>
            {busy === "save" ? <Wait inButton>正在保存…</Wait> : "保存评分准则"}
          </button>
          <button
            type="button"
            className="ghost"
            disabled={busy !== null}
            onClick={() => { setDraft(toUpdateBody(view.rubric)); setNote(null); }}
          >
            还原未保存修改
          </button>
        </div>
      </div>

      {view.reassess.papers > 0 && (
        <section className="query-block" style={{ marginTop: 16 }}>
          <h2 className="block-title">按新维度重评已有论文</h2>
          <p className="tag">
            本课题有 {view.reassess.papers} 篇已通过初筛的论文尚未在当前维度定义下评估
            {view.reassess.estimated_usd !== null ? `，预计模型费用约 ${money(view.reassess.estimated_usd)}` : "（尚无历史评估单价，暂无法估算金额）"}。
          </p>
          <button type="button" className="ghost" disabled={busy !== null} onClick={() => void queueReassess()}>
            {busy === "reassess" ? <Wait inButton>正在排队…</Wait> : `确认重评这 ${view.reassess.papers} 篇论文`}
          </button>
        </section>
      )}
      </div>
    </div>
  );
}
