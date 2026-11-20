import { Sparkles, Target } from "lucide-react";
import { createContext, useContext } from "react";
import type { GoalLink, TopicProfile } from "./types";

export const GoalProfiles = createContext<readonly TopicProfile[]>([]);

export function GoalLabel({ id, topicId, goalNames, compact = false }: {
  id: string; topicId: string | null; goalNames?: Record<string, string>; compact?: boolean;
}) {
  const profiles = useContext(GoalProfiles);
  const goals = goalNames
    ? Object.entries(goalNames).map(([id, text]) => ({ id, text }))
    : profiles.find(topic => topic.id === topicId)?.goals ?? [];
  const index = goals.findIndex(goal => goal.id === id);
  const number = index < 0 ? id.replace(/^g(?=\d+$)/, "") : String(index + 1);
  const name = goals[index]?.text;
  return <span className={compact ? "goal-ref" : "goal-ref goal-label"} title={name}>
    <Target size={12} aria-hidden /><span className="goal-no">目标 {number}</span>
    {name && !compact && <span className="goal-text">{name}</span>}
  </span>;
}

export function GoalReuse({ links, topicId }: { links: readonly GoalLink[]; topicId: string | null }) {
  if (links.length === 0) return null;
  return (
    <div className="route-why">
      <div className="route-source"><Sparkles size={12} aria-hidden />模型概括</div>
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
