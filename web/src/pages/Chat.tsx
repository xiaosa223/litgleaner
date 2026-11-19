import { MessageSquarePlus } from "lucide-react";
import { useState } from "react";
import { ChatView } from "../chat/ChatView";
import { LIBRARY, useLibraryChat } from "../chat/LibraryAssistant";
import { Wait } from "../Wait";

export function ChatPage() {
  const chat = useLibraryChat();
  const { threads } = chat;
  const [listing, setListing] = useState(false);
  return (
    <div className={`chat-page${listing ? " list" : ""}`}>
      <aside aria-label="会话">
        <button className="ghost" onClick={() => { threads.startNew(); setListing(false); }}><MessageSquarePlus size={15} aria-hidden />新对话</button>
        {!threads.loaded && <span className="tag"><Wait>正在读取…</Wait></span>}
        {threads.error && <span className="tag">{threads.error}</span>}
        <div className="chat-threads">
          {threads.threads.map((item) => (
            <button key={item.id} className="chat-thread" aria-current={item.id === threads.current}
              onClick={() => { threads.select(item.id); setListing(false); }}>
              <span>{item.title || "新对话"}</span>
              {item.last_question && item.last_question !== item.title && <small>{item.last_question}</small>}
            </button>
          ))}
        </div>
      </aside>
      <main>
        <ChatView scope={LIBRARY} threads={threads} composer={chat} quote={null} onClearQuote={null} onJump={null} showThreads={false} onShowList={() => setListing(true)} />
      </main>
    </div>
  );
}
