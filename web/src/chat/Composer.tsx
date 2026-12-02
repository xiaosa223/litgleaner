import { ArrowUp, FileText, Image as ImageIcon, Paperclip, Square, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { useI18n } from "../i18n";
import { readQaAttachment, type QaAttachment, type QaSelection } from "../qa";
import { useToast } from "../ui";
import { Wait } from "../Wait";

const MAX_HEIGHT = 180;
const MAX_ATTACHMENTS = 5;

export function Composer({
  draft,
  onDraft,
  onSend,
  sending,
  quote,
  onClearQuote,
  attachments = [],
  onAttachments,
  placeholder,
  note,
  inputRef,
  readAttachment,
  acceptFiles = "image/png,image/jpeg,image/webp,image/gif,.txt,.md,.csv,.json,.py,.tex,.yaml,.yml,.log",
  controls,
  onStop,
  sendDisabled = false,
}: {
  draft: string;
  onDraft: (text: string) => void;
  onSend: () => void;
  sending: boolean;
  quote: QaSelection | null;
  onClearQuote: (() => void) | null;
  attachments?: QaAttachment[];
  onAttachments?: (items: QaAttachment[]) => void;
  placeholder: string;
  note: string;
  inputRef?: React.RefObject<HTMLTextAreaElement | null>;
  readAttachment?: (file: File) => Promise<QaAttachment>;
  acceptFiles?: string;
  controls?: ReactNode;
  onStop?: () => void;
  sendDisabled?: boolean;
}) {
  const { ui, msg, t } = useI18n();
  const c = msg.chat.composer;
  const own = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const input = inputRef ?? own;
  const toast = useToast();
  const readingFiles = useRef(false);

  const syncHeight = useCallback(() => {
    const element = input.current;
    if (!element) return;
    if (!draft) {
      element.style.height = "";
      return;
    }
    element.style.height = "auto";
    if (element.scrollHeight > 0) {
      element.style.height = `${Math.min(MAX_HEIGHT, element.scrollHeight)}px`;
    } else {
      element.style.height = "";
    }
  }, [draft, input]);

  useLayoutEffect(() => {
    syncHeight();
  }, [syncHeight]);

  useEffect(() => {
    const element = input.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => syncHeight());
    observer.observe(element);
    return () => observer.disconnect();
  }, [input, syncHeight]);

  const addFiles = async (files: FileList | File[]) => {
    if (!onAttachments || readingFiles.current) return;
    const list = Array.from(files);
    if (list.length === 0) return;
    if (attachments.length + list.length > MAX_ATTACHMENTS) {
      toast(t(c.maxAttachments, { max: MAX_ATTACHMENTS }));
      return;
    }
    readingFiles.current = true;
    try {
      const parse = readAttachment ?? ((file: File) => readQaAttachment(file, ui));
      const parsed = await Promise.all(list.map(parse));
      onAttachments([...attachments, ...parsed]);
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : c.attachmentReadFailed);
    } finally {
      readingFiles.current = false;
    }
  };

  const removeAttachment = (index: number) => {
    onAttachments?.(attachments.filter((_, i) => i !== index));
  };

  return (
    <div className="chat-composer">
      <div
        className="chat-box"
        onDragOver={(e) => {
          if (onAttachments && e.dataTransfer.types.includes("Files")) e.preventDefault();
        }}
        onDrop={(e) => {
          if (!onAttachments || sending) return;
          if (e.dataTransfer.files.length > 0) {
            e.preventDefault();
            void addFiles(e.dataTransfer.files);
          }
        }}
      >
        {quote && (
          <div className="chat-quote">
            <span>{ui === "en" ? `"${quote.text}"` : `“${quote.text}”`}{quote.page !== null && t(c.quotePageSuffix, { n: quote.page + 1 })}</span>
            {onClearQuote && <button className="iconx" disabled={sending} onClick={onClearQuote} aria-label={c.removeQuoteAria}><X size={13} aria-hidden /></button>}
          </div>
        )}
        {attachments.length > 0 && (
          <div className="chat-attachments" aria-label={c.attachmentsAria}>
            {attachments.map((item, index) => (
              <span className="chat-attachment" key={`${item.name}-${index}`}>
                {item.kind === "image" ? <ImageIcon size={13} aria-hidden /> : <FileText size={13} aria-hidden />}
                <span className="chat-attachment-name" title={item.name}>{item.name}</span>
                <button
                  type="button"
                  className="iconx"
                  disabled={sending}
                  onClick={() => removeAttachment(index)}
                  aria-label={t(c.removeAttachmentAria, { name: item.name })}
                >
                  <X size={12} aria-hidden />
                </button>
              </span>
            ))}
          </div>
        )}
        <div className={controls ? "chat-row chat-row-with-controls" : "chat-row"}>
          {onAttachments && (
            <>
              <input
                ref={fileInput}
                type="file"
                multiple
                hidden
                accept={acceptFiles}
                onChange={(e) => {
                  if (e.target.files) void addFiles(e.target.files);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                className="chat-attach"
                disabled={sending || attachments.length >= MAX_ATTACHMENTS}
                onClick={() => fileInput.current?.click()}
                aria-label={c.uploadAria}
                title={c.uploadTitle}
              >
                <Paperclip size={16} aria-hidden />
              </button>
            </>
          )}
          <textarea ref={input} rows={1} aria-label={c.inputAria} value={draft} maxLength={4000} placeholder={placeholder}
            onChange={(event) => onDraft(event.target.value)}
            onPaste={(event) => {
              if (!onAttachments || sending) return;
              const files = Array.from(event.clipboardData.files);
              if (files.length > 0) {
                event.preventDefault();
                void addFiles(files);
              }
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (!sendDisabled && !readingFiles.current) onSend(); }
            }} />
          {controls}
          {onStop && <button type="button" className="chat-send chat-stop" onClick={onStop} aria-label={c.stopAria} title={c.stopAria}><Square size={12} aria-hidden /></button>}
          <button className="chat-send" disabled={!draft.trim() || sending || sendDisabled} onClick={() => { if (!readingFiles.current) onSend(); }} aria-label={c.sendAria} title={c.sendTitle}>
            {sending ? <Wait inButton timer={false}>{null}</Wait> : <ArrowUp size={16} aria-hidden />}
          </button>
        </div>
      </div>
      <div className="chat-note">{note}</div>
    </div>
  );
}
