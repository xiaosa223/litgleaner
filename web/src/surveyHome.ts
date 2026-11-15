// 首页“课题调研”的一行：按课题的调研记录和进行中的任务，给出状态文字和唯一的主操作（ADR 0015 决定 7）。纯函数，可单测。

import { surveyDoing, surveySteps } from "./surveySteps.ts";
import { surveyAdvice, surveyTotals, type SurveyRound, type SurveyStatus } from "./topicView.ts";

export type HomeSurvey =
  | { kind: "never"; text: string }
  | { kind: "running"; text: string; round: string | null; done: number; total: number }
  | { kind: "done"; relevant: number; title: string; text: string };

const NEVER = "还没调研过。会先告诉你找到多少篇、大概花多少钱，确认后才调用模型。";
const NO_TERMS = "还没有检索词。先起草检索词，再开始调研。";

/** run 是进行中的任务（没有时为 null）；进行中优先于已有的调研记录。 */
export function homeSurvey(terms: number, rounds: SurveyRound[], run: SurveyStatus | null): HomeSurvey {
  if (run && run.status === "pending") {
    const progress = run.progress ?? null;
    if (!progress) return { kind: "running", text: "调研已排队，正在准备", round: null, done: 0, total: 0 };
    const steps = surveySteps(progress);
    const active = steps.find((s) => s.state === "active");
    const counted = active && active.key !== "collect" && active.total > 0;
    return {
      kind: "running",
      text: counted ? `${surveyDoing(steps)}：${active.done} / ${active.total} 篇` : surveyDoing(steps),
      round: `第 ${progress.iteration} / ${progress.rounds} 轮`,
      done: counted ? active.done : 0,
      total: counted ? active.total : 0,
    };
  }
  const advice = surveyAdvice(rounds);
  if (!advice) return { kind: "never", text: terms === 0 ? NO_TERMS : NEVER };
  return { kind: "done", relevant: surveyTotals(rounds).relevant, title: advice.title, text: advice.text };
}
