// 通用小部件：作者原话、模型内容、提示、弹窗。
import { ArrowUpRight, CircleQuestionMark, FileX, PenLine, Quote, Sparkles, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { navigate } from "./router";

export function MissingPdf() {
  return <span className="pdf-missing"><FileX size={12} aria-hidden />未找到 PDF 原文</span>;
}

export function AuthorQuote({ quote, page, onJump, label = "作者原话" }: {
  quote: string; page: number | null; onJump?: () => void; label?: string | null;
}) {
  return (
    <blockquote className="author">
      {label && <><span className="badge b-author"><Quote size={10} aria-hidden />{label}</span> </>}“{quote}”
      {page !== null && onJump && <button className="pg" onClick={onJump}>第 {page + 1} 页<ArrowUpRight size={12} aria-hidden /></button>}
    </blockquote>
  );
}

export function ModelText({ text, kind = "model" }: { text: string; kind?: "model" | "inferred" }) {
  return (
    <div className={kind === "inferred" ? "infer" : "model"}>
      <span className={`badge ${kind === "inferred" ? "b-infer" : "b-model"}`}>
        {kind === "inferred" ? <CircleQuestionMark size={10} aria-hidden /> : <Sparkles size={10} aria-hidden />}{kind === "inferred" ? "模型推断" : "模型概括"}
      </span>{" "}
      <span className="mt">{text}</span>
    </div>
  );
}

export function UserText({ text }: { text: string }) {
  return (
    <div className="model" style={{ borderColor: "var(--user)", background: "var(--user-soft)" }}>
      <span className="badge b-user"><PenLine size={10} aria-hidden />你</span> {text}
    </div>
  );
}

export interface ToastAction { label: string; onClick: () => void }
type Toast = (text: string, action?: ToastAction) => void;
const TOAST_MS = 1900; // 与 motion.css 里 toast 动画的时长一致
const TOAST_ACTION_MS = 4200;
const ToastContext = createContext<Toast>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<{ text: string; id: number; action?: ToastAction } | null>(null);
  const show = useCallback((text: string, action?: ToastAction) => {
    const id = Date.now();
    setMessage({ text, id, action });
    window.setTimeout(() => setMessage((current) => (current?.id === id ? null : current)), action ? TOAST_ACTION_MS : TOAST_MS);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      {message && (
        <div key={message.id} className={`toast${message.action ? " toast-action" : ""}`} role="status">
          <span>{message.text}</span>
          {message.action && (
            <button type="button" className="toast-btn" onClick={() => { const act = message.action; setMessage(null); act?.onClick(); }}>
              {message.action.label}
            </button>
          )}
        </div>
      )}
    </ToastContext.Provider>
  );
}

const modalStack: symbol[] = [];

export function Modal({ children, onClose, width, title, top = false, bare = false, dismissible = true }: {
  children: ReactNode; onClose: () => void; width?: number; title?: string;
  top?: boolean;
  bare?: boolean;
  dismissible?: boolean;
}) {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = dismissible ? onClose : () => {};
  useEffect(() => {
    const id = Symbol("modal");
    modalStack.push(id);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && modalStack[modalStack.length - 1] === id) {
        event.stopImmediatePropagation();
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      const idx = modalStack.lastIndexOf(id);
      if (idx >= 0) modalStack.splice(idx, 1);
      window.removeEventListener("keydown", onKey);
    };
  }, []);
  return (
    <div className={`modal${top ? " top" : ""}`} onClick={(e) => e.target === e.currentTarget && onCloseRef.current()}>
      <div className={`box${bare ? " palette" : ""}`} style={width ? { maxWidth: width } : undefined} role="dialog" aria-modal="true" aria-label={title}>
        {title && !bare && (
          <div className="dialog-head">
            <h3 className="dialog-title">{title}</h3>
            {dismissible && <button className="iconx" aria-label="关闭" onClick={onClose}><X size={16} aria-hidden /></button>}
          </div>
        )}
        {children}
        {!bare && !title && dismissible && (
          <div style={{ textAlign: "right", marginTop: 12 }}>
            <button className="ghost" onClick={onClose}>关闭</button>
          </div>
        )}
      </div>
    </div>
  );
}

export function SpaLink({ href, className, children }: {
  href: string; className?: string; children: ReactNode;
}) {
  return (
    <a href={href} className={className} onClick={(event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate(href);
    }}>{children}</a>
  );
}
