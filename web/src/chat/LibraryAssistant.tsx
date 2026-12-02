import { createContext, useContext, useState, type ReactNode } from "react";
import { assistantSuggestions, type AssistantContext } from "./assistantContext";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { QaScope } from "../qa";
import { useAsync } from "../useAsync";
import { ChatView } from "./ChatView";
import { useThreads } from "./useThreads";

export const LIBRARY: QaScope = { scope: "library" };

const LibraryChat = createContext<{
  threads: ReturnType<typeof useThreads>;
  draft: string;
  setDraft: (draft: string) => void;
} | null>(null);

export function LibraryChatProvider({ children }: { children: ReactNode }) {
  const threads = useThreads(LIBRARY);
  const [draft, setDraft] = useState("");
  return <LibraryChat.Provider value={{ threads, draft, setDraft }}>{children}</LibraryChat.Provider>;
}

export function useLibraryChat() {
  const chat = useContext(LibraryChat);
  if (!chat) throw new Error("LibraryChatProvider is required");
  return chat;
}

function RecentMaterials({ insert }: { insert: (text: string) => void }) {
  const { msg, t } = useI18n();
  const a = msg.chat.assistant;
  const [papers] = useAsync(() => Promise.all([
    api.library({ status: "reading", limit: 3 }),
    api.library({ status: "read", limit: 3 }),
  ]), []);
  const [notes] = useAsync(() => api.notes(undefined, 20), []);
  const titles = papers.state === "ready" ? papers.data.flatMap(page => page.items) : [];
  const written = notes.state === "ready" ? notes.data.filter(item => item.annotation.kind === "note" && item.annotation.body).slice(0, 3) : [];
  if (titles.length === 0 && written.length === 0) return null;
  return (
    <details className="assistant-materials" open>
      <summary>{a.recentMaterialsSummary}</summary>
      {titles.map(item => (
        <button key={item.paper_id} className="chat-thread" onClick={() => insert(t(a.insertPaperPrompt, { title: item.title }))}>
          <span>{item.title}</span>
        </button>
      ))}
      {written.map(({ annotation, paper_title }) => (
        <button key={annotation.id} className="chat-thread"
          onClick={() => insert(t(a.insertNotePrompt, { title: paper_title, excerpt: annotation.body!.slice(0, 360) }))}>
          <span>{annotation.body}</span><small>{paper_title}</small>
        </button>
      ))}
    </details>
  );
}

export function LibraryAssistant({ context = null, scopeSwitch }: { context?: AssistantContext; scopeSwitch?: ReactNode }) {
  const { ui } = useI18n();
  const chat = useLibraryChat();
  return (
    <ChatView scope={LIBRARY} threads={chat.threads} composer={chat} suggestions={assistantSuggestions(context, ui)} scopeSwitch={scopeSwitch}
      quote={null} onClearQuote={null} onJump={null} showThreads
      materials={insert => <RecentMaterials insert={insert} />} />
  );
}
