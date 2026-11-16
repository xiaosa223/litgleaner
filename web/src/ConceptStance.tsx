import { useState } from "react";
import { api } from "./api";
import { STATUS_LABEL, type ConceptStatus } from "./knowledgeBase";
import { useToast } from "./ui";

type Action = "track" | "known" | "dismiss" | "restore";

const LABEL: Record<Action, string> = { track: "要学", known: "已懂", dismiss: "不用记", restore: "恢复" };
const HINT: Record<Action, string> = {
  track: "加入我的概念，明天开始复习",
  known: "记为“能解释”，进入复习，导读会少讲",
  dismiss: "以后不再出现，可以在概念详情里恢复",
  restore: "重新加入我的概念",
};

function actionsFor(status: ConceptStatus): Action[] {
  if (status === "dismissed") return ["restore"];
  if (status === "mastered") return ["dismiss"];
  if (status === "learning") return ["known", "dismiss"];
  return ["track", "known", "dismiss"];
}

async function perform(conceptId: string, action: Action): Promise<void> {
  if (action === "known") await api.setMastery(conceptId, 2);
  else await api.setStance(conceptId, action === "dismiss" ? "dismiss" : "track");
}

export function ConceptStance({ conceptId, status, onChanged, name }: {
  conceptId: string; status: ConceptStatus; onChanged: () => void; name: string;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = async (action: Action) => {
    setBusy(true);
    try {
      await perform(conceptId, action);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "没能保存，请重试");
    } finally {
      setBusy(false);
    }
  };
  const shown = status === "learning" || status === "mastered" || status === "dismissed";
  return (
    <span className="stance" role="group" aria-label={`${name}：怎么处理`}>
      {shown && <span className={`stance-now s-${status}`}>{STATUS_LABEL[status]}</span>}
      {actionsFor(status).map((action) => (
        <button key={action} className="stance-btn" disabled={busy} title={HINT[action]} onClick={() => void run(action)}>
          {LABEL[action]}
        </button>
      ))}
    </span>
  );
}
