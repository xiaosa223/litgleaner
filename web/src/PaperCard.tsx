// 论文的两种列表样式：卡片（今天、课题）和紧凑的行（文库）。标题在前，分数和状态在后。
import { useState, type DragEvent } from "react";
import { AttachPdf } from "./AddPaper";
import { CanvasPickerModal, placePaperOnCanvas } from "./CanvasPickerModal";
import { PAPER_DRAG } from "./canvas/drag";
import { GoalLabel, GoalReuse } from "./GoalLabel";
import { useI18n, type Messages } from "./i18n";
import { PublicationBadges, PublicationDetails, publicationByline } from "./PublicationDetails";
import { api } from "./api";
import { statusOf, type LibraryStatus } from "./library";
import { navigate, paths } from "./router";
import type { InboxItem, ReadingStatus } from "./types";
import { MissingPdf, ModelText, useToast } from "./ui";

export function libraryStatusLabel(status: LibraryStatus, msg: Messages): string {
  switch (status) {
    case "new": return msg.library.statusNew;
    case "queued": return msg.library.statusQueued;
    case "reading": return msg.library.statusReading;
    case "read": return msg.library.statusRead;
    case "abandoned": return msg.library.statusAbandoned;
  }
}

const byline = (item: InboxItem, msg: Messages) =>
  [item.authors.slice(0, 3).join(msg.common.authorSeparator) + (item.authors.length > 3 ? msg.common.authorsEtAlSuffix : ""), publicationByline(item)]
    .filter(Boolean).join(" · ");

const open = (item: InboxItem) => navigate(paths.paper(item.paper_id));

function Score({ item }: { item: InboxItem }) {
  const { msg } = useI18n();
  if (item.score === null) return null;
  return (
    <div className="pcard-score" title={item.provisional ? msg.paperCard.scoreProvisionalTitle : msg.paperCard.scoreTitle}>
      {item.tier_label && <span className="lvl">{item.tier_label}</span>}
      <span className="score">{item.score}<small className="of">/100</small></span>
      {item.provisional && !item.tier_label && <span className="provisional">{msg.paperCard.provisionalBadge}</span>}
    </div>
  );
}

export function PaperCard({ item, onChange, showTopic = true }: { item: InboxItem; onChange: () => void; showTopic?: boolean }) {
  const { msg, t } = useI18n();
  const toast = useToast();
  const [pickingCanvas, setPickingCanvas] = useState(false);
  const status = statusOf(item);
  const onDragStart = (event: DragEvent<HTMLElement>) => {
    event.dataTransfer.setData(PAPER_DRAG, item.paper_id);
    event.dataTransfer.effectAllowed = "copy";
  };
  const setStatus = async (next: ReadingStatus, message: string) => {
    try {
      await api.setReading(item.paper_id, next);
      toast(message);
      onChange();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.actionFailed);
    }
  };
  const links = item.goal_links ?? [];
  const verifiedQuotes = links.filter((link) => link.verified && link.quote);
  const pageText = status === "reading" && typeof item.reading_page === "number" && item.reading_page > 0
    ? t(msg.paperCard.readingPage, { n: item.reading_page + 1 }) : null;
  const sectionText = status === "reading" && item.current_section ? t(msg.paperCard.readingSection, { section: item.current_section }) : null;
  const progress = [pageText, sectionText].filter(Boolean).join(" · ") || null;
  return (
    <article className="pcard" data-workspace-anchor={item.paper_id} draggable onDragStart={onDragStart}>
      <div className="pcard-top">
        <h3 className="pcard-title">
          <button className="title-link" onClick={() => open(item)}>{item.title}</button>
          {item.has_pdf ? <> <span className="badge b-state">{msg.paperCard.hasPdfBadge}</span></> : <> <MissingPdf />{item.doi && <span className="tag" style={{ marginLeft: 4 }}>{msg.paperCard.needsFulltext}</span>}</>}
        </h3>
        <Score item={item} />
      </div>
      <div className="pcard-by">{[byline(item, msg), progress].filter(Boolean).join(" · ")} <PublicationBadges paper={item} /></div>
      <PublicationDetails paper={item} />
      {item.summary && <div style={{ marginTop: 8 }}><ModelText text={item.summary} /></div>}
      <GoalReuse links={links} topicId={item.topic_id} />
      {verifiedQuotes.length > 0 && (
        <details className="route-quotes">
          <summary><span className="badge b-author">{msg.common.authorQuote}</span> {t(msg.paperCard.quotesCount, { n: verifiedQuotes.length })}</summary>
          {verifiedQuotes.map((link) => (
            <blockquote className="author" key={`${link.goal_id}-${link.page}-${link.quote}`}>
              <GoalLabel id={link.goal_id} topicId={item.topic_id} /> “{link.quote}”{link.page !== null && <span className="tag">{t(msg.paperCard.quotePageSuffix, { n: link.page + 1 })}</span>}
            </blockquote>
          ))}
        </details>
      )}
      <div className="pcard-actions">
        <button className="primary sm" onClick={() => open(item)}>{status === "reading" ? msg.paperCard.continueReading : msg.paperCard.readNow}</button>
        {!item.has_pdf && <AttachPdf paper={{ id: item.paper_id, title: item.title }} onAdded={onChange} />}
        {status === "new" && <button className="ghost" onClick={() => void setStatus("queued", msg.paperCard.queuedToast)}>{msg.paperCard.queueForLater}</button>}
        <button className="ghost" onClick={() => setPickingCanvas(true)}>{msg.paperCard.putOnCanvas}</button>
        {(status === "new" || status === "queued") && <button className="ghost" onClick={() => void setStatus("abandoned", msg.paperCard.dismissedToast)}>{msg.paperCard.notInterested}</button>}
        {status !== "new" && status !== "reading" && <span className="state">{libraryStatusLabel(status, msg)}</span>}
        {showTopic && item.topic_name && <span className="topic-chip" style={{ marginLeft: "auto" }}>{item.topic_name}</span>}
      </div>
      {pickingCanvas && (
        <CanvasPickerModal title={msg.paperCard.canvasPickerTitle} preferredTopicId={item.topic_id} onClose={() => setPickingCanvas(false)}
          onSelect={async (canvas) => {
            const { existed } = await placePaperOnCanvas(canvas.id, item.paper_id);
            setPickingCanvas(false);
            toast(existed ? msg.paperCard.alreadyOnCanvas : msg.paperCard.placedOnCanvas, { label: msg.paperCard.openCanvas, onClick: () => navigate(paths.canvas(canvas.id)) });
          }} />
      )}
    </article>
  );
}

const PICKABLE: ReadingStatus[] = ["queued", "reading", "read", "abandoned"];

export function PaperRow({ item, onChange }: { item: InboxItem; onChange: () => void }) {
  const { msg, t } = useI18n();
  const toast = useToast();
  const [pickingCanvas, setPickingCanvas] = useState(false);
  const status = statusOf(item);
  const change = async (next: ReadingStatus) => {
    try {
      await api.setReading(item.paper_id, next);
      toast(t(msg.paperCard.markedAsToast, { status: libraryStatusLabel(next, msg) }));
      onChange();
    } catch (error) {
      toast(error instanceof Error ? error.message : msg.common.actionFailed);
    }
  };
  return (
    <div className="prow" data-workspace-anchor={item.paper_id} draggable
      onDragStart={(e) => { e.dataTransfer.setData(PAPER_DRAG, item.paper_id); e.dataTransfer.effectAllowed = "copy"; }}>
      <div>
        <div className="prow-title">
          <button className="title-link" onClick={() => open(item)}>{item.title}</button>
          {!item.has_pdf && <> <MissingPdf /></>}
        </div>
        <div className="pcard-by">
          {byline(item, msg)} <PublicationBadges paper={item} />{item.topic_name && <> · <span className="topic-chip">{item.topic_name}</span></>}
        </div>
        <PublicationDetails paper={item} />
        <div className="pcard-actions" style={{ marginTop: 6 }}>
          {!item.has_pdf && <AttachPdf paper={{ id: item.paper_id, title: item.title }} onAdded={onChange} />}
          <button className="ghost sm" onClick={() => setPickingCanvas(true)}>{msg.paperCard.putOnCanvas}</button>
        </div>
      </div>
      <select className="pick" aria-label={msg.paperCard.readingStatusLabel} value={status} onChange={(e) => void change(e.target.value as ReadingStatus)}>
        {status === "new" && <option value="new" disabled>{msg.library.statusNew}</option>}
        {PICKABLE.map((s) => <option key={s} value={s}>{libraryStatusLabel(s, msg)}</option>)}
      </select>
      <span className="score" title={msg.paperCard.scoreTitle}>{item.score ?? ""}</span>
      {pickingCanvas && (
        <CanvasPickerModal title={msg.paperCard.canvasPickerTitle} preferredTopicId={item.topic_id} onClose={() => setPickingCanvas(false)}
          onSelect={async (canvas) => {
            const { existed } = await placePaperOnCanvas(canvas.id, item.paper_id);
            setPickingCanvas(false);
            toast(existed ? msg.paperCard.alreadyOnCanvas : msg.paperCard.placedOnCanvas, { label: msg.paperCard.openCanvas, onClick: () => navigate(paths.canvas(canvas.id)) });
          }} />
      )}
    </div>
  );
}
