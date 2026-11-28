import { ArrowUpRight, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "./api";
import { ConceptStance } from "./ConceptStance";
import type { GuideConcept } from "./guidance";
import { doiUrl, type Identified } from "./identify";
import { kindLabel, ROLE_LABEL, translation, type PaperConceptState } from "./knowledgeBase";
import { paths } from "./router";
import type { PaperCitationItem, ReferenceAlias } from "./topicExport";
import { AuthorQuote, ModelText, SpaLink, useToast } from "./ui";

export type ActiveTip =
  | { kind: "concept"; conceptId: string; rect: { left: number; top: number; bottom: number } }
  | { kind: "citation"; refPos: string; rect: { left: number; top: number; bottom: number } };

function clampTip(rect: { left: number; top: number; bottom: number }) {
  const width = 340;
  const left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
  const nearBottom = rect.bottom + 240 > window.innerHeight && rect.top > 240;
  return nearBottom
    ? { left, bottom: Math.max(8, window.innerHeight - rect.top + 6) }
    : { left, top: Math.min(rect.bottom + 6, Math.max(8, window.innerHeight - 180)) };
}

export function identifiedFromAliases(aliases: readonly ReferenceAlias[]): Identified | null {
  const doi = aliases.find((a) => a.scheme === "doi" && a.value);
  if (doi) return { kind: "doi", value: doi.value };
  const arxiv = aliases.find((a) => a.scheme === "arxiv" && a.value);
  if (arxiv) return { kind: "arxiv", value: arxiv.value };
  return null;
}

export function ConceptTip({
  tip,
  concepts,
  guideConcepts,
  citations,
  onJumpPage,
  onChanged,
  onClose,
}: {
  tip: ActiveTip;
  concepts: ReadonlyMap<string, PaperConceptState>;
  guideConcepts: ReadonlyMap<string, GuideConcept>;
  citations: ReadonlyMap<string, PaperCitationItem>;
  onJumpPage: (page: number, quote: string | null) => void;
  onChanged: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    const onDown = (event: MouseEvent) => {
      if (!(event.target as Element | null)?.closest(".tip")) onClose();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const pos = clampTip(tip.rect);

  if (tip.kind === "concept") {
    const concept = concepts.get(tip.conceptId);
    if (!concept) return null;
    const zh = translation(concept);
    const g = guideConcepts.get(concept.concept_id) ?? guideConcepts.get(concept.root_id);
    return (
      <div className="tip" style={pos} role="dialog" aria-label={concept.name}>
        <div className="zhname">
          {concept.name}
          {zh && <span className="z" style={{ marginLeft: 6, color: "var(--muted)", fontWeight: 400 }}>{zh}</span>}
        </div>
        <div className="row" style={{ marginTop: 4, gap: 6 }}>
          <span className="role">{ROLE_LABEL[concept.role]}</span>
          <span className="role">{kindLabel(concept.kind)}</span>
        </div>
        {concept.definition && (
          <div style={{ marginTop: 8 }}>
            <AuthorQuote quote={concept.definition.quote} page={concept.definition.page}
              onJump={() => { onJumpPage(concept.definition!.page, concept.definition!.quote); onClose(); }} />
          </div>
        )}
        {!concept.definition && g && (
          <div style={{ marginTop: 8 }}>
            <ModelText text={g.explanation.text} kind={g.explanation.inference ? "inferred" : "model"} />
          </div>
        )}
        {concept.other_papers && concept.other_papers.length > 0 && (
          <div className="tag" style={{ marginTop: 8 }}>
            也见于：{" "}
            {concept.other_papers.map((item, idx) => (
              <span key={item.paper_id}>
                {idx > 0 && " · "}
                <SpaLink className="link" href={paths.paper(item.paper_id)}>{item.title}</SpaLink>
              </span>
            ))}
          </div>
        )}
        <div className="tip-foot">
          <ConceptStance conceptId={concept.concept_id} status={concept.status} name={concept.name} onChanged={onChanged} />
        </div>
      </div>
    );
  }

  const citation = citations.get(tip.refPos);
  if (!citation) return null;
  const doi = citation.citation.cited_aliases.find((a) => a.scheme === "doi")?.value;
  const identifiable = !citation.cited_paper_id ? identifiedFromAliases(citation.citation.cited_aliases) : null;

  const add = async () => {
    if (!identifiable || adding) return;
    setAdding(true);
    try {
      await api.addPaper(identifiable);
      toast("已加入文库");
      onChanged();
      onClose();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "加入文库失败");
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="tip" style={pos} role="dialog" aria-label={`参考文献 [${tip.refPos}]`}>
      <div className="zhname">
        <span className="tag" style={{ marginRight: 6 }}>[{tip.refPos}]</span>
        {citation.cited_title ?? citation.citation.cited_title ?? "参考文献"}
      </div>
      <p className="tag" style={{ marginTop: 6, lineHeight: 1.5 }}>{citation.citation.raw_text}</p>
      {citation.note_excerpt && (
        <div className="tag" style={{ marginTop: 6 }}>
          <span className="badge b-user">笔记</span> {citation.note_excerpt}
        </div>
      )}
      <div className="tip-foot">
        {citation.cited_reading_status && (
          <span className="tag">
            {citation.cited_reading_status === "read" ? "已读" : citation.cited_reading_status === "reading" ? "在读" : "已在库"}
          </span>
        )}
        {citation.cited_paper_id && (
          <SpaLink className="link" href={paths.paper(citation.cited_paper_id)}>
            在文库中打开 <ArrowUpRight size={12} aria-hidden />
          </SpaLink>
        )}
        {identifiable && (
          <button type="button" className="ghost sm" disabled={adding} onClick={() => void add()}>
            <Plus size={12} aria-hidden />{adding ? "加入中…" : "加入文库"}
          </button>
        )}
        {doi && (
          <a className="link" href={doiUrl(doi)} target="_blank" rel="noopener noreferrer">
            DOI <ArrowUpRight size={12} aria-hidden />
          </a>
        )}
      </div>
    </div>
  );
}
