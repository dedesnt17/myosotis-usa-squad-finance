import { useCallback, useEffect, useRef } from "react";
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
  pending?: string | null;
  typingId?: string | null;
  error?: string | null;
  onRetry?: () => void;
};

export function ChatThread({ agent, messages, isDraft, loading, sending, pending, typingId, error, onRetry }: Props) {
  const threadRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    // Geser hanya area chat, bukan seluruh halaman.
    const el = threadRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, loading, sending, pending]);

  // Ikuti jawaban yang sedang diketik, kecuali user sedang membaca ke atas.
  const follow = useCallback(() => {
    const el = threadRef.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 80) el.scrollTop = el.scrollHeight;
  }, []);

  if (loading && !sending) {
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

  if (messages.length === 0 && !sending) {
    return (
      <div className="chat-thread chat-thread-empty">
        <AgentIcon agent={agent.key} />
        <h3 className="chat-empty-title">{isDraft ? `Mulai percakapan dengan ${agent.name}` : `Percakapan dengan ${agent.name}`}</h3>
        <p className="muted">{agent.description}</p>
      </div>
    );
  }

  return (
    <div className="chat-thread" ref={threadRef} aria-label="Riwayat chat" aria-live="polite">
      {messages.map((msg, index) => (
        <MessageBubble key={msg.id} request={messages[index - 1]?.content} message={msg} agentName={agent.name} agentTone={agent.key} typing={msg.id === typingId} onTyping={follow} />
      ))}
      {pending && (
        <div className="chat-row chat-row-user">
          <div className="chat-bubble chat-bubble-user">
            <div className="chat-bubble-meta"><span className="chat-bubble-author">You</span></div>
            <div className="chat-bubble-content">{pending}</div>
          </div>
        </div>
      )}
      {sending && (
        <div className="chat-row chat-row-assistant">
          <AgentIcon agent={agent.key} />
          <div className="chat-bubble chat-bubble-assistant chat-thinking" role="status">
            <span className="typing-dots" aria-hidden="true"><i /><i /><i /></span>
            <span>{agent.name} sedang memproses...</span>
          </div>
        </div>
      )}
    </div>
  );
}
