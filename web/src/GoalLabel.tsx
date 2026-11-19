import { createContext, useContext } from "react";
import type { TopicProfile } from "./types";

export const GoalProfiles = createContext<readonly TopicProfile[]>([]);

export function GoalLabel({ id, topicId, goalNames }: {
  id: string; topicId: string | null; goalNames?: Record<string, string>;
}) {
  const profiles = useContext(GoalProfiles);
  const goals = goalNames
    ? Object.entries(goalNames).map(([id, text]) => ({ id, text }))
    : profiles.find(topic => topic.id === topicId)?.goals ?? [];
  const index = goals.findIndex(goal => goal.id === id);
  const number = index < 0 ? id.replace(/^g(?=\d+$)/, "") : String(index + 1);
  const name = goals[index]?.text;
  return <span className="goal goal-label" title={name}>{name ? `目标 ${number} · ${name}` : `目标 ${number}`}</span>;
}
