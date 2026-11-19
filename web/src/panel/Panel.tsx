// 侧栏：按阅读顺序排的标签页：导读、问答、笔记、读后（第 12.2 节）。
import type { Annotation, PaperView, ReadingStatus } from "../types";
import { CardTab } from "./CardTab";
import { GuideTab } from "./GuideTab";
import { NotesTab } from "./NotesTab";
import { ChatView } from "../chat/ChatView";
import { LibraryAssistant } from "../chat/LibraryAssistant";
import { useThreads } from "../chat/useThreads";
import { useGuide } from "../useGuide";
import { useIndicator } from "../useMotion";
import type { QaCitation, QaScope, QaSelection } from "../qa";
import { useMemo } from "react";

export type Tab = "guide" | "qa" | "notes" | "card" | "library";

export function Panel(props: {
  open: boolean; tab: Tab; onTab: (tab: Tab) => void; paper: PaperView; canAsk: boolean;
  askQuote: QaSelection | null; onAskQuote: (quote: QaSelection | null) => void;
  onJumpCitation: (citation: QaCitation) => void;
  onJumpSection?: (section: string) => void;
  onAnswered: () => void;
  onChange: () => void; onJumpNote: (note: Annotation) => void; onStatus: (status: ReadingStatus) => void;
}) {
  const { open, tab, onTab, paper, canAsk, askQuote, onAskQuote, onChange, onJumpNote, onStatus, onJumpCitation, onJumpSection, onAnswered } = props;
  const tabs: [Tab, string][] = [
    ["guide", "导读"],
    ...(canAsk ? [["qa", "问答"] as [Tab, string]] : []),
    ["notes", `笔记${paper.annotations.length > 0 ? ` ${paper.annotations.length}` : ""}`],
    ["card", "读后"],
    ["library", "全库问答"],
  ];
  const current = tabs.some(([key]) => key === tab) ? tab : "guide";
  const guide = useGuide(paper.paper_id);
  const scope = useMemo<QaScope>(() => ({ scope: "paper", paperId: paper.paper_id }), [paper.paper_id]);
  const threads = useThreads(scope);
  const tabsRef = useIndicator<HTMLDivElement>();
  const jump = (quote: { page: number; quote: string }) => onJumpCitation({ paper_id: paper.paper_id, ...quote });
  return (
    <aside id="reader-panel" className="panel" hidden={!open} aria-label="阅读助手">
      <div className="tabs" role="tablist" ref={tabsRef}>
        {tabs.map(([key, label]) => <button key={key} role="tab" aria-selected={current === key} onClick={() => onTab(key)}>{label}</button>)}
      </div>
      {canAsk && <div className="qa-panel" hidden={current !== "qa"}>
        <ChatView scope={scope} threads={threads} quote={askQuote} onClearQuote={() => onAskQuote(null)} onJump={onJumpCitation}
          onAnswered={onAnswered} onSaved={onChange} showThreads
          savedQuestions={paper.annotations.flatMap((note) => note.qa_question_id ? [note.qa_question_id] : [])} />
      </div>}
      {current === "library" && <LibraryAssistant />}
      {current !== "qa" && current !== "library" && (
          <div className="tabbody">
            {current === "guide" && <GuideTab paper={paper} guide={guide} onJump={jump} onJumpSection={onJumpSection} onOpenCard={() => onTab("card")} onChange={onChange} />}
            {current === "notes" && <NotesTab paperId={paper.paper_id} annotations={paper.annotations} onChange={onChange} onJump={onJumpNote} />}
            {current === "card" && <CardTab paper={paper} onStatus={onStatus} guide={guide} onJump={jump} onOpenGuide={() => onTab("guide")} />}
          </div>
        )}
    </aside>
  );
}
