import { useI18n } from "./i18n";
import { headingLevel, isReferencesHeading } from "./text";
import type { Block } from "./types";

export function Toc({ blocks, active, onJump }: { blocks: Block[]; active: number | null; onJump: (block: Block) => void }) {
  const { msg } = useI18n();
  const headings: Block[] = [];
  for (const b of blocks) {
    if (b.kind !== "heading") continue;
    headings.push(b);
    if (isReferencesHeading(b.text)) break;
  }
  return (
    <nav className="toc" aria-label={msg.reader.tocAria}>
      {headings.length === 0 && <div className="empty-note" style={{ padding: 8 }}>{msg.reader.tocEmpty}</div>}
      {headings.map((h) => (
        <a key={h.index} className={`l${headingLevel(h.text)}${active === h.index ? " active" : ""}`} onClick={() => onJump(h)}>
          {h.text}
        </a>
      ))}
    </nav>
  );
}
