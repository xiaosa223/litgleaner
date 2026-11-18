import type { CodeDataItem, ExtractionEvidence } from "../topicExport";
import type { PaperView, ReadingStatus } from "../types";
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

export function CardTab({ paper, onStatus, guide, onJump, onOpenGuide }: {
  paper: PaperView; onStatus: (status: ReadingStatus) => void; guide: ReturnType<typeof useGuide>; onJump: JumpQuote; onOpenGuide: () => void;
}) {
  const data = paper.extraction ?? {};
  const limitations = (data.limitations as Limitation[] | undefined) ?? [];
  const codeData = (data.code_data as CodeDataItem[] | undefined) ?? [];
  const fields = TEXT_FIELDS.filter(([key]) => typeof data[key] === "string" && data[key]);
  const singleEvidences = SINGLE_EVIDENCE.flatMap(([key, title, prompt]) => {
    const item = data[key] as ExtractionEvidence | null | undefined;
    return item && typeof item.text === "string" ? [{ key, title, prompt, item }] : [];
  });
  const listEvidences = LIST_EVIDENCE.flatMap(([key, title]) => {
    const items = (data[key] as ExtractionEvidence[] | undefined) ?? [];
    return items.length > 0 ? [{ key, title, items }] : [];
  });
  const goalGroups = Object.entries(paper.assessments).flatMap(([topicId, entry]) =>
    entry.goal_links && entry.goal_links.length > 0 ? [{ topicId, entry, links: entry.goal_links }] : [],
  );
  let stepNum = 0;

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
      {goalGroups.length > 0 && (
        <div className="step done">
          <h4><span className="num">{++stepNum}</span>对应你的研究目标</h4>
          {goalGroups.map(({ topicId, entry, links }) => (
            <div key={topicId} style={{ marginTop: 6 }}>
              <div className="tag" style={{ fontWeight: 600 }}>{entry.topic_name}</div>
              {links.map((link, idx) => (
                <div key={`${link.goal_id}-${idx}`} style={{ marginTop: 6 }}>
                  <div className="tag">{entry.goals?.[link.goal_id] ?? link.goal_id}</div>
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
      )}
      {fields.map(([key, title, prompt]) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++stepNum}</span>{title}</h4>
          <div className="prompt">{prompt}</div>
          <div className="lbl"><span className="badge b-model">AI</span>AI 的分析</div>
          <ModelText text={data[key] as string} />
        </div>
      ))}
      {singleEvidences.map(({ key, title, prompt, item }) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++stepNum}</span>{title}</h4>
          <div className="prompt">{prompt}</div>
          <EvidenceRow item={item} onJump={onJump} />
        </div>
      ))}
      {listEvidences.map(({ key, title, items }) => (
        <div className="step done" key={key}>
          <h4><span className="num">{++stepNum}</span>{title}</h4>
          {items.map((item, idx) => <EvidenceRow key={idx} item={item} onJump={onJump} />)}
        </div>
      ))}
      {codeData.length > 0 && (
        <div className="step done">
          <h4><span className="num">{++stepNum}</span>代码与数据</h4>
          {codeData.map((item, idx) => {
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
      )}
      <PaperConcepts paperId={paper.paper_id} />
      {limitations.length > 0 && (
        <div className="step done">
          <h4><span className="num">{++stepNum}</span>不足</h4>
          <div className="prompt">作者承认的局限，和模型推断的问题分开看</div>
          {limitations.map((item, i) => {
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
      )}
    </>
  );
}
