import { ChatsCircle, Coins, Info, WarningCircle } from "@phosphor-icons/react";
import { AgentIcon } from "./components/AgentIcon";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AgentSelector } from "./components/AgentSelector";
import { ConversationSidebar } from "./components/ConversationSidebar";
import { ChatThread } from "./components/ChatThread";
import { ChatComposer } from "./components/ChatComposer";
import { getAgent, isAgentKey, type AgentKey } from "./components/types";
import {
  createConversation,
  getConversation,
  listConversations,
  mapAiError,
  sendMessage,
  type AIConversation,
  type AIMessage,
  type AiUiError,
} from "../../lib/api/ai";

function sortConversations(items: AIConversation[]): AIConversation[] {
  return [...items].sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime());
}

function upsertConversation(list: AIConversation[], item: AIConversation): AIConversation[] {
  const next = [item, ...list.filter((c) => c.id !== item.id)];
  return sortConversations(next);
}

export function AiWorkspacePage() {
  const [selectedAgent, setSelectedAgent] = useState<AgentKey>("ran");
  const [conversations, setConversations] = useState<AIConversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AIMessage[]>([]);
  const [draft, setDraft] = useState("");

  const [loadingList, setLoadingList] = useState(true);
  const [loadingThread, setLoadingThread] = useState(false);
  const [sending, setSending] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [typingId, setTypingId] = useState<string | null>(null);

  const [listError, setListError] = useState<string | null>(null);
  const [threadError, setThreadError] = useState<string | null>(null);
  const [sendError, setSendError] = useState<AiUiError | null>(null);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [lastBudget, setLastBudget] = useState<{
    spent_idr?: string;
    hard_cap_idr?: number;
    remaining_to_hard_cap_idr?: string;
    warnings?: string[];
    pricing_validated?: boolean;
  } | null>(null);

  const activeConversation = useMemo(
    () => conversations.find((c) => c.id === activeConversationId) ?? null,
    [conversations, activeConversationId],
  );

  const activeAgentKey: AgentKey = activeConversation && isAgentKey(activeConversation.agent_key)
    ? activeConversation.agent_key
    : selectedAgent;
  const activeAgent = getAgent(activeAgentKey);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    setListError(null);
    try {
      const items = await listConversations(50);
      setConversations(sortConversations(items));
    } catch (err) {
      setListError(mapAiError(err).message);
    } finally {
      setLoadingList(false);
    }
  }, []);

  const loadThread = useCallback(async (conversationId: string) => {
    setLoadingThread(true);
    setThreadError(null);
    try {
      const detail = await getConversation(conversationId);
      setMessages(detail.messages || []);
      setConversations((prev) => upsertConversation(prev, detail.conversation));
    } catch (err) {
      setMessages([]);
      setThreadError(mapAiError(err).message);
    } finally {
      setLoadingThread(false);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const handleNewChat = () => {
    if (sending) return;
    setTypingId(null);
    setActiveConversationId(null);
    setMessages([]);
    setThreadError(null);
    setSendError(null);
    setDraft("");
    setMobileSidebarOpen(false);
  };

  const handleSelectConversation = async (id: string) => {
    if (sending) return;
    setTypingId(null);
    setActiveConversationId(id);
    setSendError(null);
    setMobileSidebarOpen(false);
    const conv = conversations.find((c) => c.id === id);
    if (conv && isAgentKey(conv.agent_key)) setSelectedAgent(conv.agent_key);
    await loadThread(id);
  };

  const handleAgentChange = (key: AgentKey) => {
    if (activeConversationId) return; // prevent mixing agent within existing conversation
    setSelectedAgent(key);
  };

  const handleSend = async () => {
    const content = draft.trim();
    if (!content || sending) return;

    setSending(true);
    setSendError(null);
    setTypingId(null);
    // Tampilkan pesan user segera; composer dikosongkan selama menunggu jawaban.
    setPending(content);
    setDraft("");

    let conversationId = activeConversationId;
    try {
      // Create conversation first when starting a new draft.
      if (!conversationId) {
        const title = content.length > 48 ? `${content.slice(0, 48)}…` : content;
        const created = await createConversation({ agent_key: selectedAgent, title });
        conversationId = created.id;
        setConversations((prev) => upsertConversation(prev, created));
        setActiveConversationId(created.id);
        setMessages([]);
      }

      const result = await sendMessage(conversationId, content);
      setMessages((prev) => {
        // Avoid accidental duplication if a retry/race happens.
        const seen = new Set(prev.map((m) => m.id));
        const appended = [...prev];
        for (const msg of [result.user_message, result.assistant_message]) {
          if (!seen.has(msg.id)) appended.push(msg);
        }
        return appended;
      });
      setConversations((prev) => upsertConversation(prev, result.conversation));
      setTypingId(result.assistant_message.id);
      setLastBudget(result.budget || null);
    } catch (err) {
      const mapped = mapAiError(err);
      setSendError(mapped);
      setDraft((current) => current || content);
      // Keep draft text so user doesn't need to retype (especially pricing-blocked).
      // If conversation was created but send failed, keep it active and refresh list/detail.
      if (conversationId && !activeConversationId) {
        setActiveConversationId(conversationId);
      }
      if (conversationId) {
        // Refresh list so newly created conversation appears; don't block on failure.
        void listConversations(50).then((items) => setConversations(sortConversations(items))).catch(() => {});
        // If we already had messages loaded, keep them; otherwise try load thread.
        if (!activeConversationId) {
          void getConversation(conversationId).then((d) => setMessages(d.messages || [])).catch(() => {});
        }
      }
    } finally {
      setPending(null);
      setSending(false);
    }
  };

  return (
    <div className="page-stack ai-page">
      <header className="page-heading">
        <div>
          <h2>AI Workspace</h2>
          <p>Ngobrol dengan RAN, CHAR, dan RACHA.</p>
        </div>
        <div className="chip-row">
          <span className="chip"><Info size={15} aria-hidden="true" />Pricing: {lastBudget?.pricing_validated ? "tervalidasi" : "belum tervalidasi"}</span>
          {lastBudget?.spent_idr != null && lastBudget?.hard_cap_idr != null && (
            <span className="chip"><Coins size={15} aria-hidden="true" />Budget: Rp{lastBudget.spent_idr} / Rp{lastBudget.hard_cap_idr}</span>
          )}
        </div>
      </header>

      {listError && (
        <div className="notice notice-error" role="alert">
          <strong>Gagal memuat daftar percakapan.</strong>
          <div className="notice-sub">{listError}</div>
          <div style={{ marginTop: 10 }}>
            <button type="button" className="btn btn-secondary btn-small" onClick={() => void loadList()} disabled={loadingList}>
              {loadingList ? "Memuat..." : "Muat ulang"}
            </button>
          </div>
        </div>
      )}

      <section className="ai-workspace-shell">
        <button
          type="button"
          className="btn btn-ghost btn-small ai-mobile-sidebar-toggle"
          onClick={() => setMobileSidebarOpen((v) => !v)}
          aria-expanded={mobileSidebarOpen}
          aria-controls="ai-sidebar-panel"
        >
          <ChatsCircle size={16} aria-hidden="true" />
          {mobileSidebarOpen ? "Tutup daftar chat" : "Buka daftar chat"}
        </button>

        <div className={`ai-workspace-grid ${mobileSidebarOpen ? "sidebar-open" : ""}`}>
          <div id="ai-sidebar-panel" className="ai-sidebar-wrap">
            <ConversationSidebar
              conversations={conversations}
              activeId={activeConversationId}
              activeAgent={activeAgentKey}
              loading={loadingList}
              onSelect={(id) => void handleSelectConversation(id)}
              onNewChat={handleNewChat}
            />
          </div>

          <div className="ai-main">
            <div className="ai-main-head">
              <div className="ai-main-head-left">
                <AgentIcon agent={activeAgent.key} />
                <div>
                  <strong>{activeAgent.name}</strong>
                  <p className="muted small">{activeAgent.role}</p>
                </div>
              </div>
              <div className="ai-main-head-right">
                {activeConversation ? (
                  <span className="status-pill pill-info">Conversation tersimpan</span>
                ) : (
                  <span className="status-pill pill-muted">Draft baru</span>
                )}
              </div>
            </div>

            <div className="ai-agent-selector-wrap">
              <AgentSelector value={activeAgentKey} onChange={handleAgentChange} disabled={!!activeConversation || sending} />
            </div>

            {sendError && (
              <div className={`notice ${sendError.kind === "pricing_blocked" || sendError.kind === "budget_blocked" ? "notice-warn" : "notice-error"}`} role="alert" style={{ margin: "12px 16px 0" }}>
                <WarningCircle size={18} aria-hidden="true" />
                <div>
                <strong>{sendError.title}</strong>
                <div className="notice-sub" style={{ color: "inherit" }}>{sendError.message}</div>
                {sendError.kind === "pricing_blocked" && (
                  <div className="muted small" style={{ marginTop: 8 }}>
                    Status: pricing belum tervalidasi. Pesan Anda tetap ada di composer; belum dikirim ke provider. Jangan retry otomatis.
                  </div>
                )}
                {sendError.code === "ai_usage_unknown" && (
                  <div className="muted small" style={{ marginTop: 8 }}>
                    Pesan Anda tetap ada di composer. Sistem tidak menebak token/cost.
                  </div>
                )}
                </div>
              </div>
            )}

            <ChatThread
              agent={activeAgent}
              messages={messages}
              isDraft={!activeConversation}
              loading={loadingThread}
              sending={sending}
              pending={pending}
              typingId={typingId}
              error={threadError}
              onRetry={activeConversationId ? () => void loadThread(activeConversationId) : undefined}
            />
            <ChatComposer
              value={draft}
              onChange={setDraft}
              onSend={() => void handleSend()}
              agentName={activeAgent.name}
              disabled={loadingThread}
              sending={sending}
            />
          </div>
        </div>
      </section>
    </div>
  );
}
