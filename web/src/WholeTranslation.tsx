// 整篇翻译（第 12.3 节）：先估算费用，用户确认后排入后台任务；翻译过程中按段显示，可以继续阅读。
import { useCallback, useEffect, useRef, useState } from "react";
import { api, missingModel } from "./api";
import { useI18n } from "./i18n";
import { useModelSetup } from "./ModelSetup";
import type { TranslationPlan } from "./types";
import { Modal } from "./ui";
import { Wait } from "./Wait";

const POLL_MS = 3000;
const running = (plan: TranslationPlan | null) => plan?.state === "queued" || plan?.state === "retrying";

/** 后台整篇翻译的进度。排队或进行中时每 3 秒查一次，并让译文重新读缓存。 */
export function useWholeTranslation(paperId: string, enabled: boolean, onProgress: () => void) {
  const { msg } = useI18n();
  const estimateFailedRef = useRef(msg.reader.wholeEstimateFailed);
  estimateFailedRef.current = msg.reader.wholeEstimateFailed;
  const [plan, setPlan] = useState<TranslationPlan | null>(null);
  const [failure, setFailure] = useState<{ needsModel: boolean; message: string } | null>(null);
  // 没有可翻译的正文（还没解析完）时不查，免得接口报错
  const refresh = useCallback(() => {
    if (!enabled) {
      setPlan(null);
      setFailure(null);
      return Promise.resolve();
    }
    return api.translationPlan(paperId).then(
      (next) => { setPlan(next); setFailure(null); },
      (error: unknown) => {
        setPlan(null);
        setFailure({
          needsModel: missingModel(error) !== null,
          message: error instanceof Error ? error.message : estimateFailedRef.current,
        });
      },
    );
  }, [paperId, enabled]);
  useEffect(() => void refresh(), [refresh]);
  useEffect(() => {
    if (!running(plan)) return;
    const timer = window.setTimeout(() => {
      onProgress();
      void refresh();
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [plan, refresh, onProgress]);
  useEffect(() => {
    if (plan?.state === "done") onProgress(); // 最后一批译文
  }, [plan?.state, onProgress]);
  const confirm = useCallback(async () => setPlan(await api.confirmTranslationPlan(paperId)), [paperId]);
  return { plan, failure, refresh, confirm, running: running(plan) };
}

export function WholeTranslationDialog({ plan, failure, onConfirm, onRefresh, onClose }: {
  plan: TranslationPlan | null; failure: { needsModel: boolean; message: string } | null;
  onConfirm: () => Promise<void>; onRefresh: () => Promise<void>; onClose: () => void;
}) {
  const { msg, t } = useI18n();
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const requireModel = useModelSetup();
  const costText = (value: TranslationPlan): string => {
    if (value.estimated_usd === null) return msg.reader.wholeEstimateMissing;
    const amount = value.estimated_usd < 0.01 ? value.estimated_usd.toFixed(4) : value.estimated_usd.toFixed(2);
    return t(msg.reader.wholeEstimateCost, { amount });
  };
  const start = async (): Promise<void> => {
    setSending(true);
    try {
      await onConfirm();
      onClose();
    } catch (e) {
      const task = missingModel(e);
      if (task !== null) {
        setError(msg.reader.wholeMissingModelError);
        requireModel(task || "translate", () => void start());
        return;
      }
      setError(e instanceof Error ? e.message : msg.reader.wholeQueueFailed);
    } finally {
      setSending(false);
    }
  };
  return (
    <Modal title={msg.reader.wholeDialogTitle} onClose={onClose} width={440}>
      {!plan && failure?.needsModel ? (
        <p>{msg.reader.wholeConfigPrompt}{" "}
          <button className="linkbtn" onClick={() => requireModel("translate", () => void onRefresh())}>{msg.reader.wholeConfigureNow}</button>
        </p>
      ) : !plan && failure ? (
        <p style={{ color: "var(--warn)" }}>{failure.message}</p>
      ) : !plan ? <p><Wait>{msg.reader.wholeEstimating}</Wait></p> : plan.pending === 0 ? (
        <p>{t(msg.reader.wholeAllDone, { n: plan.paragraphs })}</p>
      ) : running(plan) ? (
        <><p><Wait>{t(msg.reader.wholeRunningProgress, { pending: plan.pending, total: plan.paragraphs })}</Wait></p>
        <p className="d">{msg.reader.wholeRunningHint}</p></>
      ) : (
        <>
          <p>{t(msg.reader.wholePendingSummary, { pending: plan.pending, total: plan.paragraphs, chars: plan.characters.toLocaleString() })}</p>
          <p className="d">{costText(plan)}</p>
          {plan.state === "failed" && plan.error && <p style={{ color: "var(--warn)" }}>{t(msg.reader.wholePendingFailed, { error: plan.error })}</p>}
          <p className="d">{msg.reader.wholePendingHint}</p>
        </>
      )}
      {error && <p style={{ color: "var(--warn)" }}>{error}</p>}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 12 }}>
        <button className="ghost" onClick={onClose}>{plan && plan.pending > 0 && !running(plan) ? msg.common.cancel : msg.common.close}</button>
        {plan && plan.pending > 0 && !running(plan) && (
          <button className="primary" disabled={sending} onClick={() => void start()}>{msg.reader.wholeStartBtn}</button>
        )}
      </div>
    </Modal>
  );
}
