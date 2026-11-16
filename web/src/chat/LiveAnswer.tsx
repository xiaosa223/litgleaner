import { Sparkles } from "lucide-react";
import { phaseText, type LiveState } from "./live";
import { Wait } from "../Wait";

export function LiveAnswer({ live, answerer, fallback }: { live: LiveState; answerer: string | null; fallback: string }) {
  const text = live.ended === "not_live" || live.phase === null ? fallback : phaseText(live.phase, answerer);
  return (
    <div className="chat-answer live" role="status" aria-live="polite">
      <div className="chat-phase"><Wait noRole timer={false}>{null}</Wait>{text}</div>
      {live.draft.length > 0 && (
        <div className="chat-draft">
          <span className="badge b-model"><Sparkles size={10} aria-hidden />草稿 · 未核验</span>
          {live.draft.map((statement, index) => <p key={index}>{statement}</p>)}
        </div>
      )}
    </div>
  );
}
