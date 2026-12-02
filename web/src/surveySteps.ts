import { getUILanguage, MESSAGES, type UILanguage } from "./i18n/helpers.ts";
import { activeSurveyStepIndex, type StageProgress, type SurveyProgress } from "./surveyScene.ts";

export type { StageProgress, SurveyProgress };

export type StepState = "done" | "active" | "todo";

export interface SurveyStep { key: string; label: string; hint: string; state: StepState; done: number; total: number; dead: number }

const STEP_KEYS = ["collect", "triage", "acquire", "parse", "extract", "assess", "score", "finish"] as const;

export function surveySteps(progress: SurveyProgress, ui: UILanguage = getUILanguage()): SurveyStep[] {
  const stepDict = MESSAGES[ui].survey.steps;
  const active = activeSurveyStepIndex(progress);
  return STEP_KEYS.map((key, index) => {
    const text = stepDict[key];
    const stage = index === 0 || index === STEP_KEYS.length - 1 ? null : progress.stages[index - 1];
    const counts = stage
      ? { done: stage.done, total: stage.done + stage.pending + stage.dead, dead: stage.dead }
      : { done: index === 0 && progress.collected ? progress.candidates : 0, total: index === 0 ? progress.candidates : 0, dead: 0 };
    const state: StepState = index < active ? "done" : index === active ? "active" : "todo";
    return { key, label: text.label, hint: text.hint, state, ...counts };
  });
}

export function searchingSteps(candidates: number | null, ui: UILanguage = getUILanguage()): SurveyStep[] {
  const stepDict = MESSAGES[ui].survey.steps;
  return STEP_KEYS.map((key, index) => {
    const text = stepDict[key];
    return {
      key, label: text.label, hint: text.hint, dead: 0,
      state: index > 0 ? "todo" : candidates === null ? "active" : "done",
      done: index === 0 && candidates !== null ? candidates : 0,
      total: index === 0 && candidates !== null ? candidates : 0,
    };
  });
}

export function surveyDoing(steps: SurveyStep[], ui: UILanguage = getUILanguage()): string {
  const survey = MESSAGES[ui].survey;
  const index = steps.findIndex((s) => s.state === "active");
  const key = STEP_KEYS[index];
  return key ? survey.steps[key].doing : survey.stepFinishing;
}
