import { Sparkles, Target } from "lucide-react";
import { createContext, useContext } from "react";
import { useI18n } from "./i18n";
import type { GoalLink, TopicProfile } from "./types";

export const GoalProfiles = createContext<readonly TopicProfile[]>([]);

export function GoalLabel({ id, topicId, goalNames, compact = false }: {
  id: string; topicId: string | null; goalNames?: Record<string, string>; compact?: boolean;
}) {
  const { msg, t } = useI18n();
  const profiles = useContext(GoalProfiles);
  const goals = goalNames
    ? Object.entries(goalNames).map(([goalId, text]) => ({ id: goalId, text }))
    : profiles.find(topic => topic.id === topicId)?.goals ?? [];
  const index = goals.findIndex(goal => goal.id === id);
  const number = index < 0 ? id.replace(/^g(?=\d+$)/, "") : String(index + 1);
  const name = goals[index]?.text;
  return <span className={compact ? "goal-ref" : "goal-ref goal-label"} title={name}>
    <Target size={12} aria-hidden /><span className="goal-no">{t(msg.paperCard.goalNumber, { number })}</span>
    {name && !compact && <span className="goal-text">{name}</span>}
  </span>;
}

export function GoalReuse({ links, topicId }: { links: readonly GoalLink[]; topicId: string | null }) {
  const { msg } = useI18n();
  if (links.length === 0) return null;
  return (
    <div className="route-why">
      <div className="route-source"><Sparkles size={12} aria-hidden />{msg.common.modelSummary}</div>
      <ul>
        {links.map(link => (
          <li key={`${link.goal_id}-${link.reuse}`}>
            <GoalLabel id={link.goal_id} topicId={topicId} compact />
            <span className="why-text" title={link.reuse}>{link.reuse}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
