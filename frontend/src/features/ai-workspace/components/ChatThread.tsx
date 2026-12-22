import { CircleNotch } from "@phosphor-icons/react";
import { useEffect, useRef } from "react";
import { AgentIcon } from "./AgentIcon";
import type { AIMessage } from "../../../lib/api/ai";
import type { AgentProfile } from "./types";
import { MessageBubble } from "./MessageBubble";
import { ErrorState } from "../../../components/feedback/States";

type Props = {
  agent: AgentProfile;
  messages: AIMessage[];
  isDraft: boolean;
  loading?: boolean;
  sending?: boolean;
  error?: string | null;
  onRetry?: () => void;
};

export function ChatThread({ agent, messages, isDraft, loading, sending, error, onRetry }: Props) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = bottomRef.current as (HTMLDivElement & { scrollIntoView?: (opts?: ScrollIntoViewOptions) => void }) | null;
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, loading, sending]);

  if (loading) {
    return (
      <div className="chat-thread chat-thread-empty">
        <div className="spinner" aria-hidden="true" />
        <p className="muted">Memuat percakapan...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="chat-thread chat-thread-empty">
        <ErrorState title="Gagal memuat percakapan" detail={error} onRetry={onRetry} />
      </div>
    );
  }

  if (messages.length === 0) {
    return (
      <div className="chat-thread chat-thread-empty">
        <AgentIcon agent={agent.key} />
        <h3 className="chat-empty-title">{isDraft ? `Mulai percakapan dengan ${agent.name}` : `Percakapan dengan ${agent.name}`}</h3>
        <p className="muted">{agent.description}</p>
        {sending && (
        <div className="chat-sending-indicator" aria-live="polite">
          <CircleNotch size={16} aria-hidden="true" />
          <span>{agent.name} sedang memproses...</span>
        </div>
        )}
      </div>
    );
  }

  return (
    <div className="chat-thread" aria-label="Riwayat chat" aria-live="polite">
      {messages.map((msg) => (
        <MessageBubble key={msg.id} message={msg} agentName={agent.name} agentTone={agent.key} />
      ))}
      {sending && (
        <div className="chat-sending-indicator" aria-live="polite">
          <CircleNotch size={16} aria-hidden="true" />
          <span>{agent.name} sedang memproses...</span>
        </div>
      )}
      <div ref={bottomRef} />
    </div>
  );
}
