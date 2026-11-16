import { ArrowUp, X } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import type { QaSelection } from "../qa";
import { Wait } from "../Wait";

const MAX_HEIGHT = 180;

export function Composer({ draft, onDraft, onSend, sending, quote, onClearQuote, placeholder, note, inputRef }: {
  draft: string; onDraft: (text: string) => void; onSend: () => void; sending: boolean;
  quote: QaSelection | null; onClearQuote: (() => void) | null; placeholder: string; note: string;
  inputRef?: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const own = useRef<HTMLTextAreaElement>(null);
  const input = inputRef ?? own;
  useLayoutEffect(() => {
    const element = input.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(MAX_HEIGHT, element.scrollHeight)}px`;
  }, [draft, input]);
  return (
    <div className="chat-composer">
      <div className="chat-box">
        {quote && (
          <div className="chat-quote">
            <span>“{quote.text}”{quote.page !== null && ` · 第 ${quote.page + 1} 页`}</span>
            {onClearQuote && <button className="iconx" disabled={sending} onClick={onClearQuote} aria-label="去掉引用"><X size={13} aria-hidden /></button>}
          </div>
        )}
        <div className="chat-row">
          <textarea ref={input} rows={1} aria-label="提问" value={draft} maxLength={4000} placeholder={placeholder}
            onChange={(event) => onDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); onSend(); }
            }} />
          <button className="chat-send" disabled={!draft.trim() || sending} onClick={onSend} aria-label="发送" title="发送（Enter）">
            {sending ? <Wait inButton timer={false}>{null}</Wait> : <ArrowUp size={16} aria-hidden />}
          </button>
        </div>
      </div>
      <div className="chat-note">{note}</div>
    </div>
  );
}
