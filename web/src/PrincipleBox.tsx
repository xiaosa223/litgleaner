import { Pause, Play, SkipBack, SkipForward, ZoomIn, ZoomOut } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Quote } from "./guidance";
import { useI18n } from "./i18n";
import { useModelSetup } from "./ModelSetup";
import {
  canCancelPrinciple,
  canConfirmPrinciple,
  classifyPrincipleError,
  confirmPrincipleWithSetup,
  describePrincipleEstimate,
  evaluatePrinciplePoll,
  isPrincipleActive,
  PRINCIPLE_POLL_MS,
  shouldPollPrinciple,
  verifiedStepQuote,
  type PrincipleEstimateItem,
  type PrincipleMode,
  type PrincipleStep,
  type PrincipleView,
} from "./principle";
import { AuthorQuote, ModelText, useToast } from "./ui";
import { Wait } from "./Wait";

function formatEstimateLine(
  item: PrincipleEstimateItem,
  msg: ReturnType<typeof useI18n>["msg"],
  t: ReturnType<typeof useI18n>["t"],
): string {
  switch (item.kind) {
    case "storyboard_reused":
      return msg.principle.costStoryboardReused;
    case "storyboard_unknown":
      return msg.principle.costStoryboardUnknown;
    case "storyboard_less_than_mill":
      return msg.principle.costStoryboardLess;
    case "storyboard_amount":
      return t(msg.principle.costStoryboardAmount, { amount: item.amount });
    case "image_unknown":
      return msg.principle.costImageUnknown;
    case "image_less_than_mill":
      return msg.principle.costImageLess;
    case "image_amount":
      return t(msg.principle.costImageAmount, { amount: item.amount });
  }
}

function SvgPlayer({ steps, onJump }: { steps: PrincipleStep[]; onJump: (quote: Quote) => void }) {
  const { msg } = useI18n();
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [zoomed, setZoomed] = useState(false);

  useEffect(() => {
    if (!playing || steps.length <= 1) return;
    const timer = window.setInterval(() => setIdx((n) => (n + 1) % steps.length), 2400);
    return () => window.clearInterval(timer);
  }, [playing, steps.length]);

  const safeIdx = Math.min(idx, Math.max(0, steps.length - 1));
  const step = steps[safeIdx];
  if (!step) return null;
  const width = 320;
  const count = Math.max(1, steps.length);
  const gap = (width - 40) / Math.max(1, count - 1);
  const verifiedQuote = verifiedStepQuote(step);

  return (
    <div className={`principle-player${zoomed ? " zoomed" : ""}`}>
      <svg className="principle-svg" viewBox={`0 0 ${width} 120`} role="img" aria-label={step.title}>
        <line x1="20" y1="30" x2={width - 20} y2="30" stroke="var(--line)" strokeWidth="2" />
        {steps.map((s, i) => {
          const cx = count === 1 ? width / 2 : 20 + i * gap;
          const active = i === safeIdx;
          return (
            <g key={s.step_index} style={{ cursor: "pointer" }} onClick={() => setIdx(i)}>
              <circle
                cx={cx}
                cy={30}
                r={active ? 11 : 8}
                fill={active ? "var(--accent)" : "var(--surface-2)"}
                stroke="var(--line)"
                strokeWidth="1.5"
              />
              <text x={cx} y={34} textAnchor="middle" fontSize="10" fill={active ? "var(--on-primary)" : "var(--text)"}>
                {i + 1}
              </text>
            </g>
          );
        })}
        <rect x="10" y="50" width={width - 20} height="62" rx="8" fill="var(--fill)" />
        <text x="20" y="70" fontSize="12" fontWeight="600" fill="var(--text)">{step.title.slice(0, 32)}</text>
        {step.formula && <text x="20" y="90" fontSize="11" fontFamily="monospace" fill="var(--accent)">{step.formula.slice(0, 42)}</text>}
        <text x="20" y="104" fontSize="10" fill="var(--muted)">
          {step.values.slice(0, 3).map((v) => `${v.label}=${v.value}`).join(" · ").slice(0, 48)}
        </text>
      </svg>
      <div className="row" style={{ gap: 6, marginTop: 6 }}>
        <button type="button" className="iconx" aria-label={msg.principle.prevStep} onClick={() => setIdx((n) => (n - 1 + steps.length) % steps.length)}>
          <SkipBack size={14} />
        </button>
        <button type="button" className="iconx" aria-label={playing ? msg.principle.pause : msg.principle.play} onClick={() => setPlaying((p) => !p)}>
          {playing ? <Pause size={14} /> : <Play size={14} />}
        </button>
        <button type="button" className="iconx" aria-label={msg.principle.nextStep} onClick={() => setIdx((n) => (n + 1) % steps.length)}>
          <SkipForward size={14} />
        </button>
        <span className="tag" style={{ marginLeft: 4 }}>{safeIdx + 1} / {steps.length}</span>
        <button
          type="button"
          className="iconx"
          style={{ marginLeft: "auto" }}
          aria-label={zoomed ? msg.principle.zoomOut : msg.principle.zoomIn}
          onClick={() => setZoomed((z) => !z)}
        >
          {zoomed ? <ZoomOut size={14} /> : <ZoomIn size={14} />}
        </button>
      </div>
      <div style={{ marginTop: 6 }}><ModelText text={step.caption} /></div>
      {verifiedQuote && (
        <AuthorQuote
          quote={verifiedQuote.quote}
          page={verifiedQuote.page}
          label={msg.principle.verifiedQuoteLabel}
          onJump={verifiedQuote.page !== null ? () => onJump({ quote: verifiedQuote.quote, page: verifiedQuote.page! }) : undefined}
        />
      )}
    </div>
  );
}

export function PrincipleBox({ paperId, canAsk, onJump }: {
  paperId: string; canAsk: boolean; onJump: (quote: Quote) => void;
}) {
  const { msg, t, errorText } = useI18n();
  const toast = useToast();
  const requireModel = useModelSetup();

  const [view, setView] = useState<PrincipleView | null>(null);
  const [mode, setMode] = useState<PrincipleMode>("code");
  const [confirmMode, setConfirmMode] = useState<PrincipleMode | null>(null);
  const [busyAction, setBusyAction] = useState<"enable" | "prepare" | "submit" | "cancel" | "refresh" | null>(null);
  const [pollingPlanHash, setPollingPlanHash] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const paperRef = useRef(paperId);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const isStalePaper = useCallback(
    (targetPaperId: string) => !aliveRef.current || paperRef.current !== targetPaperId,
    [],
  );

  const formatPrincipleError = useCallback(
    (error: unknown, fallback: string): string => {
      const classified = classifyPrincipleError(error);
      if (classified.kind === "principle_busy") return msg.errors.principle_busy;
      if (classified.kind === "principle_budget_exceeded") return msg.errors.principle_budget_exceeded;
      if (classified.kind === "budget_exceeded") return msg.errors.budget_exceeded;
      if (classified.kind === "api_error") return errorText(classified.message);
      return fallback;
    },
    [errorText, msg.errors],
  );

  // 切换论文或开关可用性变化时重新拉取最新视图，并重置本篇临时状态
  useEffect(() => {
    paperRef.current = paperId;
    setView(null);
    setConfirmMode(null);
    setBusyAction(null);
    setPollingPlanHash(null);
    setNotice(null);
    if (!canAsk) return;

    const controller = new AbortController();
    api.principle(paperId, controller.signal).then(
      (next) => {
        if (controller.signal.aborted || isStalePaper(paperId)) return;
        setView(next);
        if (next.enabled && isPrincipleActive(next.jobs[modeRef.current])) {
          setPollingPlanHash(next.plan_hash);
        }
      },
      (error: unknown) => {
        if (controller.signal.aborted || isStalePaper(paperId)) return;
        setNotice(formatPrincipleError(error, msg.principle.loadFailed));
      },
    );
    return () => {
      controller.abort();
    };
  }, [canAsk, formatPrincipleError, isStalePaper, msg.principle.loadFailed, paperId]);

  const activePollNeeded = shouldPollPrinciple(view, mode, pollingPlanHash);

  // 仅当当前模式处于 queued/running/retrying 且计划指纹未变化时定时轮询 GET
  useEffect(() => {
    if (!canAsk || !activePollNeeded || pollingPlanHash === null) return;
    const expectedHash = pollingPlanHash;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api.principle(paperId, controller.signal).then(
        (next) => {
          if (controller.signal.aborted || isStalePaper(paperId)) return;
          setView(next);
          const transition = evaluatePrinciplePoll(expectedHash, next, mode);
          if (transition.kind === "continue") return;
          setPollingPlanHash(null);
          if (transition.kind === "plan_changed") {
            setConfirmMode(null);
            setNotice(msg.principle.planChangedNotice);
          } else if (transition.kind === "configuration_required") {
            setNotice(msg.principle.statusConfigRequired);
          } else if (transition.kind === "budget_exceeded") {
            setNotice(msg.principle.statusBudgetExceeded);
          }
        },
        (error: unknown) => {
          if (controller.signal.aborted || isStalePaper(paperId)) return;
          setPollingPlanHash(null);
          setNotice(formatPrincipleError(error, msg.principle.loadFailed));
        },
      );
    }, PRINCIPLE_POLL_MS);

    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [activePollNeeded, canAsk, formatPrincipleError, isStalePaper, mode, msg.principle, paperId, pollingPlanHash, view]);

  if (!canAsk) return null;
  if (!view && !notice) return null;

  const refreshView = async () => {
    const target = paperId;
    setBusyAction("refresh");
    setNotice(null);
    try {
      const next = await api.principle(target);
      if (isStalePaper(target)) return;
      setView(next);
      setPollingPlanHash(next.enabled && isPrincipleActive(next.jobs[mode]) ? next.plan_hash : null);
    } catch (error) {
      if (!isStalePaper(target)) {
        setNotice(formatPrincipleError(error, msg.principle.loadFailed));
      }
    } finally {
      if (!isStalePaper(target)) setBusyAction(null);
    }
  };

  const enable = async () => {
    const target = paperId;
    setBusyAction("enable");
    setNotice(null);
    try {
      await api.savePrincipleSetting(true);
      const next = await api.principle(target);
      if (isStalePaper(target)) return;
      setView(next);
      setPollingPlanHash(next.enabled && isPrincipleActive(next.jobs[mode]) ? next.plan_hash : null);
    } catch (error) {
      const text = formatPrincipleError(error, msg.principle.enableFailed);
      if (!isStalePaper(target)) {
        setNotice(text);
        toast(text);
      }
    } finally {
      if (!isStalePaper(target)) setBusyAction(null);
    }
  };

  const submitGenerate = async (targetMode: PrincipleMode, planHash: string) => {
    const targetPaper = paperId;
    setBusyAction("submit");
    setNotice(null);
    await confirmPrincipleWithSetup(
      {
        fetchView: (id) => api.principle(id),
        postGenerate: (id, body) => api.generatePrinciple(id, body),
        requireModel: (task, resume) => {
          setBusyAction(null);
          requireModel(task || "principle", () => {
            if (!isStalePaper(targetPaper)) {
              setBusyAction("submit");
              resume();
            }
          });
        },
        onComplete: (next) => {
          setView(next);
          setConfirmMode(null);
          setBusyAction(null);
          setPollingPlanHash(isPrincipleActive(next.jobs[targetMode]) ? next.plan_hash : null);
        },
        onError: (error) => {
          const text = formatPrincipleError(error, msg.principle.generateFailed);
          setNotice(text);
          setBusyAction(null);
          toast(text);
          void api.principle(targetPaper).then(
            (latest) => {
              if (!isStalePaper(targetPaper)) setView(latest);
            },
            () => undefined,
          );
        },
        isStale: () => isStalePaper(targetPaper),
      },
      targetPaper,
      targetMode,
      planHash,
    );
  };

  const prepareConfirm = async (targetMode: PrincipleMode) => {
    const targetPaper = paperId;
    setBusyAction("prepare");
    setNotice(null);
    try {
      const latest = await api.principle(targetPaper);
      if (isStalePaper(targetPaper)) return;
      setView(latest);
      if (!latest.configured) {
        setBusyAction(null);
        requireModel("principle", () => {
          if (!isStalePaper(targetPaper)) {
            void prepareConfirm(targetMode);
          }
        });
        return;
      }
      setConfirmMode(targetMode);
      setBusyAction(null);
    } catch (error) {
      if (!isStalePaper(targetPaper)) {
        setBusyAction(null);
        setNotice(formatPrincipleError(error, msg.principle.loadFailed));
      }
    }
  };

  const cancelQueued = async (targetMode: PrincipleMode) => {
    if (!view) return;
    const targetPaper = paperId;
    setBusyAction("cancel");
    setNotice(null);
    try {
      const next = await api.cancelPrinciple(targetPaper, { plan_hash: view.plan_hash, mode: targetMode });
      if (isStalePaper(targetPaper)) return;
      setView(next);
      if (!isPrincipleActive(next.jobs[targetMode])) {
        setPollingPlanHash(null);
      }
    } catch (error) {
      if (!isStalePaper(targetPaper)) {
        const text = formatPrincipleError(error, msg.principle.cancelFailed);
        setNotice(text);
        toast(text);
      }
    } finally {
      if (!isStalePaper(targetPaper)) setBusyAction(null);
    }
  };

  const switchMode = (nextMode: PrincipleMode) => {
    setMode(nextMode);
    setConfirmMode(null);
    setNotice(null);
    if (view?.enabled && isPrincipleActive(view.jobs[nextMode])) {
      setPollingPlanHash(view.plan_hash);
    } else {
      setPollingPlanHash(null);
    }
  };

  if (!view) {
    return (
      <div className="sec principle-box">
        <h4>{msg.principle.title}</h4>
        <div className="warnbox" role="alert">{notice}</div>
        <button type="button" className="ghost sm" style={{ marginTop: 8 }} disabled={busyAction !== null} onClick={() => void refreshView()}>
          {msg.principle.refreshBtn}
        </button>
      </div>
    );
  }

  const job = view.jobs[mode];
  const result = view.results[mode];
  const active = isPrincipleActive(job);
  const estimates = describePrincipleEstimate(view, mode);

  const activeText =
    job === "running" ? msg.principle.statusRunning :
    job === "retrying" ? msg.principle.statusRetrying :
    msg.principle.statusQueued;

  return (
    <div className="sec principle-box">
      <h4>{msg.principle.title}</h4>
      {!view.enabled ? (
        <div className="step">
          <div className="tag">{msg.principle.intro}</div>
          {notice && <div className="warnbox" role="alert" style={{ marginTop: 8 }}>{notice}</div>}
          <button
            type="button"
            className="ghost sm"
            style={{ marginTop: 8 }}
            disabled={busyAction !== null}
            onClick={() => void enable()}
          >
            {busyAction === "enable" ? <Wait inButton>{msg.principle.enablingBtn}</Wait> : msg.principle.enableBtn}
          </button>
        </div>
      ) : (
        <div className="step">
          <div className="seg" role="group" aria-label={msg.principle.modeGroup} style={{ marginBottom: 8 }}>
            <button type="button" aria-pressed={mode === "code"} onClick={() => switchMode("code")}>
              {msg.principle.modeCode}
            </button>
            <button type="button" aria-pressed={mode === "image_gif"} onClick={() => switchMode("image_gif")}>
              {msg.principle.modeImageGif}
            </button>
          </div>

          {notice && <div className="warnbox" role="alert" style={{ marginBottom: 8 }}>{notice}</div>}

          {result ? (
            <>
              <div style={{ fontWeight: 600, fontSize: 13 }}>{result.title}</div>
              <p className="tag" style={{ margin: "4px 0 8px" }}>{result.summary}</p>
              {result.mode === "image_gif" && (
                <div className="principle-warn" role="alert">
                  {msg.principle.gifWarning}
                </div>
              )}
              {result.mode === "image_gif" && result.gif_url && (
                <img src={result.gif_url} alt={result.title} style={{ width: "100%", borderRadius: 8, margin: "8px 0" }} />
              )}
              <SvgPlayer key={`${result.id}:${mode}`} steps={result.steps} onJump={onJump} />
            </>
          ) : active ? (
            <div className="gen-wait">
              <Wait>{activeText}</Wait>
              {canCancelPrinciple(job) && (
                <button
                  type="button"
                  className="ghost sm"
                  style={{ marginTop: 8 }}
                  disabled={busyAction !== null}
                  onClick={() => void cancelQueued(mode)}
                >
                  {busyAction === "cancel" ? <Wait inButton>{msg.principle.cancellingBtn}</Wait> : msg.principle.cancelQueueBtn}
                </button>
              )}
            </div>
          ) : (
            <>
              {job === "failed" && <div className="warnbox" style={{ marginBottom: 8 }}>{msg.principle.statusFailed}</div>}
              {job === "cancelled" && <div className="tag" style={{ marginBottom: 8 }}>{msg.principle.statusCancelled}</div>}
              {(job === "configuration_required" || !view.configured) && (
                <div className="warnbox" style={{ marginBottom: 8 }}>
                  <div>{msg.principle.statusConfigRequired}</div>
                  <button
                    type="button"
                    className="ghost sm"
                    style={{ marginTop: 6 }}
                    disabled={busyAction !== null}
                    onClick={() => requireModel("principle", () => void refreshView())}
                  >
                    {msg.principle.configureModelBtn}
                  </button>
                </div>
              )}
              {job === "budget_exceeded" && (
                <div className="warnbox" style={{ marginBottom: 8 }}>
                  <div>{msg.principle.statusBudgetExceeded}</div>
                  <button
                    type="button"
                    className="ghost sm"
                    style={{ marginTop: 6 }}
                    disabled={busyAction !== null}
                    onClick={() => void refreshView()}
                  >
                    {msg.principle.refreshBtn}
                  </button>
                </div>
              )}

              <div className="tag" style={{ display: "grid", gap: 4 }}>
                {estimates.map((item) => (
                  <div key={item.kind}>{formatEstimateLine(item, msg, t)}</div>
                ))}
              </div>

              {confirmMode === mode ? (
                <div className="gen-cta" style={{ marginTop: 8 }}>
                  <div style={{ fontWeight: 600, fontSize: 12 }}>{msg.principle.confirmTitle}</div>
                  <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="primary sm"
                      disabled={busyAction !== null}
                      onClick={() => void submitGenerate(mode, view.plan_hash)}
                    >
                      {busyAction === "submit" ? <Wait inButton>{msg.principle.submittingBtn}</Wait> : msg.principle.confirmBtn}
                    </button>
                    <button
                      type="button"
                      className="ghost sm"
                      disabled={busyAction !== null}
                      onClick={() => setConfirmMode(null)}
                    >
                      {msg.common.cancel}
                    </button>
                  </div>
                </div>
              ) : canConfirmPrinciple(job) ? (
                <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="ghost sm"
                    disabled={busyAction !== null}
                    onClick={() => void prepareConfirm(mode)}
                  >
                    {busyAction === "prepare" ? (
                      <Wait inButton>{msg.principle.preparingBtn}</Wait>
                    ) : job === "failed" || job === "cancelled" ? (
                      msg.principle.reconfirmBtn
                    ) : mode === "code" ? (
                      msg.principle.prepareCodeBtn
                    ) : (
                      msg.principle.prepareGifBtn
                    )}
                  </button>
                </div>
              ) : null}
            </>
          )}
        </div>
      )}
    </div>
  );
}
