// 选中文字后点“翻译”：显示所选内容所在句的原文和译文；这段还没翻译时可以就地翻译。
import { X } from "lucide-react";
import { useI18n } from "./i18n";
import { rich } from "./text";
import type { Translations } from "./translations";
import type { TextSelection } from "./selection";
import { Wait } from "./Wait";

const POP_WIDTH = 380;
const norm = (s: string) => s.normalize("NFKC").replace(/\$[^$]*\$/g, " ").toLowerCase().replace(/[^a-z0-9]/g, "");

/** 所选文字覆盖了哪几句：按去掉空白和符号后的位置比对。 */
export function sentencesFor(sources: string[], text: string): number[] {
  const norms = sources.map(norm);
  const offsets: number[] = [];
  let joined = "";
  norms.forEach((n) => { offsets.push(joined.length); joined += n; });
  let needle = norm(text);
  let at = joined.indexOf(needle);
  if (at < 0 && needle.length > 24) { needle = needle.slice(0, 24); at = joined.indexOf(needle); }
  if (at < 0) return [];
  const end = at + needle.length;
  return norms.map((n, k) => [offsets[k], offsets[k] + n.length, k]).filter(([a, b]) => a < end && b > at).map(([, , k]) => k);
}

export function SelectionPopup({ selection, translations, onClose, onOpenBlock, onNote, onAsk }: {
  selection: TextSelection; translations: Translations; onClose: () => void;
  onOpenBlock: (index: number) => void; onNote: () => void; onAsk: (() => void) | null;
}) {
  const { msg, t } = useI18n();
  const block = selection.block;
  const tr = block ? translations.done.get(block.index) : undefined;
  const live = block ? translations.live.get(block.index) : undefined;
  const error = block ? translations.errors.get(block.index) : undefined;
  const hits = tr ? sentencesFor(tr.sources, selection.text) : [];
  const left = Math.max(12, Math.min(selection.anchor.x - POP_WIDTH / 2, window.innerWidth - POP_WIDTH - 12));
  const top = selection.anchor.y + 12;

  let body;
  if (!block) body = <div className="tag">{msg.reader.popupNoBlock}</div>;
  else if (!block.translatable) body = <div className="tag">{msg.reader.popupNotTranslatable}</div>;
  else if (live !== undefined) body = <div className="zhs">{live || <Wait>{msg.reader.translatingInline}</Wait>}</div>;
  else if (error) body = <div className="tag" style={{ color: "var(--warn)" }}>{error}</div>;
  else if (!tr) {
    body = (
      <>
        <div className="src">{selection.text.slice(0, 160)}</div>
        <button className="primary sm" onClick={() => translations.translate(block.index)}>{msg.reader.translateThisBtn}</button>
      </>
    );
  } else if (!hits.length) body = <div className="tag">{msg.reader.popupUnmatched}</div>;
  else body = hits.map((k) => (
    <div key={k}><div className="src">{rich(tr.sources[k])}</div><div className="zhs">{rich(tr.sentences[k])}</div></div>
  ));

  return (
    <div className="selpop" style={{ left, top }} onMouseDown={(e) => e.stopPropagation()}>
      <button className="x iconx" aria-label={msg.common.close} onClick={onClose}><X size={15} aria-hidden /></button>
      <div className="tag" style={{ marginBottom: 6 }}>
        {hits.length > 1 ? t(msg.reader.popupMultiSentence, { n: hits.length }) : msg.reader.popupSingleSentence}
        {t(msg.reader.popupPageSuffix, { n: (selection.page ?? 0) + 1 })}
      </div>
      {body}
      <div className="row">
        {block && tr && <button className="ghost" onClick={() => onOpenBlock(block.index)}>{msg.reader.popupWholeBtn}</button>}
        {onAsk && <button className="ghost" onClick={onAsk}>{msg.reader.popupAskBtn}</button>}
        <button className="ghost" onClick={onNote}>{msg.reader.popupNoteBtn}</button>
      </div>
      {tr && !tr.verified && <div className="tag" style={{ marginTop: 6, color: "var(--warn)" }}>{msg.reader.popupUnverifiedWarn}</div>}
    </div>
  );
}
