import { apiRequest, ApiError, NetworkError } from "./client";

export type AgentKey = "ran" | "char" | "racha";

export interface AIConversation {
  id: string;
  user_id: string;
  agent_key: AgentKey | string;
  title: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface AIMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | string;
  content: string;
  provider: string | null;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  correlation_id: string;
  created_at: string;
}

export interface AIConversationDetail {
  conversation: AIConversation;
  messages: AIMessage[];
}

export interface AIConversationListResponse {
  status: "ok";
  items: AIConversation[];
}

export interface AISendMessageResponse {
  status: "ok";
  conversation: AIConversation;
  user_message: AIMessage;
  assistant_message: AIMessage;
  usage: {
    input_tokens?: number | null;
    output_tokens?: number | null;
    total_tokens?: number | null;
    estimated_cost_idr?: string | null;
    pricing_source?: string | null;
  };
  budget: {
    monthly_budget_idr?: number;
    hard_cap_idr?: number;
    reserve_idr?: number;
    spent_idr?: string;
    remaining_to_hard_cap_idr?: string;
    warnings?: string[];
    pricing_validated?: boolean;
  };
}

export function isAiAgentKey(value: string): value is AgentKey {
  return value === "ran" || value === "char" || value === "racha";
}

export async function listConversations(limit = 50): Promise<AIConversation[]> {
  const data = await apiRequest<AIConversationListResponse>(`/api/v1/ai/conversations?limit=${encodeURIComponent(String(limit))}`, {
    method: "GET",
  });
  return Array.isArray(data.items) ? data.items : [];
}

export async function createConversation(payload: { agent_key: AgentKey; title?: string | null }): Promise<AIConversation> {
  return apiRequest<AIConversation>("/api/v1/ai/conversations", {
    method: "POST",
    body: payload,
  });
}

export async function getConversation(conversationId: string): Promise<AIConversationDetail> {
  return apiRequest<AIConversationDetail>(`/api/v1/ai/conversations/${encodeURIComponent(conversationId)}`, {
    method: "GET",
  });
}

export async function sendMessage(conversationId: string, content: string): Promise<AISendMessageResponse> {
  return apiRequest<AISendMessageResponse>(`/api/v1/ai/conversations/${encodeURIComponent(conversationId)}/messages`, {
    method: "POST",
    body: { content },
  });
}

export type AiUiError = {
  title: string;
  message: string;
  code?: string;
  kind: "pricing_blocked" | "budget_blocked" | "forbidden" | "auth" | "network" | "conflict" | "unknown";
  retryAfterSeconds?: number;
};

export function mapAiError(err: unknown): AiUiError {
  if (err instanceof NetworkError) {
    return {
      title: "Koneksi bermasalah",
      message: err.detail,
      kind: "network",
    };
  }
  if (err instanceof ApiError) {
    const code = err.code;
    if (err.status === 401) {
      return { title: "Sesi berakhir", message: "Sesi Anda tidak valid. Silakan login kembali.", code, kind: "auth" };
    }
    if (err.status === 403) {
      return { title: "Akses ditolak", message: "Akses AI Workspace ditolak oleh backend.", code, kind: "forbidden" };
    }
    if (code === "ai_pricing_not_validated") {
      return {
        title: "AI belum aktif (pricing belum tervalidasi)",
        message:
          "Request AI diblokir oleh guard: pricing/token cost belum tervalidasi. Ini aman (mencegah biaya tak terkendali). Pesan Anda tidak dikirim ke provider.",
        code,
        kind: "pricing_blocked",
      };
    }
    if (code === "ai_budget_hard_cap") {
      return {
        title: "Budget AI mencapai hard cap",
        message: "Request diblokir karena hard cap budget AI global tercapai. Tidak ada call ke provider.",
        code,
        kind: "budget_blocked",
      };
    }
    if (code === "ai_usage_unknown") {
      return {
        title: "Usage token tidak diketahui",
        message: "Respons AI diblokir karena usage token tidak tersedia untuk kalkulasi biaya tervalidasi. Tidak ada biaya yang ditebak.",
        code,
        kind: "conflict",
      };
    }
    if (code === "ai_timeout") {
      return {
        title: "AI timeout",
        message: err.detail || "Permintaan AI timeout. Coba lagi secara manual jika perlu.",
        code,
        kind: "unknown",
      };
    }
    if (code === "ai_provider_unavailable" || code === "ai_provider_error" || code === "ai_bad_response") {
      return {
        title: "Layanan AI bermasalah",
        message: err.detail || "Provider AI mengembalikan error. Coba lagi secara manual jika aman.",
        code,
        kind: "unknown",
      };
    }
    if (err.status === 409) {
      return {
        title: "Request diblokir",
        message: err.detail || "Request AI diblokir oleh policy/backend.",
        code,
        kind: "conflict",
      };
    }
    if (err.status === 429) {
      return {
        title: "Terlalu banyak permintaan",
        message: err.retryAfterSeconds
          ? `Terlalu banyak permintaan. Coba lagi dalam ${err.retryAfterSeconds} detik.`
          : "Terlalu banyak permintaan. Coba lagi sebentar.",
        code,
        kind: "unknown",
        retryAfterSeconds: err.retryAfterSeconds,
      };
    }
    if (err.status >= 500) {
      return { title: "Layanan AI bermasalah", message: err.detail || "Server mengalami gangguan.", code, kind: "unknown" };
    }
    return { title: "Permintaan gagal", message: err.detail || "Permintaan AI gagal.", code, kind: "unknown" };
  }
  return { title: "Terjadi kesalahan", message: "Terjadi kesalahan pada AI Workspace.", kind: "unknown" };
}
