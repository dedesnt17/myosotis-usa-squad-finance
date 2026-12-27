import { useEffect, useState } from "react";
import { AgentIcon } from "./AgentIcon";
import type { AgentKey } from "./types";
import type { AIMessage } from "../../../lib/api/ai";
import { formatTimeLabel } from "./types";
import { MarkdownContent } from "./MarkdownContent";
import { asksForReport } from "../../../lib/api/reports";
import { splitProposals } from "./draftProposals";
import { ProposalCard } from "./ProposalCard";
import { ReportButton } from "./ReportButton";

type Props = {
  message: AIMessage;
  agentName: string;
  agentTone: AgentKey;
  typing?: boolean;
  onTyping?: () => void;
  /** Pesan user sebelum jawaban ini. */
  request?: string;
};

/** Memunculkan teks bertahap (maks. ~2,5 detik). Langsung penuh bila user memilih kurangi animasi. */
function useTypewriter(text: string, enabled: boolean, onStep?: () => void): string {
  const animate = enabled && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === false;
  const [length, setLength] = useState(animate ? 0 : text.length);

  useEffect(() => {
    if (!animate) return;
    const step = Math.max(2, Math.ceil(text.length / 100));
    const timer = window.setInterval(() => {
      setLength((n) => {
        if (n + step >= text.length) window.clearInterval(timer);
        return n + step;
      });
    }, 25);
    return () => window.clearInterval(timer);
  }, [animate, text]);

  useEffect(() => {
    if (animate) onStep?.();
  }, [animate, length, onStep]);

  return animate ? text.slice(0, length) : text;
}

export function MessageBubble({ message, agentName, agentTone, typing = false, onTyping, request = "" }: Props) {
  const isUser = message.role === "user";
  const { text, proposals } = !isUser && agentTone === "char" ? splitProposals(message.content) : { text: message.content, proposals: [] };
  const shown = useTypewriter(text, typing && !isUser, onTyping);
  const done = shown.length >= text.length;
  return (
    <div className={`chat-row ${isUser ? "chat-row-user" : "chat-row-assistant"}`}>
      {!isUser && (
        <AgentIcon agent={agentTone} />
      )}
      <div className={`chat-bubble ${isUser ? "chat-bubble-user" : "chat-bubble-assistant"}`}>
        <div className="chat-bubble-meta">
          <span className="chat-bubble-author">{isUser ? "You" : agentName}</span>
          <span className="chat-bubble-time">{formatTimeLabel(message.created_at)}</span>
        </div>
        <div className="chat-bubble-content">
          {isUser ? message.content : <MarkdownContent content={shown} className={done ? undefined : "is-typing"} />}
          {done && proposals.map((p, i) => <ProposalCard key={i} proposal={p} idempotencyKey={`chat:${message.id}:${i}`} />)}
          {done && !isUser && agentTone === "racha" && asksForReport(request) && <ReportButton request={request} />}
        </div>
      </div>
    </div>
  );
}
