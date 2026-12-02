import { useEffect, useState } from "react";
import { useI18n } from "../i18n";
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
  const { msg } = useI18n();
  return (
    <label className="rubric-weight" title={hint}>
      <span>{msg.topicRubric.weightLabel}</span>
      <input type="range" aria-label={name} aria-valuetext={`${value}%`} aria-description={hint} min={1} max={max}
        value={value} onChange={(event) => onChange(event.target.valueAsNumber)} />
      <span className="rubric-weight-value">{value}%</span>
    </label>
  );
}

function PresetsBar({ catalog, onApply }: { catalog: RubricCatalogView; onApply: (next: RubricUpdateBody, name: string) => void }) {
  const { msg } = useI18n();
  const r = msg.topicRubric;
  return (
    <section className="query-block">
      <h2 className="block-title">{r.presetsTitle}</h2>
      <p className="tag">{r.presetsDesc}</p>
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
  const { ui, msg, t } = useI18n();
  const r = msg.topicRubric;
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
          label: r.defaultCustomLabel,
          weight: 10,
          requires_fulltext: true,
          question: r.defaultCustomQuestion,
          anchors: { "0": r.anchor0, "3": r.anchor3, "5": r.anchor5 },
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
        <h2 className="block-title" style={{ marginBottom: 0 }}>{r.dimsHeaderTitle}</h2>
        <span className="tag">{r.dimsHeaderDesc}</span>
      </div>
      {draft.dimensions.map((dim, idx) => {
        const gate = gateFor(dim.key);
        return (
          <div className="pcard" key={dim.key} style={{ marginTop: 10 }}>
            <div className="row" style={{ gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <input
                className="field"
                aria-label={t(r.dimNameAria, { n: idx + 1 })}
                style={{ maxWidth: 180, fontWeight: 600 }}
                value={dim.label}
                onChange={(e) => updateDim(idx, { label: e.target.value })}
              />
              <span className="tag">{t(r.dimKeyPrefix, { key: dim.key })}</span>
              <WeightSlider name={t(r.dimWeightAria, { label: dim.label })} value={dim.weight} max={100} hint={weightHint(dim, draft.levels_max, ui)}
                onChange={(weight) => onChange(rebalanceWeight(draft, { kind: "dim", index: idx }, weight))} />
              <label className="tag" style={{ display: "flex", gap: 5, alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={dim.requires_fulltext}
                  onChange={(e) => updateDim(idx, { requires_fulltext: e.target.checked })}
                />
                {r.requiresFulltext}
              </label>
              {!dim.requires_fulltext && (
                <label className="tag" style={{ display: "flex", gap: 5, alignItems: "center" }}>
                  {r.minGate}
                  <select
                    className="field"
                    aria-label={`${dim.label} ${r.minGate}`}
                    style={{ width: 88 }}
                    value={gate === null ? "" : String(gate)}
                    onChange={(e) => setGate(dim.key, e.target.value === "" ? null : Number.parseInt(e.target.value, 10))}
                  >
                    <option value="">{r.noGateOption}</option>
                    {[1, 2, 3, 4].map((lvl) => <option key={lvl} value={lvl}>{t(r.gateLevelOption, { lvl })}</option>)}
                  </select>
                </label>
              )}
              <p className="rubric-hint">{weightHint(dim, draft.levels_max, ui)}{dim.requires_fulltext ? "" : " " + gateHint(gate, ui)}</p>
              {draft.dimensions.length > 1 && (
                <button type="button" className="ghost sm" onClick={() => removeDim(idx)}>{r.removeBtn}</button>
              )}
            </div>
            <div className="form-row" style={{ marginTop: 8 }}>
              <label>{r.judgeQuestionLabel}</label>
              <input
                className="field"
                aria-label={t(r.judgeQuestionAria, { label: dim.label })}
                value={dim.question}
                onChange={(e) => updateDim(idx, { question: e.target.value })}
              />
            </div>
            <div className="rubric-anchors">
              {(["0", "3", String(draft.levels_max)] as string[]).map((lvl) => (
                <label key={lvl} className="tag" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span>{t(r.anchorScoreLabel, { lvl })}</span>
                  <input
                    className="field"
                    value={dim.anchors[lvl] ?? ""}
                    onChange={(e) => updateAnchor(idx, lvl, e.target.value)}
                    placeholder={t(r.anchorScorePlaceholder, { lvl })}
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
            aria-label={r.addPoolAria}
            style={{ maxWidth: 260 }}
            value=""
            onChange={(e) => { if (e.target.value) addFromPool(e.target.value); }}
          >
            <option value="">{r.addPoolOption}</option>
            {availablePool.map((item) => (
              <option key={item.key} value={item.key}>{item.label} — {item.question}</option>
            ))}
          </select>
        )}
        <button type="button" className="ghost sm" onClick={addCustom}>{r.addCustomDimBtn}</button>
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
  const { ui, msg, t } = useI18n();
  const r = msg.topicRubric;
  const { venue_impact: venue, citation_impact: cite } = draft.bibliometrics;
  const patchVenue = (patch: Partial<typeof venue>) =>
    onChange({ ...draft, bibliometrics: { ...draft.bibliometrics, venue_impact: { ...venue, ...patch } } });
  const patchCite = (patch: Partial<typeof cite>) =>
    onChange({ ...draft, bibliometrics: { ...draft.bibliometrics, citation_impact: { ...cite, ...patch } } });

  const oldGateYears = cite.min_citations_after_years?.[0] ?? 2;
  const oldGateMin = cite.min_citations_after_years?.[1] ?? 5;
  const tierJoiner = ui === "en" ? ", " : "、";

  return (
    <section className="query-block">
      <h2 className="block-title">{r.bibTitle}</h2>
      <p className="tag">{r.bibDesc}</p>

      <div className="pcard" style={{ marginTop: 8 }}>
        <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <label style={{ display: "flex", gap: 6, alignItems: "center", fontWeight: 600 }}>
            <input
              type="checkbox"
              checked={venue.enabled}
              onChange={(e) => patchVenue({ enabled: e.target.checked, weight: e.target.checked ? (venue.weight || 10) : 0 })}
            />
            {r.enableVenueImpact}
          </label>
          {venue.enabled && <WeightSlider name={r.venueWeightAria} value={venue.weight} max={50}
            hint={r.venueWeightHint}
            onChange={(weight) => onChange(rebalanceWeight(draft, { kind: "venue", index: 0 }, weight))} />}
        </div>
        <div className="tag" style={{ marginTop: 6 }}>
          {t(r.venueCountDesc, { count: venueCount })}
          {" "}
          <a href={`${paths.settings}#venues`} onClick={(e) => { e.preventDefault(); navigate(`${paths.settings}#venues`); }}>
            {r.venueManageLink}
          </a>
        </div>
        <div className="row" style={{ gap: 12, marginTop: 8, flexWrap: "wrap" }}>
          <label className="tag rubric-venue-policy">
            {r.preprintPolicyLabel}
            <select
              className="field"
              style={{ width: 200 }}
              value={venue.preprint_policy}
              onChange={(e) => patchVenue({ preprint_policy: e.target.value as PreprintPolicy })}
            >
              <option value="exempt">{r.preprintExempt}</option>
              <option value="baseline">{r.preprintBaseline}</option>
              <option value="reject">{r.preprintReject}</option>
            </select>
          </label>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            {r.minIfLabel}
            <input
              type="number"
              step="0.5"
              min="0"
              className="field"
              style={{ width: 90 }}
              placeholder={r.unlimitedPlaceholder}
              value={venue.min_impact_factor ?? ""}
              onChange={(e) => patchVenue({ min_impact_factor: e.target.value === "" ? null : Math.max(0, Number.parseFloat(e.target.value)) })}
            />
          </label>
          <label className="tag rubric-venue-policy">
            {r.allowedTiersLabel}
            <input className="field" placeholder={r.allowedTiersPlaceholder} key={venue.allowed_tiers.join(tierJoiner)}
              defaultValue={venue.allowed_tiers.join(tierJoiner)}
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
            {r.enableCiteImpact}
          </label>
          {cite.enabled && <WeightSlider name={r.citeWeightAria} value={cite.weight} max={50}
            hint={r.citeWeightHint}
            onChange={(weight) => onChange(rebalanceWeight(draft, { kind: "cite", index: 0 }, weight))} />}
        </div>
        <div className="row" style={{ gap: 12, marginTop: 8, flexWrap: "wrap" }}>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            {r.graceDaysLabel}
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
            {r.useTopicCitationsLabel}
          </label>
        </div>
        <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
          <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input
              type="checkbox"
              checked={cite.min_citations_after_years !== null}
              onChange={(e) => patchCite({ min_citations_after_years: e.target.checked ? [oldGateYears, oldGateMin] : null })}
            />
            {r.lowCiteGatePrefix}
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
              <span className="tag">{r.lowCiteGateYears}</span>
              <input
                type="number"
                min={1}
                max={500}
                className="field"
                style={{ width: 72 }}
                value={oldGateMin}
                onChange={(e) => patchCite({ min_citations_after_years: [oldGateYears, Math.max(1, Number.parseInt(e.target.value || "5", 10) || 5)] })}
              />
              <span className="tag">{r.lowCiteGateSuffix}</span>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function ExclusionsEditor({ draft, onChange }: { draft: RubricUpdateBody; onChange: (next: RubricUpdateBody) => void }) {
  const { msg } = useI18n();
  const r = msg.topicRubric;
  const update = (idx: number, patch: Partial<ExclusionRuleSpec>) =>
    onChange({ ...draft, exclusions: draft.exclusions.map((rule, i) => (i === idx ? { ...rule, ...patch } : rule)) });

  const add = () => {
    const key = slugifyKey("exclude", draft.exclusions.map((rule) => rule.key));
    onChange({
      ...draft,
      exclusions: [
        ...draft.exclusions,
        { key, label: r.defaultExcludeLabel, condition: "", requires_fulltext: true },
      ],
    });
  };

  return (
    <section className="query-block">
      <h2 className="block-title">{r.exclusionsTitle}</h2>
      <p className="tag">{r.exclusionsDesc}</p>
      {draft.exclusions.map((rule, idx) => (
        <div className="pcard" key={rule.key} style={{ marginTop: 8 }}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <input
              className="field"
              style={{ maxWidth: 180 }}
              placeholder={r.excludeNamePlaceholder}
              value={rule.label}
              onChange={(e) => update(idx, { label: e.target.value })}
            />
            <input
              className="field"
              style={{ flex: 1, minWidth: 220 }}
              placeholder={r.excludeCondPlaceholder}
              value={rule.condition}
              onChange={(e) => update(idx, { condition: e.target.value })}
            />
            <label className="tag" style={{ display: "flex", gap: 4, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={rule.requires_fulltext}
                onChange={(e) => update(idx, { requires_fulltext: e.target.checked })}
              />
              {r.excludeRequireFulltext}
            </label>
            <button
              type="button"
              className="ghost sm"
              onClick={() => onChange({ ...draft, exclusions: draft.exclusions.filter((_, i) => i !== idx) })}
            >
              {msg.common.delete}
            </button>
          </div>
        </div>
      ))}
      <div style={{ marginTop: 8 }}>
        <button type="button" className="ghost sm" onClick={add}>{r.addExclusionBtn}</button>
      </div>
    </section>
  );
}

function TiersEditor({ draft, onChange }: { draft: RubricUpdateBody; onChange: (next: RubricUpdateBody) => void }) {
  const { ui, msg, t } = useI18n();
  const r = msg.topicRubric;
  const setTier = (key: string, score: number) =>
    onChange({
      ...draft,
      tiers: draft.tiers.map((tier) => (tier.key === key ? { ...tier, min_score: Math.min(100, Math.max(0, score)) } : tier)),
    });
  return (
    <section className="query-block">
      <h2 className="block-title">{r.tiersTitle}</h2>
      <div className="row" style={{ gap: 14, flexWrap: "wrap" }}>
        {draft.tiers.filter((item) => item.min_score > 0 || item.key !== "drop").map((tier) => (
          <label key={tier.key} className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }} title={tierHint(tier.label, ui)}>
            {t(r.tierMinScoreLabel, { label: tier.label })}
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
        <label className="tag" style={{ display: "flex", gap: 6, alignItems: "center" }} title={provisionalHint(ui)}>
          {r.provisionalMinScoreLabel}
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
        {draft.tiers.filter((item) => item.key !== "drop").map((tier) => <li key={tier.key}>{tierHint(tier.label, ui)}</li>)}
        <li>{provisionalHint(ui)}</li>
      </ul>
    </section>
  );
}

export function RubricTab({ topicId, active, onChanged }: { topicId: string; active: boolean; onChanged: () => void }) {
  const { ui, msg, t } = useI18n();
  const r = msg.topicRubric;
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

  if (loaded.state === "loading" && !draft) return <div className="view-msg"><Wait>{r.loadingRubric}</Wait></div>;
  if (loaded.state === "error" && !draft) {
    return <div className="view-msg">{loaded.message} <button className="ghost sm" onClick={reload}>{msg.common.retry}</button></div>;
  }
  if (!view || !draft || loaded.state !== "ready") return null;

  const catalog = loaded.data[1];
  const sum = totalWeight(draft);
  const validationError = validateRubricDraft(draft, ui);
  const changeKind = rubricChangeKind(view.rubric, draft);
  const edit = (next: RubricUpdateBody) => { setDraft(normalizeWeights(next)); setNote(null); };

  const save = async () => {
    const invalid = validateRubricDraft(draft, ui);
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
      toast(r.savedToast);
      if (res.semantic_changed) {
        setNote({ bad: false, text: r.savedSemanticNote });
      } else if (res.rescored > 0) {
        setNote({ bad: false, text: t(r.savedRescoredNote, { count: res.rescored }) });
      } else {
        setNote({ bad: false, text: r.savedNoRescoreNote });
      }
      onChanged();
    } catch (cause) {
      setNote({ text: cause instanceof Error ? cause.message : r.saveFailed, bad: true });
    } finally {
      setBusy(null);
    }
  };

  const queueReassess = async () => {
    setBusy("reassess");
    setNote(null);
    try {
      const { queued } = await rubricApi.reassessTopic(topicId);
      toast(queued > 0 ? t(r.reassessQueuedToast, { queued }) : r.reassessNoneToast);
      reload();
      onChanged();
    } catch (cause) {
      const task = missingModel(cause);
      if (task !== null) requireModel(task || "assess", () => void queueReassess());
      else setNote({ text: cause instanceof Error ? cause.message : r.reassessFailed, bad: true });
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
          {t(r.sharedWithNote, { topics: view.shared_with.join(r.sharedJoiner) })}
        </p>
      )}

      <PresetsBar
        catalog={catalog}
        onApply={(next, name) => {
          setDraft(next);
          setNote({ bad: false, text: t(r.presetAppliedNote, { name }) });
        }}
      />

      <DimensionsEditor draft={draft} pool={catalog.dimension_pool} onChange={edit} />

      <BibliometricsEditor draft={draft} venueCount={view.venue_count} onChange={edit} />

      <ExclusionsEditor draft={draft} onChange={edit} />

      <TiersEditor draft={draft} onChange={edit} />

      <div className="pcard" style={{ marginTop: 14 }}>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div>
            <b>{t(r.weightSumLabel, { sum })}</b>
            {changeKind && <span className="tag" style={{ marginLeft: 10 }}>
              {changeKind === "semantic" ? r.semanticChangeNote : r.policyChangeNote}
            </span>}
          </div>
        </div>
        <div className={`hint-line${note?.bad || validationError ? " bad" : ""}`} role={note?.bad ? "alert" : "status"}>
          {validationError ?? note?.text}
        </div>
        <div className="dialog-actions" style={{ justifyContent: "flex-start", marginTop: 8 }}>
          <button type="button" className="primary" disabled={busy !== null || validationError !== null} onClick={() => void save()}>
            {busy === "save" ? <Wait inButton>{r.savingBtn}</Wait> : r.saveRubricBtn}
          </button>
          <button
            type="button"
            className="ghost"
            disabled={busy !== null}
            onClick={() => { setDraft(toUpdateBody(view.rubric)); setNote(null); }}
          >
            {r.resetBtn}
          </button>
        </div>
      </div>

      {view.reassess.papers > 0 && (
        <section className="query-block" style={{ marginTop: 16 }}>
          <h2 className="block-title">{r.reassessTitle}</h2>
          <p className="tag">
            {t(r.reassessDesc, {
              papers: view.reassess.papers,
              costPart: view.reassess.estimated_usd !== null ? t(r.reassessCostApprox, { amount: money(view.reassess.estimated_usd, ui) }) : r.reassessCostUnknown,
            })}
          </p>
          <button type="button" className="ghost" disabled={busy !== null} onClick={() => void queueReassess()}>
            {busy === "reassess" ? <Wait inButton>{r.reassessQueuingBtn}</Wait> : t(r.reassessConfirmBtn, { papers: view.reassess.papers })}
          </button>
        </section>
      )}
      </div>
    </div>
  );
}
