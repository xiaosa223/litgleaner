import { BatchAttachPdf } from "./AddPaper";
import { api } from "./api";
import { PaperCard } from "./PaperCard";
import { useQueryField } from "./router";
import type { InboxItem } from "./types";
import { useAsync } from "./useAsync";
import { Wait } from "./Wait";

function Cards({ items, topicId, reload }: { items: InboxItem[]; topicId?: string; reload: () => void }) {
  if (items.length === 0) return <p className="tag">还没有符合条件的推荐。</p>;
  const batch = items.map(item => ({ id: item.paper_id, doi: item.doi, has_pdf: item.has_pdf, title: item.title }));
  return <>
    <div className="batch-row"><BatchAttachPdf papers={batch} onDone={reload} /></div>
    {items.map(item => <PaperCard key={item.paper_id} item={item} showTopic={!topicId} onChange={reload} />)}
  </>;
}

function RequestedPage({ topicId, page, size, reload }: {
  topicId?: string; page: number; size: number; reload: () => void;
}) {
  const [result, refresh] = useAsync(() => api.recommendations(topicId, (page - 1) * size, size), [topicId, page, size]);
  if (result.state === "loading") return <Wait>正在加载推荐…</Wait>;
  if (result.state === "error") return <div role="alert">{result.message} <button className="linkbtn" onClick={refresh}>重试</button></div>;
  return <Cards items={result.data.items} topicId={topicId} reload={() => { refresh(); reload(); }} />;
}

export function Recommendations({ topicId, firstPage, total, reload }: {
  topicId?: string; firstPage?: InboxItem[]; total: number; reload: () => void;
}) {
  const [raw, select] = useQueryField<string>("recPage", "1");
  const size = topicId ? 25 : 5;
  const pages = Math.max(1, Math.ceil(total / size));
  const number = Number(raw);
  const page = Number.isSafeInteger(number) ? Math.min(pages, Math.max(1, number)) : 1;
  return <>
    {page === 1 && firstPage
      ? <Cards items={firstPage} reload={reload} />
      : <RequestedPage key={page} topicId={topicId} page={page} size={size} reload={reload} />}
    {pages > 1 && <nav className="row" aria-label="推荐分页">
      <button className="ghost sm" disabled={page === 1} onClick={() => select(String(page - 1))}>上一页</button>
      <span>{page} / {pages}</span>
      <button className="ghost sm" disabled={page === pages} onClick={() => select(String(page + 1))}>下一页</button>
    </nav>}
  </>;
}
