import { GoalLabel } from "../GoalLabel";
import {
  FACET_LABELS,
  facetMarkClass,
  verifiedHighlights,
  type CodeDataItem,
  type ExtractionEvidence,
  type FacetHighlight,
  type SeminarQuestion,
} from "../topicExport";
import type { AssessmentEntry, GoalLink, PaperView, ReadingStatus } from "../types";
import { AuthorQuote, ModelText } from "../ui";
import type { useGuide } from "../useGuide";
import { AnswerCards } from "./AnswerCards";
import { PaperConcepts } from "./PaperConcepts";
import type { JumpQuote } from "./PersonalGuide";

interface Limitation {
  text: string;
  source: "author" | "inferred";
  quote?: string | null;
  page?: number | null;
  verified?: boolean;
}

const TEXT_FIELDS: [string, string, string][] = [
  ["summary", "一句话概括", "用一句话说清这篇做了什么"],
  ["innovation", "创新点", "和已有方法相比，新在哪里"],
  ["conclusion", "主要结论", "作者用什么证据得出了什么结论"],
];

const SINGLE_EVIDENCE: [string, string, string][] = [
  ["problem", "研究问题", "这篇论文要解决的具体问题"],
  ["prior_gap", "已有工作缺口", "之前的方法为什么不够"],
  ["approach", "核心思路", "作者提出的解决路径"],
  ["method", "方法设计", "模型结构、算法或实验步骤"],
];

const LIST_EVIDENCE: [string, string][] = [
  ["claims", "核心主张"],
  ["datasets", "数据集"],
  ["metrics", "评价指标"],
  ["results", "关键实验结果"],
];

const AVAILABILITY: Record<CodeDataItem["availability"], string> = {
  public: "公开",
  not_public: "未公开",
  unknown: "未说明",
};

const STATUS_ITEMS: [ReadingStatus, string][] = [
  ["queued", "待读"],
  ["reading", "在读"],
  ["read", "已读"],
  ["abandoned", "放弃"],
];

function EvidenceRow({ item, onJump }: { item: ExtractionEvidence; onJump: JumpQuote }) {
  const validPage = typeof item.page === "number" && item.page >= 0 ? item.page : null;
  return (
    <div style={{ marginTop: 6 }}>
      <ModelText text={item.text} />
      {item.quote && item.verified && validPage !== null && (
        <AuthorQuote quote={item.quote} page={validPage} label="原文 · 已核验" onJump={() => onJump({ page: validPage, quote: item.quote })} />
      )}
      {item.quote && item.verified === false && (
        <div className="tag">引用未能在原文中核实，不作为作者原话显示。</div>
      )}
    </div>
  );
}

function GoalSection({ step, groups, onJump }: {
  step: number; groups: { topicId: string; entry: AssessmentEntry; links: GoalLink[] }[]; onJump: JumpQuote;
}) {
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>对应你的研究目标</h4>
      {groups.map(({ topicId, entry, links }) => (
        <div key={topicId} style={{ marginTop: 6 }}>
          <div className="tag" style={{ fontWeight: 600 }}>{entry.topic_name}</div>
          {links.map((link, idx) => (
            <div key={`${link.goal_id}-${idx}`} style={{ marginTop: 6 }}>
              <GoalLabel id={link.goal_id} topicId={topicId} goalNames={entry.goals} />
              <ModelText text={link.reuse} />
              {link.quote && link.verified && (
                <AuthorQuote quote={link.quote} page={link.page} label="原文 · 已核验"
                  onJump={link.page !== null ? () => onJump({ page: link.page!, quote: link.quote! }) : undefined} />
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

function CodeDataSection({ step, items, onJump }: { step: number; items: CodeDataItem[]; onJump: JumpQuote }) {
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>代码与数据</h4>
      {items.map((item, idx) => {
        const page = typeof item.page === "number" && item.page >= 0 ? item.page : null;
        return (
          <div key={idx} style={{ marginTop: 6 }}>
            <div className="row" style={{ marginTop: 0, gap: 6 }}>
              <span className="badge b-state">{item.kind === "code" ? "代码" : "数据"} · {AVAILABILITY[item.availability]}</span>
              {item.url && /^https?:\/\//i.test(item.url) && (
                <a className="link" href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</a>
              )}
            </div>
            <ModelText text={item.text} />
            {item.quote && item.verified && page !== null && (
              <AuthorQuote quote={item.quote} page={page} label="原文 · 已核验" onJump={() => onJump({ page, quote: item.quote! })} />
            )}
          </div>
        );
      })}
    </div>
  );
}

function QuestionsSection({ step, items, onJump }: { step: number; items: SeminarQuestion[]; onJump: JumpQuote }) {
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>组会常问</h4>
      <div className="prompt">汇报时容易被追问的问题与原文回答依据</div>
      {items.map((item, idx) => (
        <div key={idx} style={{ marginTop: 8 }}>
          <div style={{ fontWeight: 600, fontSize: 13.5 }}>{idx + 1}. {item.question}</div>
          {item.answer ? <EvidenceRow item={item.answer} onJump={onJump} /> : <div className="tag">原文未直接给出回答依据。</div>}
        </div>
      ))}
    </div>
  );
}

function HighlightsSection({ step, items, onJump }: { step: number; items: FacetHighlight[]; onJump: JumpQuote }) {
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>原文关键摘句</h4>
      <div className="prompt">可在顶部“显示 → 分面高亮”里在正文中按四色标出</div>
      {items.map((item, idx) => (
        <div key={idx} style={{ marginTop: 6 }}>
          <mark className={facetMarkClass(item.kind)} style={{ fontSize: 12, padding: "1px 6px" }}>{FACET_LABELS[item.kind]}</mark>
          <AuthorQuote quote={item.quote} page={item.page} label="原文 · 已核验" onJump={() => onJump({ page: item.page, quote: item.quote })} />
        </div>
      ))}
    </div>
  );
}

function LimitationsSection({ step, items, onJump }: { step: number; items: Limitation[]; onJump: JumpQuote }) {
  return (
    <div className="step done">
      <h4><span className="num">{step}</span>不足</h4>
      <div className="prompt">作者承认的局限，和模型推断的问题分开看</div>
      {items.map((item, i) => {
        const page = typeof item.page === "number" && item.page >= 0 ? item.page : null;
        return (
          <div key={i} style={{ marginTop: 6 }}>
            <ModelText text={item.text} kind={item.source === "inferred" ? "inferred" : "model"} />
            {item.quote && item.verified && (
              <AuthorQuote quote={item.quote} page={page} onJump={page !== null ? () => onJump({ page, quote: item.quote! }) : undefined} />
            )}
            {item.source === "author" && !item.verified && <div className="tag">引用未能在原文中核实，不作为作者原话显示。</div>}
          </div>
        );
      })}
    </div>
  );
}

function parseCardData(paper: PaperView) {
  const data = paper.extraction ?? {};
  return {
    data,
    limitations: (data.limitations as Limitation[] | undefined) ?? [],
    codeData: (data.code_data as CodeDataItem[] | undefined) ?? [],
    questions: ((data.questions as SeminarQuestion[] | undefined) ?? []).filter((q) => typeof q?.question === "string" && q.question),
    highlights: verifiedHighlights(paper.extraction),
    fields: TEXT_FIELDS.filter(([key]) => typeof data[key] === "string" && data[key]),
    singleEvidences: SINGLE_EVIDENCE.flatMap(([key, title, prompt]) => {
      const item = data[key] as ExtractionEvidence | null | undefined;
      return item && typeof item.text === "string" ? [{ key, title, prompt, item }] : [];
    }),
    listEvidences: LIST_EVIDENCE.flatMap(([key, title]) => {
      const items = (data[key] as ExtractionEvidence[] | undefined) ?? [];
      return items.length > 0 ? [{ key, title, items }] : [];
    }),
    goalGroups: Object.entries(paper.assessments).flatMap(([topicId, entry]) =>
      entry.goal_links && entry.goal_links.length > 0 ? [{ topicId, entry, links: entry.goal_links }] : [],
    ),
  };
}

export function CardTab({ paper, onStatus, guide, onJump, onOpenGuide }: {
  paper: PaperView; onStatus: (status: ReadingStatus) => void; guide: ReturnType<typeof useGuide>; onJump: JumpQuote; onOpenGuide: () => void;
}) {
  const { data, limitations, codeData, questions, highlights, fields, singleEvidences, listEvidences, goalGroups } = parseCardData(paper);
  let step = 0;

  return (
    <>
      <AnswerCards state={guide} paperId={paper.paper_id} onJump={onJump} onOpenGuide={onOpenGuide} />
      <div className="cardhead" style={{ marginTop: 18 }}>
        <b>读后卡片</b>
        {paper.extraction_stale && <span className="badge b-state">旧提取</span>}
        <select className="pick" style={{ marginLeft: "auto" }} aria-label="阅读状态" value={paper.reading?.status ?? "reading"} onChange={(e) => onStatus(e.target.value as ReadingStatus)}>
          {STATUS_ITEMS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </div>
      {!paper.extraction && <div className="empty-note" style={{ marginTop: 12 }}>还没有从全文里提取出要点（只读了摘要，或全文还在处理）。</div>}
      {goalGroups.length > 0 && <GoalSection step={++step} groups={goalGroups} onJump={onJump} />}
      {fields.map(([key, title, prompt]) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++step}</span>{title}</h4>
          <div className="prompt">{prompt}</div>
          <ModelText text={data[key] as string} />
        </div>
      ))}
      {singleEvidences.map(({ key, title, prompt, item }) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++step}</span>{title}</h4>
          <div className="prompt">{prompt}</div>
          <EvidenceRow item={item} onJump={onJump} />
        </div>
      ))}
      {listEvidences.map(({ key, title, items }) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++step}</span>{title}</h4>
          {items.map((item, idx) => <EvidenceRow key={idx} item={item} onJump={onJump} />)}
        </div>
      ))}
      {codeData.length > 0 && <CodeDataSection step={++step} items={codeData} onJump={onJump} />}
      {questions.length > 0 && <QuestionsSection step={++step} items={questions} onJump={onJump} />}
      {highlights.length > 0 && <HighlightsSection step={++step} items={highlights} onJump={onJump} />}
      <PaperConcepts paperId={paper.paper_id} />
      {limitations.length > 0 && <LimitationsSection step={++step} items={limitations} onJump={onJump} />}
    </>
  );
}
