// 原文和译文按句渲染：悬停任一句，两边对应的句子同时高亮（设计研究第二轮反馈）。
import type { ReactNode } from "react";
import { useI18n } from "./i18n";
import { rich, type RichInteractive } from "./text";
import type { Translations } from "./translations";
import type { BlockTranslation } from "./types";
import { Wait } from "./Wait";

export interface Pairing {
  hover: string | null;
  onHover: (key: string | null) => void;
}

function Sentence({ k, pairing, children }: { k: string; pairing: Pairing; children: ReactNode }) {
  return (
    <span className={`s${pairing.hover === k ? " pair" : ""}`} data-k={k}
      onMouseEnter={() => pairing.onHover(k)} onMouseLeave={() => pairing.onHover(null)}>
      {children}
    </span>
  );
}

/** 原文：有对齐的译文时按句切开，便于配对高亮；否则整段显示。 */
export function EnText({ index, text, tr, marks, pairing, interactive }: {
  index: number; text: string; tr: BlockTranslation | undefined; marks: { quote: string; cls: string }[]; pairing: Pairing; interactive?: RichInteractive;
}) {
  if (!tr || tr.sources.length !== tr.sentences.length) return <>{rich(text, marks, interactive)}</>;
  return (
    <>
      {tr.sources.map((s, k) => (
        <span key={k}>
          <Sentence k={`${index}:${k}`} pairing={pairing}>{rich(s, marks, interactive)}</Sentence>{" "}
        </span>
      ))}
    </>
  );
}

function Status({ tr, onRetry, quiet }: { tr: BlockTranslation; onRetry: () => void; quiet: boolean }) {
  const { msg, t } = useI18n();
  if (!tr.verified && tr.sentences.length === 0) {
    return (
      <span className="tag" style={{ color: "var(--warn)" }}>
        {t(msg.reader.transStatusRejected, { problems: tr.problems.join(msg.reader.transStatusProblemJoiner) })}
        <button className="linkbtn" onClick={onRetry}>{msg.common.retry}</button>
      </span>
    );
  }
  if (!tr.verified) {
    return (
      <span className="tag" style={{ color: "var(--warn)" }}>
        {t(msg.reader.transStatusUnverified, { problems: tr.problems.join(msg.reader.transStatusProblemJoiner) })}
        <button className="linkbtn" onClick={onRetry}>{msg.common.retry}</button>
      </span>
    );
  }
  if (tr.stale) {
    return <span className="tag">{msg.reader.transStatusStale}<button className="linkbtn" onClick={onRetry}>{msg.reader.transStatusRetranslate}</button></span>;
  }
  return quiet ? null : <span className="tag">{msg.reader.transStatusCached}</span>;
}

/** 某一段的译文区域：已有译文、正在生成、出错或还没翻译。 */
export function ZhText({ index, translations, pairing, idle, quiet = false }: {
  index: number; translations: Translations; pairing: Pairing; idle: ReactNode; quiet?: boolean; // quiet：正常状态不显示说明
}) {
  const { msg } = useI18n();
  const tr = translations.done.get(index);
  const live = translations.live.get(index);
  const error = translations.errors.get(index);
  const retry = () => translations.translate(index);
  if (live !== undefined) {
    const waiting = translations.thinking ? msg.reader.transThinking : msg.reader.transTranslating;
    return <>{live || <Wait>{waiting}</Wait>}<span className="tag">{live ? <Wait timer={false}>{msg.reader.transGlossaryLive}</Wait> : msg.reader.transGlossaryIdle}</span></>;
  }
  if (error) {
    return <span className="tag" style={{ color: "var(--warn)" }}>{error} <button className="linkbtn" onClick={retry}>{msg.common.retry}</button></span>;
  }
  if (!tr) return <>{idle}</>;
  return (
    <>
      {tr.sentences.map((s, k) => <Sentence key={k} k={`${index}:${k}`} pairing={pairing}>{rich(s)}</Sentence>)}
      <Status tr={tr} onRetry={retry} quiet={quiet} />
    </>
  );
}
