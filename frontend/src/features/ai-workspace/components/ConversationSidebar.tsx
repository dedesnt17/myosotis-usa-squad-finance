import type { AIConversation } from "../../../lib/api/ai";
import type { AgentKey } from "./types";
import { getAgent, formatTimeLabel, isAgentKey } from "./types";

type Props = {
  conversations: AIConversation[];
  activeId: string | null;
  activeAgent: AgentKey;
  loading?: boolean;
  onSelect: (id: string) => void;
  onNewChat: () => void;
};

export function ConversationSidebar({ conversations, activeId, activeAgent, loading, onSelect, onNewChat }: Props) {
  const activeAgentProfile = getAgent(activeAgent);
  return (
    <aside className="ai-sidebar" aria-label="Daftar percakapan">
      <div className="ai-sidebar-head">
        <div>
          <p className="eyebrow">AI Workspace</p>
          <h2 className="ai-sidebar-title">Percakapan</h2>
        </div>
        <button type="button" className="btn btn-primary btn-small" onClick={onNewChat}>
          + New Chat
        </button>
      </div>

      <div className="ai-sidebar-agent-note">
        <span className={`agent-dot agent-dot-${activeAgentProfile.tone}`} aria-hidden="true" />
        <span>Agent aktif: <strong>{activeAgentProfile.name}</strong></span>
      </div>

      <div className="ai-conversation-list">
        {loading ? (
          <div className="ai-empty-sidebar">
            <p className="ai-empty-sidebar-title">Memuat percakapan...</p>
            <p className="muted small">Mengambil riwayat dari backend.</p>
          </div>
        ) : conversations.length === 0 ? (
          <div className="ai-empty-sidebar">
            <p className="ai-empty-sidebar-title">Belum ada percakapan</p>
            <p className="muted small">Mulai chat baru. Percakapan akan tersimpan setelah dibuat.</p>
          </div>
        ) : (
          conversations.map((conv) => {
            const agent = getAgent(isAgentKey(conv.agent_key) ? conv.agent_key : "ran");
            const active = conv.id === activeId;
            return (
              <button
                key={conv.id}
                type="button"
                className={`ai-conversation-item ${active ? "active" : ""}`}
                onClick={() => onSelect(conv.id)}
              >
                <div className="ai-conversation-item-top">
                  <span className={`agent-badge agent-badge-${agent.tone}`}>{agent.name}</span>
                  <span className="ai-conversation-time">{formatTimeLabel(conv.updated_at)}</span>
                </div>
                <div className="ai-conversation-title">{conv.title || "Percakapan baru"}</div>
                <div className="ai-conversation-preview">Riwayat tersimpan • {conv.status}</div>
              </button>
            );
          })
        )}
      </div>

      <div className="ai-sidebar-foot">
        <p className="muted small">Riwayat disimpan per user & agent (backend). Owner-only.</p>
      </div>
    </aside>
  );
}
