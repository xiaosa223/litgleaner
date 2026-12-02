import { useI18n } from "../i18n";
import { useCanvasUi } from "./context";
import { edgeLabel, nodeText, outline, tagLabel, type OutlineItem } from "./graph";
import type { CanvasNode } from "./types";

function Item({ item, go }: { item: OutlineItem; go: (id: string) => void }) {
  const { msg, t, ui: uiLang } = useI18n();
  const ui = useCanvasUi();
  const kindLabel = (node: CanvasNode): string => {
    if (node.kind === "note") return tagLabel(node.tag ?? "idea", uiLang);
    return node.kind === "paper" ? msg.canvas.outlineKindPaper : node.kind === "excerpt" ? msg.canvas.outlineKindExcerpt : msg.canvas.outlineKindFrame;
  };
  return (
    <li>
      <button className={`cv-ol-item k-${item.node.kind}`} onClick={() => go(item.node.id)}>
        {item.via && <span className={`cv-ol-rel t-${item.via.type}`}>{edgeLabel(item.via.type, uiLang)}</span>}
        <span className="cv-ol-kind">{kindLabel(item.node)}</span>
        <span className="cv-ol-text">{nodeText(item.node, ui.papers, uiLang)}{item.repeated ? msg.canvas.outlineRepeated : ""}</span>
      </button>
      {item.via?.reason && <div className="cv-ol-reason">{t(msg.canvas.outlineReason, { reason: item.via.reason })}</div>}
      {item.children.length > 0 && <ul>{item.children.map((child) => <Item key={child.node.id + (child.via?.id ?? "")} item={child} go={go} />)}</ul>}
    </li>
  );
}

export function Outline({ go }: { go: (id: string) => void }) {
  const { msg } = useI18n();
  const ui = useCanvasUi();
  const { roots, rest } = outline(ui.view.nodes, ui.view.edges);
  return (
    <div className="cv-outline" role="region" aria-label={msg.canvas.outlineAria}>
      <h2>{ui.view.canvas.question}</h2>
      {roots.length === 0 && <p className="cv-faint">{msg.canvas.outlineEmpty}</p>}
      <ul>{roots.map((item) => <Item key={item.node.id} item={item} go={go} />)}</ul>
      {rest.length > 0 && <><h3>{msg.canvas.outlineOtherCards}</h3><ul>{rest.map((node) => <Item key={node.id} item={{ node, via: null, children: [], repeated: false }} go={go} />)}</ul></>}
    </div>
  );
}
