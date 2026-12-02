// 添加论文：贴 DOI、arXiv 编号、链接，或拖入 PDF（第 12.8 节）。任何页面都能打开。
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { api, isNotConnected } from "./api";
import { BrowserBatch, type BatchResult } from "./BrowserBatch";
import type { BatchPaper } from "./browserBatchQueue";
import { attentionText, installHint, isLocalApp, onExtensionMessage, pairingHint, postToExtension, watchBrowserAccess, type BrowserAccess } from "./browserBridge";
import { useI18n } from "./i18n";
import { doiUrl, identify } from "./identify";
import { InstitutionalFulltext } from "./InstitutionalFulltext";
import { navigate, paths } from "./router";
import { Modal, useToast } from "./ui";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

const MAX_BYTES = 100 * 1024 * 1024;

type PdfTarget = { id: string; title: string };

export function AttachPdf({ paper, onAdded }: { paper: PdfTarget; onAdded?: () => void }) {
  const { msg } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="ghost sm" onClick={() => setOpen(true)}>{msg.addPaper.attachBtn}</button>
      {open && <AddPaper onClose={() => setOpen(false)} attachment={{ paper, onAdded }} />}
    </>
  );
}

function BrowserFulltext({ paper, onAdded, beginCommit, endCommit }: {
  paper: PdfTarget; onAdded: () => void; beginCommit: () => boolean; endCommit: () => void;
}) {
  const { ui, msg } = useI18n();
  const [metadata] = useAsync(() => api.paper(paper.id), [paper.id]);
  const [browserAccess, setBrowserAccess] = useState<BrowserAccess>("missing");
  const [status, setStatus] = useState<"idle" | "opening" | "prepared" | "committing" | "failed" | "unconfirmed">("idle");
  const [attention, setAttention] = useState<string | null>(null);
  const request = useRef<string | null>(null);
  const committing = useRef(false);
  const doi = metadata.state === "ready" ? metadata.data.doi : null;
  const local = isLocalApp();
  useEffect(() => watchBrowserAccess(setBrowserAccess), []);
  useEffect(() => onExtensionMessage(({ type, requestId, reason }) => {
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
  }), [onAdded, paper.id, beginCommit, endCommit]);
  useEffect(() => {
    if (status === "committing" && request.current) postToExtension("commit-pdf", { requestId: request.current });
  }, [status]);
  useEffect(() => {
    if (status !== "opening" && status !== "prepared") return;
    const timer = window.setTimeout(() => setStatus("failed"), status === "opening" ? 6000 : 15 * 60_000);
    return () => window.clearTimeout(timer);
  }, [status]);
  useEffect(() => () => {
    if (request.current) postToExtension("cancel", { requestId: request.current });
  }, []);
  const openArticle = () => {
    if (!doi) return;
    request.current = crypto.randomUUID();
    setStatus("opening");
    setAttention(null);
    postToExtension("prepare", { paperId: paper.id, requestId: request.current });
  };
  const waiting = status === "opening" || status === "committing" || (status === "prepared" && !attention);
  const focus = () => {
    if (request.current) postToExtension("focus", { requestId: request.current });
  };
  return (
    <>
      {doi && local && (browserAccess === "paired" ? <div className="form-row">
        <button type="button" className="primary sm" disabled={waiting} onClick={openArticle}>
          {waiting ? <Wait inButton>{status === "committing" ? msg.addPaper.browserCommitting : msg.addPaper.browserDownloading}</Wait> : msg.addPaper.browserDownloadBtn}
        </button>
        <span className="tag" role="status">{status === "prepared"
          ? attentionText(attention, ui)
          : status === "failed" ? msg.addPaper.browserFailedHint
          : status === "unconfirmed" ? msg.addPaper.browserUnconfirmedHint
          : status === "committing" ? msg.addPaper.browserCommittingHint
          : msg.addPaper.browserReadyHint}</span>
        {status === "prepared" && attention && <button type="button" className="ghost sm" onClick={focus}>{msg.addPaper.openOriginalTab}</button>}
      </div> : browserAccess === "unpaired" ? <p className="tag">{pairingHint(ui)}</p> : <details>
        <summary>{msg.addPaper.chromeEdgeAutoTitle}</summary>
        <p className="tag">{installHint(ui)}</p>
      </details>)}
      {doi && <p><a className="link" href={doiUrl(doi)} target="_blank" rel="noopener noreferrer">{msg.addPaper.openPaperSite}</a> <span className="tag">{doi}</span></p>}
      <p className="tag">{msg.addPaper.webVpnNotice}</p>
    </>
  );
}

export function BatchAttachPdf({ papers, onDone }: { papers: BatchPaper[]; onDone?: (result: BatchResult) => void }) {
  const { msg, t } = useI18n();
  const [open, setOpen] = useState(false);
  const missing = papers.filter((paper) => paper.doi && !paper.has_pdf).length;
  if (!missing) return null;
  return (
    <>
      <button type="button" className="ghost sm" onClick={() => setOpen(true)}>{t(msg.addPaper.batchOpenBtn, { n: missing })}</button>
      {open && <Modal onClose={() => setOpen(false)} title={msg.addPaper.batchModalTitle} width={560}>
        <BrowserBatch papers={papers} onDone={onDone} />
      </Modal>}
    </>
  );
}

export function AddPaper({ onClose, attachment }: {
  onClose: () => void;
  attachment?: { paper: PdfTarget; onAdded?: () => void };
}) {
  const { msg, t, errorText } = useI18n();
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
    toast(msg.addPaper.pdfAttached);
    onClose();
    attachment?.onAdded?.();
  }, [attachment, msg.addPaper.pdfAttached, onClose, toast]);

  const take = useCallback((picked: File | undefined) => {
    if (!picked || dialog.current !== "open") return;
    const problem = picked.type !== "application/pdf" && !picked.name.toLowerCase().endsWith(".pdf")
      ? msg.addPaper.onlyPdf
      : picked.size > MAX_BYTES
        ? msg.addPaper.tooLarge
        : null;
    setError(problem);
    setFile(problem ? null : picked);
  }, [msg.addPaper.onlyPdf, msg.addPaper.tooLarge]);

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
        setError(added.error ?? msg.addPaper.paperNotFound);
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
      setError(isNotConnected(problem) ? msg.common.notConnected : problem instanceof Error ? problem.message : msg.addPaper.addFailed);
    } finally {
      setBusy(false);
    }
  };

  const kindNames = {
    doi: msg.addPaper.kindDoi,
    arxiv: msg.addPaper.kindArxiv,
    url: msg.addPaper.kindUrl,
  } as const;
  const hint = file ? null
    : !text.trim() ? null
    : found ? { cls: "ok", text: t(msg.addPaper.identifiedAs, { kind: kindNames[found.kind], value: found.value }) }
    : { cls: "bad", text: msg.addPaper.unrecognizedId };
  const drag = { onDragEnter: (e: DragEvent) => { e.preventDefault(); setOver(true); }, onDragLeave: () => setOver(false) };

  return (
    <Modal onClose={dismiss} dismissible={!committing} title={attachment ? msg.addPaper.attachTitle : msg.addPaper.addTitle} width={520}>
      {attachment && <p>{attachment.paper.title}</p>}
      {attachment && !file && <BrowserFulltext paper={attachment.paper} onAdded={attached} beginCommit={beginCommit} endCommit={endCommit} />}
      {attachment && !file && !committing && <InstitutionalFulltext paperId={attachment.paper.id} onAdded={attached} />}
      {!committing && <div className={`drop${over ? " over" : ""}`} {...drag}>
        {file
          ? <><b>{file.name}</b> · {(file.size / 1024 / 1024).toFixed(1)} MB <button className="linkbtn" onClick={() => setFile(null)}>{msg.addPaper.changeFile}</button></>
          : <>{msg.addPaper.dropHint} <button className="linkbtn" onClick={() => picker.current?.click()}>{msg.addPaper.pickFile}</button></>}
        <input ref={picker} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => take(e.target.files?.[0])} />
      </div>}
      {!file && !attachment && (
        <>
          <div className="or">{msg.addPaper.or}</div>
          <div className="form-row">
            <label htmlFor="paper-id">{msg.addPaper.idLabel}</label>
            <input id="paper-id" className="field" autoFocus value={text} placeholder="10.1038/nature14539 · 1706.03762 · https://…"
              onChange={(e) => { setText(e.target.value); setError(null); }}
              onKeyDown={(e) => { if (e.key === "Enter" && found && !busy) void submit(); }} />
          </div>
        </>
      )}
      <div className={`hint-line ${error ? "bad" : hint?.cls ?? ""}`} role="status">{error ? errorText(error) : hint?.text}</div>
      {attachment && file && <p className="tag">{msg.addPaper.cloudParserNotice}</p>}
      {!committing && <div className="dialog-actions">
        <button className="ghost" onClick={dismiss}>{msg.common.cancel}</button>
        <button className="primary" disabled={busy || (!file && !found)} onClick={() => void submit()}>{busy ? <Wait inButton>{msg.addPaper.adding}</Wait> : attachment ? msg.addPaper.attachSubmit : msg.addPaper.addOpen}</button>
      </div>}
    </Modal>
  );
}
