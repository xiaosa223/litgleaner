import { useEffect, useReducer, useRef, useState } from "react";
import { api } from "./api";
import { attentionText, installHint, isLocalApp, onExtensionMessage, pairingHint, postToExtension, watchBrowserAccess, type BrowserAccess } from "./browserBridge";
import { BATCH_LIMIT, batchReducer, current, planBatch, waitBeforeNext, type BatchFailure, type BatchPaper } from "./browserBatchQueue";
import { useI18n } from "./i18n";
import { Wait } from "./Wait";

const PAPER_TIMEOUT_MS = 3 * 60_000;

export type BatchResult = { attached: string[]; failed: BatchFailure[]; cancelled: boolean };

function useBatchRequests(state: ReturnType<typeof planBatch>, dispatch: (event: Parameters<typeof batchReducer>[1]) => void) {
  const request = useRef<{ id: string; paperId: string } | null>(null);
  const paper = current(state);
  useEffect(() => onExtensionMessage(({ type, requestId, reason }) => {
    const active = request.current;
    if (!active || active.id !== requestId) return;
    const fail = (why: string) => {
      request.current = null;
      dispatch({ type: "failed", reason: why, at: Date.now() });
    };
    if (type === "prepare-failed") fail("prepare");
    if (type === "browser-attention") {
      if (reason === "closed") fail("closed");
      else dispatch({ type: "attention", reason: reason ?? "site-access", at: Date.now() });
    }
    if (type === "ready-to-attach") {
      dispatch({ type: "resumed" });
      postToExtension("commit-pdf", { requestId: active.id });
    }
    if (type === "attach-failed") fail("verify");
    if (type === "attached") void api.paper(active.paperId).then((updated) => {
      if (request.current?.id !== active.id) return;
      request.current = null;
      dispatch(updated.has_pdf ? { type: "attached", at: Date.now() } : { type: "failed", reason: "unconfirmed", at: Date.now() });
    }).catch(() => fail("unconfirmed"));
  }), [dispatch]);
  useEffect(() => {
    if (state.phase !== "running" || !paper || request.current?.paperId === paper.id) return;
    request.current = { id: crypto.randomUUID(), paperId: paper.id };
    postToExtension("prepare", { paperId: paper.id, requestId: request.current.id });
  }, [state.phase, paper]);
  useEffect(() => {
    if (state.phase !== "running") return;
    const timer = window.setTimeout(() => {
      if (request.current) postToExtension("cancel", { requestId: request.current.id });
      request.current = null;
      dispatch({ type: "failed", reason: "timeout", at: Date.now() });
    }, PAPER_TIMEOUT_MS);
    return () => window.clearTimeout(timer);
  }, [state.phase, state.index, dispatch]);
  useEffect(() => {
    if (state.phase === "cancelled" && request.current) {
      postToExtension("cancel", { requestId: request.current.id });
      request.current = null;
    }
  }, [state.phase]);
  useEffect(() => () => {
    if (request.current) postToExtension("cancel", { requestId: request.current.id });
  }, []);
  return {
    focus: () => request.current && postToExtension("focus", { requestId: request.current.id }),
    skip: () => {
      if (request.current) postToExtension("cancel", { requestId: request.current.id });
      request.current = null;
      dispatch({ type: "failed", reason: "skipped", at: Date.now() });
    },
  };
}

function Summary({ succeeded, failed }: { succeeded: number; failed: BatchFailure[] }) {
  const { ui, msg, t } = useI18n();
  return (
    <div role="status">
      <p>
        {t(msg.browserBridge.batchSummaryLine, { succeeded })}
        {failed.length ? t(msg.browserBridge.batchSummaryFailedSuffix, { failed: failed.length }) : msg.browserBridge.batchSummaryDonePeriod}
      </p>
      {failed.length > 0 && <ul>
        {failed.map((item) => (
          <li key={item.id}>
            {item.title} <span className="tag">{item.reason === "skipped" ? msg.browserBridge.batchSkipped : attentionText(item.reason, ui)}</span>
          </li>
        ))}
      </ul>}
    </div>
  );
}

export function BrowserBatch({ papers, onDone }: { papers: BatchPaper[]; onDone?: (result: BatchResult) => void }) {
  const { ui, msg, t } = useI18n();
  const [state, dispatch] = useReducer(batchReducer, papers, planBatch);
  const [access, setAccess] = useState<BrowserAccess>("missing");
  const [paused, setPaused] = useState<string | null>(null);
  const reported = useRef(false);
  const { focus, skip } = useBatchRequests(state, dispatch);
  useEffect(() => watchBrowserAccess(setAccess), []);
  useEffect(() => onExtensionMessage(({ type, reason }) => {
    if (type === "browser-attention") setPaused(reason ?? null);
  }), []);
  useEffect(() => {
    if (state.phase !== "cooldown") return;
    const timer = window.setTimeout(() => dispatch({ type: "next", at: Date.now() }), waitBeforeNext(state, Date.now()));
    return () => window.clearTimeout(timer);
  }, [state]);
  useEffect(() => {
    if (reported.current || (state.phase !== "finished" && state.phase !== "cancelled")) return;
    reported.current = true;
    onDone?.({ attached: state.succeeded, failed: state.failed, cancelled: state.phase === "cancelled" });
  }, [state, onDone]);
  const paper = current(state);
  if (!isLocalApp() || access === "missing") return <p className="tag">{installHint(ui)}</p>;
  if (access === "unpaired") return <p className="tag">{pairingHint(ui)}</p>;
  if (!state.queue.length) return <p className="tag">{msg.browserBridge.batchNothingMissing}</p>;
  if (state.phase === "idle") return (
    <div className="form-row">
      <p>
        {t(msg.browserBridge.batchIntro, { count: state.queue.length })}
        {state.overflow > 0 && t(msg.browserBridge.batchOverflow, { limit: BATCH_LIMIT, overflow: state.overflow })}
      </p>
      <button type="button" className="primary sm" onClick={() => dispatch({ type: "start", at: Date.now() })}>{msg.browserBridge.batchStartBtn}</button>
    </div>
  );
  if (state.phase === "finished" || state.phase === "cancelled") return (
    <>
      {state.phase === "cancelled" && <p>{msg.browserBridge.batchCancelled}</p>}
      <Summary succeeded={state.succeeded.length} failed={state.failed} />
    </>
  );
  const position = Math.min(state.index + 1, state.queue.length);
  return (
    <div className="form-row">
      <p role="status">{state.phase === "cooldown"
        ? <Wait>{t(msg.browserBridge.batchCooldownWait, { pos: position, total: state.queue.length })}</Wait>
        : <Wait>{t(msg.browserBridge.batchPaperWait, { pos: position, total: state.queue.length, title: paper?.title ?? "" })}</Wait>}</p>
      {state.phase === "paused" && <>
        <p className="tag">{t(msg.browserBridge.batchPausedPrefix, { reason: attentionText(paused, ui) })}</p>
        <button type="button" className="ghost sm" onClick={focus}>{msg.addPaper.openOriginalTab}</button>
        <button type="button" className="ghost sm" onClick={skip}>{msg.browserBridge.batchSkipBtn}</button>
      </>}
      <p className="tag">{t(msg.browserBridge.batchProgress, { succeeded: state.succeeded.length, failed: state.failed.length })}</p>
      <button type="button" className="ghost sm" onClick={() => dispatch({ type: "cancel" })}>{msg.common.cancel}</button>
    </div>
  );
}
