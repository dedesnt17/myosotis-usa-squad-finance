import { ChatsCircle, Plus } from "@phosphor-icons/react";
import { EmptyState } from "../../../components/feedback/States";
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

export function ConversationSidebar({ conversations, activeId, loading, onSelect, onNewChat }: Props) {
  return (
    <aside className="ai-sidebar" aria-label="Daftar percakapan">
      <div className="ai-sidebar-head">
        <h2 className="ai-sidebar-title">Percakapan</h2>
        <button type="button" className="btn btn-primary btn-small" onClick={onNewChat}>
          <Plus size={15} aria-hidden="true" />New Chat
        </button>
      </div>

      <div className="ai-conversation-list">
        {loading ? (
          <EmptyState icon={ChatsCircle} title="Memuat percakapan..." detail="Mengambil riwayat." />
        ) : conversations.length === 0 ? (
          <EmptyState icon={ChatsCircle} title="Belum ada percakapan" detail="Mulai chat baru, riwayatnya tersimpan otomatis." />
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
                  <span className={`agent-badge tone-${agent.tone}`}>{agent.name}</span>
                  <span className="ai-conversation-time">{formatTimeLabel(conv.updated_at)}</span>
                </div>
                <div className="ai-conversation-title">{conv.title || "Percakapan baru"}</div>
                <div className="ai-conversation-preview">{conv.status}</div>
              </button>
            );
          })
        )}
      </div>

    </aside>
  );
}
