import { api } from "../api";
import { paths } from "../router";
import { relationPhrase, type ReadingMemory, type ReadingRelation } from "../topicExport";
import type { AssessmentEntry, PaperView } from "../types";
import { AuthorQuote, ModelText, SpaLink, UserText } from "../ui";
import { useAsync } from "../useAsync";
import type { useGuide } from "../useGuide";
import { MetadataPrompt } from "./Metadata";
import { PersonalGuide, type JumpQuote } from "./PersonalGuide";

const READING_BADGE: Record<string, string> = {
  queued: "待读",
  reading: "在读",
  read: "已读",
  abandoned: "放弃",
};

function encodeDoiPath(doi: string): string {
  return doi.split("/").map(encodeURIComponent).join("/");
}

function ScoreLine({ entry }: { entry: AssessmentEntry }) {
  const notes = [
    entry.provisional && "只读了摘要，临时分",
    entry.undetermined.length > 0 && `无法判断：${entry.undetermined.join("、")}`,
    entry.stale && "旧标准下的结果",
  ].filter(Boolean);
  return (
    <div className="row" style={{ marginTop: 0 }}>
      <span className="score" style={{ fontSize: 16 }}>{entry.score}</span>
      <span className="lvl">{entry.tier_label}</span>
      <span className="tag">{entry.topic_name}{notes.length ? ` · ${notes.join(" · ")}` : ""}</span>
    </div>
  );
}

function RelationCard({ paperId, item, onJump }: { paperId: string; item: ReadingRelation; onJump: JumpQuote }) {
  const ownEvidence = item.relation.paper_a === paperId ? item.relation.evidence_a : item.relation.evidence_b;
  const otherEvidence = item.relation.paper_a === paperId ? item.relation.evidence_b : item.relation.evidence_a;
  const statusText = READING_BADGE[item.paper.reading_status] ?? "";
  return (
    <div className="step done" style={{ marginTop: 8 }}>
      <div className="row" style={{ marginTop: 0, gap: 6, flexWrap: "wrap" }}>
        <span className="badge b-state">{relationPhrase(item.relation.kind, item.direction)}</span>
        {statusText && <span className="tag">{statusText}</span>}
        <SpaLink className="link" href={paths.paper(item.paper.paper_id)}>{item.paper.title}</SpaLink>
      </div>
      <ModelText text={item.relation.explanation} />
      <AuthorQuote quote={ownEvidence.quote} page={ownEvidence.page} label="本文原话 · 已核验"
        onJump={() => onJump({ page: ownEvidence.page, quote: ownEvidence.quote })} />
      <AuthorQuote quote={otherEvidence.quote} page={otherEvidence.page} label="对方论文原话" />
      {item.note && (
        <>
          <div className="lbl"><span className="badge b-user">你</span>你在那篇写过</div>
          <UserText text={item.note.text + (item.note.truncated ? "…" : "")} />
        </>
      )}
    </div>
  );
}

function ReadingMemoryBox({ paperId, onJump }: { paperId: string; onJump: JumpQuote }) {
  const [state] = useAsync((signal?: AbortSignal) => api.readingMemory(paperId, signal), [paperId]);
  if (state.state !== "ready") return null;
  const memory: ReadingMemory = state.data;
  const cites = memory.citations.filter((item) => item.cites.length > 0);
  const citedBy = memory.citations.filter((item) => item.cited_by.length > 0);
  if (memory.relations.length === 0 && cites.length === 0 && citedBy.length === 0) return null;

  return (
    <div className="sec">
      <h4>和你读过的论文</h4>
      {memory.relations.map((item) => <RelationCard key={item.relation.id} paperId={paperId} item={item} onJump={onJump} />)}
      {cites.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <div className="tag">本文引用了你文库里的 {cites.length} 篇：</div>
          <ul className="list" style={{ marginTop: 4 }}>
            {cites.map((item) => (
              <li key={`cites-${item.paper.paper_id}`}>
                <SpaLink className="link" href={paths.paper(item.paper.paper_id)}>{item.paper.title}</SpaLink>
                {READING_BADGE[item.paper.reading_status] && <span className="tag"> · {READING_BADGE[item.paper.reading_status]}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {citedBy.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <div className="tag">你文库里有 {citedBy.length} 篇引用了本文：</div>
          <ul className="list" style={{ marginTop: 4 }}>
            {citedBy.map((item) => (
              <li key={`cited-${item.paper.paper_id}`}>
                <SpaLink className="link" href={paths.paper(item.paper.paper_id)}>{item.paper.title}</SpaLink>
                {READING_BADGE[item.paper.reading_status] && <span className="tag"> · {READING_BADGE[item.paper.reading_status]}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function GuideTab({ paper, guide, onJump, onJumpSection, onOpenCard, onChange }: {
  paper: PaperView; guide: ReturnType<typeof useGuide>; onJump: JumpQuote;
  onJumpSection?: (section: string) => void; onOpenCard?: () => void; onChange: () => void;
}) {
  const summary = paper.extraction?.summary;
  const scores = Object.entries(paper.assessments);
  const authors = paper.authors.slice(0, 8).join("、") + (paper.authors.length > 8 ? " 等" : "");
  return (
    <>
      <div className="sec">
        <h4>这篇论文</h4>
        <div style={{ font: "600 15px/1.45 var(--serif)" }}>{paper.title}</div>
        <div className="tag" style={{ marginTop: 4, fontSize: 12 }}>
          {[authors, paper.venue, paper.published_at].filter(Boolean).join(" · ")}
        </div>
        <div className="meta-links">
          {paper.doi && (
            <a className="link" href={`https://doi.org/${encodeDoiPath(paper.doi)}`} target="_blank" rel="noopener noreferrer">doi:{paper.doi}</a>
          )}
          {paper.source_format && (
            <span className="badge b-state" title="Agent 直接读取了原生结构化全文，无需经 PDF 视觉转换">
              Agent 原生：{paper.source_format === "html" ? "HTML5" : paper.source_format === "jats_xml" ? "JATS XML" : paper.source_format}
            </span>
          )}
          <MetadataPrompt paper={paper} onSaved={onChange} />
        </div>
      </div>
      <ReadingMemoryBox paperId={paper.paper_id} onJump={onJump} />
      <PersonalGuide state={guide} onJump={onJump} onJumpSection={onJumpSection} onOpenCard={onOpenCard} />
      {scores.length > 0 && (
        <div className="sec">
          <h4>阅读价值分</h4>
          {scores.map(([topic, entry]) => <ScoreLine key={topic} entry={entry} />)}
        </div>
      )}
      {typeof summary === "string" && summary && (
        <div className="sec"><h4>一句话</h4><ModelText text={summary} /></div>
      )}
      <div className="sec">
        <h4>摘要</h4>
        {paper.abstract
          ? <p style={{ margin: 0, font: "14px/1.7 var(--serif)" }}>{paper.abstract}</p>
          : <div className="empty-note">没有摘要。</div>}
      </div>
    </>
  );
}
