import type { Attention, FulltextCount, PaperProgress } from "./surveyPapers";

export interface StageProgress { name: string; done: number; pending: number; dead: number; workers?: number }

export interface SurveyProgress {
  iteration: number; rounds: number; candidates: number; collected: boolean; stages: StageProgress[];
  papers?: PaperProgress[]; fulltext?: FulltextCount[]; attention?: Attention[];
}

export type StepState = "done" | "active" | "todo";

export interface SurveyStep { key: string; label: string; hint: string; state: StepState; done: number; total: number; dead: number }

const STEPS: { key: string; label: string; hint: string; doing: string }[] = [
  { key: "collect", label: "检索来源", hint: "从各个学术来源找综述、高被引和近期论文", doing: "正在从各个学术来源检索候选论文" },
  { key: "triage", label: "初筛", hint: "模型按课题判断每篇是否相关", doing: "模型正在按课题逐篇初筛" },
  { key: "acquire", label: "取全文", hint: "下载相关论文的 PDF", doing: "正在下载相关论文的全文" },
  { key: "parse", label: "解析", hint: "把 PDF 解析成结构化正文", doing: "正在逐篇解析 PDF，每篇约半分钟" },
  { key: "extract", label: "提炼", hint: "提炼方法、结论和证据", doing: "模型正在提炼方法、结论和证据" },
  { key: "assess", label: "评估", hint: "按评价标准给出各维度等级", doing: "模型正在按评价标准评估" },
  { key: "score", label: "评分", hint: "算出阅读价值", doing: "正在计算阅读价值" },
  { key: "finish", label: "汇总", hint: "统计覆盖度，决定是否顺着引用再扩展", doing: "正在统计覆盖度，准备下一轮" },
];

function activeIndex(progress: SurveyProgress): number {
  if (!progress.collected) return 0;
  const stages = progress.stages;
  const pending = stages.findIndex((s) => s.pending > 0);
  if (pending >= 0) return pending + 1;
  let last = -1;
  stages.forEach((s, i) => { if (s.done + s.dead > 0) last = i; });
  return last + 2;
}

export function surveySteps(progress: SurveyProgress): SurveyStep[] {
  const active = activeIndex(progress);
  return STEPS.map((step, index) => {
    const stage = index === 0 || index === STEPS.length - 1 ? null : progress.stages[index - 1];
    const counts = stage
      ? { done: stage.done, total: stage.done + stage.pending + stage.dead, dead: stage.dead }
      : { done: index === 0 && progress.collected ? progress.candidates : 0, total: index === 0 ? progress.candidates : 0, dead: 0 };
    const state: StepState = index < active ? "done" : index === active ? "active" : "todo";
    return { key: step.key, label: step.label, hint: step.hint, state, ...counts };
  });
}

export function searchingSteps(candidates: number | null): SurveyStep[] {
  return STEPS.map((step, index) => ({
    key: step.key, label: step.label, hint: step.hint, dead: 0,
    state: index > 0 ? "todo" : candidates === null ? "active" : "done",
    done: index === 0 && candidates !== null ? candidates : 0,
    total: index === 0 && candidates !== null ? candidates : 0,
  }));
}

export function surveyDoing(steps: SurveyStep[]): string {
  const index = steps.findIndex((s) => s.state === "active");
  return STEPS[index]?.doing ?? "正在收尾";
}
