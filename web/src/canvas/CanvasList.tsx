import { Plus, Workflow } from "lucide-react";
import { useState } from "react";
import { canvasApi } from "../api";
import { useI18n } from "../i18n";
import { navigate, paths } from "../router";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";

interface Goal { id: string; text: string }

export function CanvasList({ topicId, goals }: { topicId: string; goals: Goal[] }) {
  const { msg, t } = useI18n();
  const [list] = useAsync(() => canvasApi.list(topicId), [topicId]);
  const [question, setQuestion] = useState("");
  const [goalIds, setGoalIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const when = (iso: string): string => {
    const monthNum = Number(iso.slice(5, 7));
    const monthKey = `m${monthNum}` as keyof typeof msg.knowledge.monthsShort;
    return t(msg.canvas.listDate, { month: msg.knowledge.monthsShort[monthKey] ?? String(monthNum), day: Number(iso.slice(8, 10)) });
  };
  const create = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const canvas = await canvasApi.create(topicId, question.trim(), goalIds);
      navigate(paths.canvas(canvas.id));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : msg.canvas.listCreateFailed);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="desk-tab">
      <p className="tag" style={{ marginTop: 0 }}>{msg.canvas.listIntro}</p>
      <div className="desk-new">
        <input className="field" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={300} aria-label={msg.canvas.questionAria}
          placeholder={msg.canvas.questionPlaceholder} onKeyDown={(e) => { if (e.key === "Enter" && question.trim() && !busy) void create(); }} />
        <button className="primary" disabled={!question.trim() || busy} onClick={() => void create()}>{busy ? <Wait inButton>{msg.canvas.creating}</Wait> : <><Plus size={14} aria-hidden />{msg.canvas.createBtn}</>}</button>
      </div>
      {goals.length > 0 && (
        <div className="desk-goals" role="group" aria-label={msg.canvas.linkedGoalsAria}>
          {goals.map((goal, i) => (
            <label key={goal.id} className="desk-goal"><input type="checkbox" checked={goalIds.includes(goal.id)}
              onChange={(e) => setGoalIds(e.target.checked ? [...goalIds, goal.id] : goalIds.filter((g) => g !== goal.id))} />{t(msg.canvas.goalItem, { n: i + 1, text: goal.text })}</label>
          ))}
        </div>
      )}
      {message && <div className="hint-line bad" role="alert">{message}</div>}
      {list.state === "loading" && <div className="view-msg"><Wait>{msg.common.loading}</Wait></div>}
      {list.state === "error" && <div className="view-msg">{list.message}</div>}
      {list.state === "ready" && list.data.length === 0 && <div className="desk-empty">{msg.canvas.emptyList}</div>}
      {list.state === "ready" && list.data.length > 0 && (
        <ul className="desk-list">
          {list.data.map((canvas) => (
            <li key={canvas.id}>
              <a href={paths.canvas(canvas.id)} onClick={(e) => { e.preventDefault(); navigate(paths.canvas(canvas.id)); }}>
                <Workflow size={16} aria-hidden className="desk-ic" />
                <span className="desk-q">{canvas.question}</span>
                <span className="desk-meta">{t(msg.canvas.canvasMeta, { papers: canvas.papers, notes: canvas.notes, edges: canvas.edges, when: when(canvas.updated_at) })}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
