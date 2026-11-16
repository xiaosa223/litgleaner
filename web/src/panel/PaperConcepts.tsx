import { useCallback } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import { kindLabel, ROLE_LABEL, translation } from "../knowledgeBase";
import { useAsync } from "../useAsync";

export function usePaperConcepts(paperId: string) {
  const [loaded, reload] = useAsync((signal?: AbortSignal) => api.paperConceptStates(paperId, signal), [paperId]);
  const states = loaded.state === "ready" ? loaded.data : [];
  const find = useCallback((conceptId: string) => states.find((item) => item.concept_id === conceptId) ?? null, [states]);
  return { states, find, reload };
}

export function PaperConcepts({ paperId }: { paperId: string }) {
  const { states, reload } = usePaperConcepts(paperId);
  const shown = states.filter((item) => item.role !== "mentioned");
  if (shown.length === 0) return null;
  return (
    <div className="step done paper-concepts">
      <h4>这篇的关键概念</h4>
      <div className="prompt">要学的会进入你的知识库，明天开始复习；不用记的以后不再出现</div>
      <ul className="pending-list">
        {shown.map((item) => (
          <li key={item.concept_id} className="pending-row">
            <div className="pending-name">
              <b>{item.name}</b>
              {translation(item) && <span className="z">{translation(item)}</span>}
              <span className="role">{ROLE_LABEL[item.role]}</span>
              <span className="role">{kindLabel(item.kind)}</span>
            </div>
            {item.definition && <div className="pending-def"><span className="badge b-author">作者原话</span> {item.definition.quote}</div>}
            <ConceptStance conceptId={item.concept_id} status={item.status} name={item.name} onChanged={reload} />
          </li>
        ))}
      </ul>
    </div>
  );
}
