import { Sparkles } from "lucide-react";
import { useI18n } from "../i18n";
import { phaseText, type LiveState } from "./live";
import { Wait } from "../Wait";

export function LiveAnswer({ live, answerer, fallback }: { live: LiveState; answerer: string | null; fallback: string }) {
  const { ui, msg } = useI18n();
  const text = live.ended === "not_live" || live.phase === null ? fallback : phaseText(live.phase, answerer, ui);
  return (
    <div className="chat-answer live" role="status" aria-live="polite">
      <div className="chat-phase"><Wait noRole timer={false}>{null}</Wait>{text}</div>
      {live.draft.length > 0 && (
        <div className="chat-draft">
          <span className="badge b-model"><Sparkles size={10} aria-hidden />{msg.chat.live.draftBadge}</span>
          {live.draft.map((statement, index) => <p key={index}>{statement}</p>)}
        </div>
      )}
    </div>
  );
}
