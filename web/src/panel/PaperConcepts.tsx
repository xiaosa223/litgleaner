import { useCallback } from "react";
import { api } from "../api";
import { ConceptStance } from "../ConceptStance";
import { useI18n } from "../i18n";
import { translation } from "../knowledgeBase";
import { useAsync } from "../useAsync";

export function usePaperConcepts(paperId: string) {
  const [loaded, reload] = useAsync((signal?: AbortSignal) => api.paperConceptStates(paperId, signal), [paperId]);
  const states = loaded.state === "ready" ? loaded.data : [];
  const find = useCallback((conceptId: string) => states.find((item) => item.concept_id === conceptId) ?? null, [states]);
  return { states, find, reload };
}

export function PaperConcepts({ paperId }: { paperId: string }) {
  const { msg } = useI18n();
  const { states, reload } = usePaperConcepts(paperId);
  const shown = states.filter((item) => item.role !== "mentioned");
  if (shown.length === 0) return null;
  return (
    <div className="step done paper-concepts">
      <h4>{msg.panel.cardTab.paperConceptsTitle}</h4>
      <div className="prompt">{msg.panel.cardTab.paperConceptsPrompt}</div>
      <ul className="pending-list">
        {shown.map((item) => (
          <li key={item.concept_id} className="pending-row">
            <div className="pending-name">
              <b>{item.name}</b>
              {translation(item) && <span className="z">{translation(item)}</span>}
              <span className="role">{msg.knowledge.conceptRoles[item.role]}</span>
              <span className="role">{msg.knowledge.conceptKinds[item.kind ?? "unclassified"] ?? item.kind ?? msg.knowledge.conceptKinds.unclassified}</span>
            </div>
            {item.definition && <div className="pending-def"><span className="badge b-author">{msg.common.authorQuote}</span> {item.definition.quote}</div>}
            <ConceptStance conceptId={item.concept_id} status={item.status} name={item.name} onChanged={reload} />
          </li>
        ))}
      </ul>
    </div>
  );
}
