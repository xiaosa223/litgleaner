import { ArrowUpRight } from "lucide-react";
import { paperPageLink } from "../pageLink";
import { qaStatementText, type QaCitation, type QaView } from "../qa";
import { AuthorQuote, ModelText, SpaLink } from "../ui";

export function Answer({ answer, paperId, onJump }: {
  answer: NonNullable<QaView["answer"]>; paperId: string | null; onJump: ((citation: QaCitation) => void) | null;
}) {
  const papers = answer.context?.papers;
  const here = (id: string) => paperId !== null && id === paperId;
  const title = (id: string) => papers?.[id] || id;
  return (
    <div className="chat-answer qa-answer">
      {answer.statements.map((statement, index) => (
        <div className="qa-statement" key={index}>
          <ModelText text={qaStatementText(statement.text, papers)} kind={statement.inference ? "inferred" : "model"} />
          {statement.citations.map((citation, n) => (
            <div key={n}>
              <AuthorQuote quote={citation.quote} page={citation.page} label={here(citation.paper_id) ? "本篇原文 · 已核验" : "论文原文 · 已核验"}
                onJump={here(citation.paper_id) && onJump ? () => onJump(citation) : undefined} />
              {!here(citation.paper_id) && <SpaLink href={paperPageLink(citation.paper_id, citation.page)}>《{title(citation.paper_id)}》第 {citation.page + 1} 页<ArrowUpRight size={12} aria-hidden /></SpaLink>}
            </div>
          ))}
          {statement.note_citations.map((citation, n) => (
            <blockquote className="qa-user-source" key={n}>
              <span className="badge b-user">{citation.kind === "question" ? "你的历史问题" : "你的笔记"}</span> “{citation.quote}”
              {!here(citation.paper_id) && <SpaLink href={paperPageLink(citation.paper_id, null)}>《{title(citation.paper_id)}》<ArrowUpRight size={12} aria-hidden /></SpaLink>}
            </blockquote>
          ))}
        </div>
      ))}
    </div>
  );
}
