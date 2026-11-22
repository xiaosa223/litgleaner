import { useCanvasUi } from "./context";
import { EDGE_LABEL, TAG_LABEL, nodeText, outline, type OutlineItem } from "./graph";
import type { CanvasNode } from "./types";

function kindLabel(node: CanvasNode): string {
  if (node.kind === "note") return TAG_LABEL[node.tag ?? "idea"];
  return node.kind === "paper" ? "论文" : node.kind === "excerpt" ? "摘句" : "区域";
}

function Item({ item, go }: { item: OutlineItem; go: (id: string) => void }) {
  const ui = useCanvasUi();
  return (
    <li>
      <button className={`cv-ol-item k-${item.node.kind}`} onClick={() => go(item.node.id)}>
        {item.via && <span className={`cv-ol-rel t-${item.via.type}`}>{EDGE_LABEL[item.via.type]}</span>}
        <span className="cv-ol-kind">{kindLabel(item.node)}</span>
        <span className="cv-ol-text">{nodeText(item.node, ui.papers)}{item.repeated ? "（见上文）" : ""}</span>
      </button>
      {item.via?.reason && <div className="cv-ol-reason">理由：{item.via.reason}</div>}
      {item.children.length > 0 && <ul>{item.children.map((child) => <Item key={child.node.id + (child.via?.id ?? "")} item={child} go={go} />)}</ul>}
    </li>
  );
}

export function Outline({ go }: { go: (id: string) => void }) {
  const ui = useCanvasUi();
  const { roots, rest } = outline(ui.view.nodes, ui.view.edges);
  return (
    <div className="cv-outline" role="region" aria-label="大纲">
      <h2>{ui.view.canvas.question}</h2>
      {roots.length === 0 && <p className="cv-faint">还没有结论、疑问或空白。在画布上写一个想法，把它标为“结论”，大纲就会从它开始展开依据。</p>}
      <ul>{roots.map((item) => <Item key={item.node.id} item={item} go={go} />)}</ul>
      {rest.length > 0 && <><h3>其他卡片</h3><ul>{rest.map((node) => <Item key={node.id} item={{ node, via: null, children: [], repeated: false }} go={go} />)}</ul></>}
    </div>
  );
}
