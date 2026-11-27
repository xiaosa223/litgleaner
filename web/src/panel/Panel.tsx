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
import { useI18n } from "../i18n";
import { useQueryField } from "../router";

const ASK_SCOPES = ["paper", "library"] as const;
type AskScope = typeof ASK_SCOPES[number];

function ScopeSwitch({ value, onChange, canAsk }: { value: AskScope; onChange: (next: AskScope) => void; canAsk: boolean }) {
  const { ui, msg } = useI18n();
  if (!canAsk) return <span className="tag">{msg.canvas.scopeLibrary}</span>;
  return (
    <div className="seg" role="group" aria-label={ui === "en" ? "Q&A scope" : "问答范围"}>
      {([["paper", ui === "en" ? "This Paper" : "本篇"], ["library", msg.canvas.scopeLibrary]] as const).map(([key, label]) => (
        <button key={key} aria-pressed={value === key} onClick={() => onChange(key)}>{label}</button>
      ))}
    </div>
  );
}

export const PANEL_TABS = ["guide", "qa", "notes", "card"] as const;
export type Tab = typeof PANEL_TABS[number];

export function Panel(props: {
  open: boolean; tab: Tab; onTab: (tab: Tab) => void; paper: PaperView; guide: ReturnType<typeof useGuide>; canAsk: boolean;
  askQuote: QaSelection | null; onAskQuote: (quote: QaSelection | null) => void;
  onJumpCitation: (citation: QaCitation) => void;
  onJumpSection?: (section: string) => void;
  onAnswered: () => void;
  onChange: () => void; onJumpNote: (note: Annotation) => void; onStatus: (status: ReadingStatus) => void;
}) {
  const { open, tab, onTab, paper, guide, canAsk, askQuote, onAskQuote, onChange, onJumpNote, onStatus, onJumpCitation, onJumpSection, onAnswered } = props;
  const { msg } = useI18n();
  const tabs: [Tab, string][] = [
    ["guide", msg.reader.tabGuide],
    ["qa", msg.reader.tabQa],
    ["notes", `${msg.reader.tabNotes}${paper.annotations.length > 0 ? ` ${paper.annotations.length}` : ""}`],
    ["card", msg.reader.tabCard],
  ];
  const current = tabs.some(([key]) => key === tab) ? tab : "guide";
  const scope = useMemo<QaScope>(() => ({ scope: "paper", paperId: paper.paper_id }), [paper.paper_id]);
  const threads = useThreads(scope);
  const [chosenScope, setAskScope] = useQueryField<AskScope>("ask", "paper", ASK_SCOPES);
  const askScope: AskScope = canAsk ? chosenScope : "library";
  const scopeSwitch = <ScopeSwitch value={askScope} onChange={setAskScope} canAsk={canAsk} />;
  const tabsRef = useIndicator<HTMLDivElement>();
  const jump = (quote: { page: number; quote: string }) => onJumpCitation({ paper_id: paper.paper_id, ...quote });
  return (
    <aside id="reader-panel" className="panel" hidden={!open} aria-label="阅读助手">
      <div className="tabs" role="tablist" ref={tabsRef}>
        {tabs.map(([key, label]) => <button key={key} role="tab" aria-selected={current === key} onClick={() => onTab(key)}>{label}</button>)}
      </div>
      {canAsk && <div className="qa-panel" hidden={current !== "qa" || askScope !== "paper"}>
        <ChatView scope={scope} threads={threads} scopeSwitch={scopeSwitch} quote={askQuote} onClearQuote={() => onAskQuote(null)} onJump={onJumpCitation}
          onAnswered={onAnswered} onSaved={onChange} showThreads
          savedQuestions={paper.annotations.flatMap((note) => note.qa_question_id ? [note.qa_question_id] : [])} />
      </div>}
      {current === "qa" && askScope === "library" && <LibraryAssistant scopeSwitch={scopeSwitch} />}
      {current !== "qa" && (
          <div className="tabbody">
            {current === "guide" && <GuideTab paper={paper} guide={guide} onJump={jump} onJumpSection={onJumpSection} onOpenCard={() => onTab("card")} onChange={onChange} />}
            {current === "notes" && <NotesTab paperId={paper.paper_id} annotations={paper.annotations} onChange={onChange} onJump={onJumpNote} />}
            {current === "card" && <CardTab paper={paper} onStatus={onStatus} guide={guide} onJump={jump} onOpenGuide={() => onTab("guide")} />}
          </div>
        )}
    </aside>
  );
}
