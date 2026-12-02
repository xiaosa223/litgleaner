// 首页“课题调研”的一行：按课题的调研记录和进行中的任务，给出状态文字和唯一的主操作（ADR 0015 决定 7）。纯函数，可单测。

import { formatMessage, getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import { surveyDoing, surveySteps } from "./surveySteps.ts";
import { surveyAdvice, surveyTotals, type SurveyRound, type SurveyStatus } from "./topicView.ts";

export type HomeSurvey =
  | { kind: "never"; text: string }
  | { kind: "running"; text: string; round: string | null; done: number; total: number }
  | { kind: "done"; relevant: number; title: string; text: string };

/** run 是进行中的任务（没有时为 null）；进行中优先于已有的调研记录。 */
export function homeSurvey(
  terms: number,
  rounds: SurveyRound[],
  run: SurveyStatus | null,
  ui: UILanguage = getUILanguage(),
): HomeSurvey {
  const s = MESSAGES[ui].survey;
  if (run && run.status === "pending") {
    const progress = run.progress ?? null;
    if (!progress) return { kind: "running", text: s.homeQueued, round: null, done: 0, total: 0 };
    const steps = surveySteps(progress, ui);
    const active = steps.find((step) => step.state === "active");
    const counted = active && active.key !== "collect" && active.total > 0;
    const doing = surveyDoing(steps, ui);
    return {
      kind: "running",
      text: counted ? formatMessage(s.homeDoingCount, { doing, done: active.done, total: active.total }) : doing,
      round: formatMessage(s.homeRound, { iteration: progress.iteration, rounds: progress.rounds }),
      done: counted ? active.done : 0,
      total: counted ? active.total : 0,
    };
  }
  const advice = surveyAdvice(rounds, ui);
  if (!advice) return { kind: "never", text: terms === 0 ? s.homeNoTerms : s.homeNever };
  return { kind: "done", relevant: surveyTotals(rounds).relevant, title: advice.title, text: advice.text };
}
