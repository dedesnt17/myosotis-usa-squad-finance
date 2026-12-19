import { useEffect, useRef } from "react";
import type { AIMessage } from "../../../lib/api/ai";
import type { AgentProfile } from "./types";
import { MessageBubble } from "./MessageBubble";
import { EmptyState, ErrorState } from "../../../components/feedback/States";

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
        <div className="chat-empty-hero">
          <div className="spinner" aria-hidden="true" />
          <p className="muted">Memuat percakapan...</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="chat-thread chat-thread-empty">
        <div className="chat-empty-note" style={{ maxWidth: 720, margin: "0 auto" }}>
          <ErrorState title="Gagal memuat percakapan" detail={error} onRetry={onRetry} />
        </div>
      </div>
    );
  }

  if (messages.length === 0) {
    return (
      <div className="chat-thread chat-thread-empty">
        <div className="chat-empty-hero">
          <div className={`chat-empty-icon chat-empty-icon-${agent.tone}`} aria-hidden="true">
            {agent.name.slice(0, 1)}
          </div>
          <p className="eyebrow">{isDraft ? "New Chat" : "Percakapan"}</p>
          <h3 className="chat-empty-title">{isDraft ? `Mulai percakapan dengan ${agent.name}` : `Percakapan dengan ${agent.name}`}</h3>
          <p className="muted chat-empty-desc">{agent.description}</p>
          <div className="chat-suggestions">
            {agent.key === "ran" && (
              <>
                <span className="suggestion-pill">Draft caption campaign</span>
                <span className="suggestion-pill">Ide konten minggu ini</span>
              </>
            )}
            {agent.key === "char" && (
              <>
                <span className="suggestion-pill">Bantu draft transaksi</span>
                <span className="suggestion-pill">Rapikan catatan finance</span>
              </>
            )}
            {agent.key === "racha" && (
              <>
                <span className="suggestion-pill">Ringkas kondisi finance</span>
                <span className="suggestion-pill">Jelaskan tren pengeluaran</span>
              </>
            )}
          </div>
          {sending ? (
            <div className="chat-sending-indicator" aria-live="polite" style={{ margin: "20px auto 0" }}>
              <span className="chat-sending-dots" aria-hidden="true"><span /><span /><span /></span>
              <span>{agent.name} sedang memproses...</span>
            </div>
          ) : (
            <div className="chat-empty-note">
              <EmptyState
                title={isDraft ? "Draft baru" : "Belum ada pesan"}
                detail="Tulis pesan di bawah. Pesan akan dikirim ke backend AI setelah conversation berhasil dibuat."
              />
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="chat-thread" aria-label="Riwayat chat" aria-live="polite">
      {messages.map((msg) => (
        <MessageBubble key={msg.id} message={msg} agentName={agent.name} agentTone={agent.tone} />
      ))}
      {sending && (
        <div className="chat-sending-indicator" aria-live="polite">
          <span className="chat-sending-dots" aria-hidden="true"><span /><span /><span /></span>
          <span>{agent.name} sedang memproses...</span>
        </div>
      )}
      <div ref={bottomRef} />
    </div>
  );
}
