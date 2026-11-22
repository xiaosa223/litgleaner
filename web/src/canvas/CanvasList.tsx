import { Plus, Workflow } from "lucide-react";
import { useState } from "react";
import { canvasApi } from "../api";
import { navigate, paths } from "../router";
import { useAsync } from "../useAsync";
import { Wait } from "../Wait";

interface Goal { id: string; text: string }

function when(iso: string): string {
  return `${Number(iso.slice(5, 7))} 月 ${Number(iso.slice(8, 10))} 日`;
}

export function CanvasList({ topicId, goals }: { topicId: string; goals: Goal[] }) {
  const [list] = useAsync(() => canvasApi.list(topicId), [topicId]);
  const [question, setQuestion] = useState("");
  const [goalIds, setGoalIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const create = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const canvas = await canvasApi.create(topicId, question.trim(), goalIds);
      navigate(paths.canvas(canvas.id));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "没有建成");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="desk-tab">
      <p className="tag" style={{ marginTop: 0 }}>把一组文献摆到一张画布上，自己摘原文、写想法、画关系，把一个问题想清楚。画布上不会出现模型写的文字。</p>
      <div className="desk-new">
        <input className="field" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={300} aria-label="要想清楚的问题"
          placeholder="要想清楚的问题，例如：特征提取该走哪条路？" onKeyDown={(e) => { if (e.key === "Enter" && question.trim() && !busy) void create(); }} />
        <button className="primary" disabled={!question.trim() || busy} onClick={() => void create()}>{busy ? <Wait inButton>正在新建…</Wait> : <><Plus size={14} aria-hidden />新建台面</>}</button>
      </div>
      {goals.length > 0 && (
        <div className="desk-goals" role="group" aria-label="关联研究目标">
          {goals.map((goal, i) => (
            <label key={goal.id} className="desk-goal"><input type="checkbox" checked={goalIds.includes(goal.id)}
              onChange={(e) => setGoalIds(e.target.checked ? [...goalIds, goal.id] : goalIds.filter((g) => g !== goal.id))} />目标 {i + 1} · {goal.text}</label>
          ))}
        </div>
      )}
      {message && <div className="hint-line bad" role="alert">{message}</div>}
      {list.state === "loading" && <div className="view-msg"><Wait>正在加载…</Wait></div>}
      {list.state === "error" && <div className="view-msg">{list.message}</div>}
      {list.state === "ready" && list.data.length === 0 && <div className="desk-empty">还没有台面。写下一个你正在想的问题，新建一张。</div>}
      {list.state === "ready" && list.data.length > 0 && (
        <ul className="desk-list">
          {list.data.map((canvas) => (
            <li key={canvas.id}>
              <a href={paths.canvas(canvas.id)} onClick={(e) => { e.preventDefault(); navigate(paths.canvas(canvas.id)); }}>
                <Workflow size={16} aria-hidden className="desk-ic" />
                <span className="desk-q">{canvas.question}</span>
                <span className="desk-meta">{canvas.papers} 篇论文 · {canvas.notes} 个想法 · {canvas.edges} 条关系 · {when(canvas.updated_at)}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
