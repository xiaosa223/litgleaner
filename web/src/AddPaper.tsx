// 添加论文：贴 DOI、arXiv 编号、链接，或拖入 PDF（第 12.8 节）。任何页面都能打开。
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { api, isNotConnected, NOT_CONNECTED } from "./api";
import { doiUrl, identify } from "./identify";
import { navigate, paths } from "./router";
import { Modal, useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

const MAX_BYTES = 100 * 1024 * 1024;
const KIND = { doi: "DOI", arxiv: "arXiv 编号", url: "链接" } as const;

function checkFile(file: File): string | null {
  if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) return "只能添加 PDF 文件。";
  if (file.size > MAX_BYTES) return "文件超过 100 MB。";
  return null;
}

type PdfTarget = { id: string; title: string };

export function AttachPdf({ paper, onAdded }: { paper: PdfTarget; onAdded?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="ghost sm" onClick={() => setOpen(true)}>为这篇补 PDF</button>
      {open && <AddPaper onClose={() => setOpen(false)} attachment={{ paper, onAdded }} />}
    </>
  );
}

function BrowserFulltext({ paper, onAdded, beginCommit, endCommit }: {
  paper: PdfTarget; onAdded: () => void; beginCommit: () => boolean; endCommit: () => void;
}) {
  const [metadata] = useAsync(() => api.paper(paper.id), [paper.id]);
  const [browserAccess, setBrowserAccess] = useState<"missing" | "unpaired" | "paired">("missing");
  const [status, setStatus] = useState<"idle" | "opening" | "prepared" | "committing" | "failed" | "unconfirmed">("idle");
  const [attention, setAttention] = useState<string | null>(null);
  const request = useRef<string | null>(null);
  const committing = useRef(false);
  const doi = metadata.state === "ready" ? metadata.data.doi : null;
  const local = ["127.0.0.1", "localhost"].includes(location.hostname) && location.protocol === "http:";
  useEffect(() => {
    const receive = (event: MessageEvent) => {
      if (event.source !== window || event.origin !== location.origin || event.data?.from !== "litgleaner-extension") return;
      const { type, requestId, automatic, reason } = event.data;
      if (type === "available") setBrowserAccess(automatic === true ? "paired" : "unpaired");
      if (!request.current || request.current !== requestId) return;
      if (type === "ready-to-attach" && !committing.current && beginCommit()) {
        committing.current = true;
        setStatus("committing");
      }
      const unconfirmed = () => {
        if (request.current !== requestId) return;
        request.current = null;
        committing.current = false;
        endCommit();
        setStatus("unconfirmed");
      };
      if (type === "attach-failed") unconfirmed();
      if (type === "attached") void api.paper(paper.id).then((updated) => {
        if (request.current !== requestId) return;
        if (updated.has_pdf) onAdded();
        else unconfirmed();
      }).catch(unconfirmed);
      if (committing.current) return;
      if (type === "prepared") setStatus("prepared");
      if (type === "prepare-failed") setStatus("failed");
      if (type === "browser-attention") {
        setAttention(typeof reason === "string" ? reason : "closed");
        if (reason === "closed") setStatus("failed");
      }
    };
    window.addEventListener("message", receive);
    const probe = () => {
      if (local) window.postMessage({ from: "litgleaner-app", type: "probe" }, location.origin);
    };
    probe();
    window.addEventListener("focus", probe);
    return () => {
      window.removeEventListener("message", receive);
      window.removeEventListener("focus", probe);
    };
  }, [local, onAdded, paper.id, beginCommit, endCommit]);
  useEffect(() => {
    if (status === "committing" && request.current) {
      window.postMessage({ from: "litgleaner-app", type: "commit-pdf", requestId: request.current }, location.origin);
    }
  }, [status]);
  useEffect(() => {
    if (status !== "opening" && status !== "prepared") return;
    const timer = window.setTimeout(() => setStatus("failed"), status === "opening" ? 6000 : 15 * 60_000);
    return () => window.clearTimeout(timer);
  }, [status]);
  useEffect(() => () => {
    if (request.current) window.postMessage({ from: "litgleaner-app", type: "cancel", requestId: request.current }, location.origin);
  }, []);
  const openArticle = () => {
    if (!doi) return;
    request.current = crypto.randomUUID();
    setStatus("opening");
    setAttention(null);
    window.postMessage({ from: "litgleaner-app", type: "prepare", paperId: paper.id, requestId: request.current }, location.origin);
  };
  const waiting = status === "opening" || status === "committing" || (status === "prepared" && !attention);
  const focus = () => window.postMessage({ from: "litgleaner-app", type: "focus", requestId: request.current }, location.origin);
  const detail = attention === "verify" ? "PDF 未通过 DOI 核对，请确认原文。"
    : attention === "no-pdf" ? "未找到可用的原文 PDF。"
    : attention === "too-large" ? "原文超过自动下载大小上限。"
    : attention === "site-access" ? "如网站需要登录或首次授权，请打开原文标签页。"
    : attention === "sign-in" ? "网站未提供原文。需要学校登录时，完成登录后会自动继续。"
    : "拾穗在后台下载并核对 PDF，请保留本页。";
  return (
    <>
      {doi && local && (browserAccess === "paired" ? <div className="form-row">
        <button type="button" className="primary sm" disabled={waiting} onClick={openArticle}>
          {waiting ? <Wait inButton>{status === "committing" ? "正在入库…" : "正在自动下载…"}</Wait> : "用当前浏览器下载"}
        </button>
        <span className="tag" role="status">{status === "prepared"
          ? detail
          : status === "failed" ? "下载未完成。请重新发起，或手动补入 PDF。"
          : status === "unconfirmed" ? "未能确认入库结果，请刷新论文查看。"
          : status === "committing" ? "拾穗正在核对并保存 PDF。"
          : "使用当前 Chrome 或 Edge 的学校登录态。"}</span>
        {status === "prepared" && attention && <button type="button" className="ghost sm" onClick={focus}>打开原文标签页</button>}
      </div> : browserAccess === "unpaired" ? <p className="tag">请在当前拾穗页面打开浏览器扩展，选择「绑定当前拾穗地址」，再重新打开此窗口。</p> : <details>
        <summary>用 Chrome 或 Edge 自动补入</summary>
        <p className="tag">在浏览器扩展管理中加载或重新加载 <code>web/browser-extension</code>，然后刷新拾穗。</p>
      </details>)}
      {doi && <p><a className="link" href={doiUrl(doi)} target="_blank" rel="noopener noreferrer">打开论文官网</a> <span className="tag">{doi}</span></p>}
      <p className="tag">使用 WebVPN 时，请从学校图书馆进入相应数据库。网站不支持自动补入时，可下载后拖入 PDF。仅在订阅条款允许时使用云解析或外部模型。</p>
    </>
  );
}

export function AddPaper({ onClose, attachment }: {
  onClose: () => void;
  attachment?: { paper: PdfTarget; onAdded?: () => void };
}) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [committing, setCommitting] = useState(false);
  const dialog = useRef<"open" | "closing" | "committing">("open");
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const found = identify(text);
  const toast = useToast();
  const beginCommit = useCallback(() => {
    if (dialog.current !== "open") return false;
    dialog.current = "committing";
    setCommitting(true);
    return true;
  }, []);
  const endCommit = useCallback(() => {
    dialog.current = "open";
    setCommitting(false);
  }, []);
  const dismiss = () => {
    if (dialog.current !== "open") return;
    dialog.current = "closing";
    onClose();
  };
  const attached = useCallback(() => {
    dialog.current = "closing";
    toast("PDF 已补入这篇论文");
    onClose();
    attachment?.onAdded?.();
  }, [attachment, onClose, toast]);

  const take = useCallback((picked: File | undefined) => {
    if (!picked || dialog.current !== "open") return;
    const problem = checkFile(picked);
    setError(problem);
    setFile(problem ? null : picked);
  }, []);

  // 弹窗开着时，拖到窗口任何位置都算数；同时阻止浏览器直接打开这个文件
  useEffect(() => {
    const onDrop = (event: globalThis.DragEvent) => {
      event.preventDefault();
      setOver(false);
      take(event.dataTransfer?.files[0]);
    };
    const onOver = (event: globalThis.DragEvent) => event.preventDefault();
    window.addEventListener("drop", onDrop);
    window.addEventListener("dragover", onOver);
    return () => {
      window.removeEventListener("drop", onDrop);
      window.removeEventListener("dragover", onOver);
    };
  }, [take]);

  const submit = async () => {
    if (busy || (!file && (attachment || !found))) return;
    setBusy(true);
    setError(null);
    try {
      const added = file ? await api.uploadPaper(file, attachment?.paper.id) : await api.addPaper(found!);
      if (!added.paper_id) {
        setError(added.error ?? "没有找到这篇论文");
        return;
      }
      if (attachment) {
        attached();
      } else {
        if (added.error) toast(added.error);
        onClose();
        navigate(paths.paper(added.paper_id));
      }
    } catch (problem) {
      setError(isNotConnected(problem) ? NOT_CONNECTED : problem instanceof Error ? problem.message : "添加失败");
    } finally {
      setBusy(false);
    }
  };

  const hint = file ? null
    : !text.trim() ? null
    : found ? { cls: "ok", text: `识别为${KIND[found.kind]}：${found.value}` }
    : { cls: "bad", text: "认不出这是什么。可以贴 DOI（10. 开头）、arXiv 编号（如 1706.03762）或以 http 开头的论文链接。" };
  const drag = { onDragEnter: (e: DragEvent) => { e.preventDefault(); setOver(true); }, onDragLeave: () => setOver(false) };

  return (
    <Modal onClose={dismiss} dismissible={!committing} title={attachment ? "为这篇补 PDF" : "添加论文"} width={520}>
      {attachment && <p>{attachment.paper.title}</p>}
      {attachment && !file && <BrowserFulltext paper={attachment.paper} onAdded={attached} beginCommit={beginCommit} endCommit={endCommit} />}
      {!committing && <div className={`drop${over ? " over" : ""}`} {...drag}>
        {file
          ? <><b>{file.name}</b> · {(file.size / 1024 / 1024).toFixed(1)} MB <button className="linkbtn" onClick={() => setFile(null)}>换一个</button></>
          : <>把 PDF 拖到这里，或者 <button className="linkbtn" onClick={() => picker.current?.click()}>选择文件</button></>}
        <input ref={picker} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => take(e.target.files?.[0])} />
      </div>}
      {!file && !attachment && (
        <>
          <div className="or">或者</div>
          <div className="form-row">
            <label htmlFor="paper-id">DOI、arXiv 编号或论文链接</label>
            <input id="paper-id" className="field" autoFocus value={text} placeholder="10.1038/nature14539 · 1706.03762 · https://…"
              onChange={(e) => { setText(e.target.value); setError(null); }}
              onKeyDown={(e) => { if (e.key === "Enter" && found && !busy) void submit(); }} />
          </div>
        </>
      )}
      <div className={`hint-line ${error ? "bad" : hint?.cls ?? ""}`} role="status">{error ?? hint?.text}</div>
      {attachment && file && <p className="tag">请确认有权处理这份 PDF；若使用云解析，文件会发送给已配置的解析服务。</p>}
      {!committing && <div className="dialog-actions">
        <button className="ghost" onClick={dismiss}>取消</button>
        <button className="primary" disabled={busy || (!file && !found)} onClick={() => void submit()}>{busy ? <Wait inButton>正在添加…</Wait> : attachment ? "添加到这篇论文" : "添加并打开"}</button>
      </div>}
    </Modal>
  );
}
