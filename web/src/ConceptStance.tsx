import { useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import type { ConceptStatus } from "./knowledgeBase";
import { useToast } from "./ui";

type Action = "track" | "known" | "dismiss" | "restore";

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
  const { msg, t } = useI18n();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const label: Record<Action, string> = {
    track: msg.conceptStance.track,
    known: msg.conceptStance.known,
    dismiss: msg.conceptStance.dismiss,
    restore: msg.conceptStance.restore,
  };
  const hint: Record<Action, string> = {
    track: msg.conceptStance.hintTrack,
    known: msg.conceptStance.hintKnown,
    dismiss: msg.conceptStance.hintDismiss,
    restore: msg.conceptStance.hintRestore,
  };
  const run = async (action: Action) => {
    setBusy(true);
    try {
      await perform(conceptId, action);
      onChanged();
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : msg.common.saveRetry);
    } finally {
      setBusy(false);
    }
  };
  const shown = status === "learning" || status === "mastered" || status === "dismissed";
  return (
    <span className="stance" role="group" aria-label={t(msg.conceptStance.groupAria, { name })}>
      {shown && <span className={`stance-now s-${status}`}>{msg.knowledge.conceptStatuses[status]}</span>}
      {actionsFor(status).map((action) => (
        <button key={action} className="stance-btn" disabled={busy} title={hint[action]} onClick={() => void run(action)}>
          {label[action]}
        </button>
      ))}
    </span>
  );
}
