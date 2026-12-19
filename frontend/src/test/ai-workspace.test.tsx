import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AiWorkspacePage } from "../features/ai-workspace/AiWorkspacePage";
import { installFetch, jsonResponse } from "./helpers";
import { clearCsrfToken, setCsrfToken } from "../lib/api/csrf";

function renderPage() {
  return render(
    <MemoryRouter>
      <AiWorkspacePage />
    </MemoryRouter>,
  );
}

const convRan = {
  id: "11111111-1111-4111-8111-111111111111",
  user_id: "u1",
  agent_key: "ran",
  title: "Halo RAN",
  status: "active",
  created_at: "2026-12-18T10:00:00Z",
  updated_at: "2026-12-18T10:00:00Z",
};

const convChar = {
  id: "22222222-2222-4222-8222-222222222222",
  user_id: "u1",
  agent_key: "char",
  title: "Draft finance",
  status: "active",
  created_at: "2026-12-18T09:00:00Z",
  updated_at: "2026-12-18T09:00:00Z",
};

const msgUser = {
  id: "m1",
  conversation_id: convRan.id,
  role: "user",
  content: "Halo RAN",
  provider: "openrouter",
  model: "test-model",
  input_tokens: null,
  output_tokens: null,
  total_tokens: null,
  correlation_id: "c1",
  created_at: "2026-12-18T10:00:01Z",
};

const msgAsst = {
  id: "m2",
  conversation_id: convRan.id,
  role: "assistant",
  content: "Halo! Ada yang bisa saya bantu?",
  provider: "openrouter",
  model: "test-model",
  input_tokens: 10,
  output_tokens: 8,
  total_tokens: 18,
  correlation_id: "c1",
  created_at: "2026-12-18T10:00:02Z",
};

describe("AI Workspace (F1-D Step 3)", () => {
  beforeEach(() => {
    clearCsrfToken();
    setCsrfToken("test-csrf-token", "authenticated");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("loads conversations and shows selected conversation messages (read/list)", async () => {
    installFetch(async (url) => {
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) {
        return jsonResponse({ status: "ok", items: [convRan, convChar] });
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}`)) {
        return jsonResponse({ conversation: convRan, messages: [msgUser, msgAsst] });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    renderPage();

    expect(await screen.findByText("Draft finance")).toBeTruthy();
    const convButtons = screen.getAllByText("Halo RAN");
    fireEvent.click(convButtons[0]);
    expect(await screen.findByText("Halo! Ada yang bisa saya bantu?")).toBeTruthy();
  });

  it("creates conversation then sends message and persists on remount", async () => {
    let conversations: any[] = [];
    let messages: any[] = [];

    const fetchMock = installFetch(async (url, init) => {
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/v1/ai/conversations?limit=50") && method === "GET") {
        return jsonResponse({ status: "ok", items: conversations });
      }
      if (url.endsWith("/api/v1/ai/conversations") && method === "POST") {
        conversations = [convRan];
        return jsonResponse(convRan, 201);
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}`) && method === "GET") {
        return jsonResponse({ conversation: convRan, messages });
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}/messages`) && method === "POST") {
        messages = [msgUser, msgAsst];
        conversations = [{ ...convRan, updated_at: "2026-12-18T10:00:02Z" }];
        return jsonResponse({
          status: "ok",
          conversation: conversations[0],
          user_message: msgUser,
          assistant_message: msgAsst,
          usage: { input_tokens: 10, output_tokens: 8, total_tokens: 18, estimated_cost_idr: "0.03", pricing_source: "test" },
          budget: { monthly_budget_idr: 100000, hard_cap_idr: 80000, reserve_idr: 20000, spent_idr: "0.03", remaining_to_hard_cap_idr: "79999.97", warnings: [], pricing_validated: true },
        });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    const first = renderPage();
    const textarea = await screen.findByLabelText("Pesan chat");
    fireEvent.change(textarea, { target: { value: "Halo RAN" } });
    fireEvent.click(screen.getByRole("button", { name: "Kirim" }));

    expect(await screen.findByText("Halo! Ada yang bisa saya bantu?")).toBeTruthy();

    // CSRF header present on mutations
    const calls = fetchMock.mock.calls;
    const mutationCalls = calls.filter((c: any[]) => {
      const init = c[1] || {};
      const method = (init.method || "GET").toUpperCase();
      return method !== "GET";
    });
    expect(mutationCalls.length).toBeGreaterThanOrEqual(2);
    for (const c of mutationCalls) {
      const headers = new Headers((c[1] || {}).headers);
      expect(headers.get("X-CSRF-Token")).toBe("test-csrf-token");
    }

    // remount (refresh simulation)
    first.unmount();
    renderPage();
    expect((await screen.findAllByText("Halo RAN")).length).toBeGreaterThan(0);
    fireEvent.click(screen.getAllByText("Halo RAN")[0]);
    expect(await screen.findByText("Halo! Ada yang bisa saya bantu?")).toBeTruthy();
  });

  it("shows pricing-blocked message clearly and preserves draft text", async () => {
    installFetch(async (url, init) => {
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) {
        return jsonResponse({ status: "ok", items: [] });
      }
      if (url.endsWith("/api/v1/ai/conversations") && method === "POST") {
        return jsonResponse(convRan, 201);
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}/messages`) && method === "POST") {
        return jsonResponse(
          { detail: { detail: "AI request blocked: pricing source is not validated. Configure validated pricing before paid requests.", code: "ai_pricing_not_validated" } },
          409,
        );
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}`)) {
        return jsonResponse({ conversation: convRan, messages: [] });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    renderPage();
    const textarea = await screen.findByLabelText("Pesan chat") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Pesan penting" } });
    fireEvent.click(screen.getByRole("button", { name: "Kirim" }));

    expect(await screen.findByText("AI belum aktif (pricing belum tervalidasi)")).toBeTruthy();
    expect(screen.getByDisplayValue("Pesan penting")).toBeTruthy();
  });

  it("prevents double submit while sending", async () => {
    let sendCount = 0;
    let resolveSend: ((v: Response) => void) | undefined;

    installFetch(async (url, init) => {
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) {
        return jsonResponse({ status: "ok", items: [convRan] });
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}`)) {
        return jsonResponse({ conversation: convRan, messages: [] });
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convRan.id}/messages`) && method === "POST") {
        sendCount += 1;
        return await new Promise<Response>((resolve) => { resolveSend = resolve; });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    renderPage();
    fireEvent.click(await screen.findByText("Halo RAN"));
    const textarea = await screen.findByLabelText("Pesan chat");
    fireEvent.change(textarea, { target: { value: "Test double" } });

    const sendBtn = screen.getByRole("button", { name: "Kirim" });
    fireEvent.click(sendBtn);
    fireEvent.click(screen.getByRole("button", { name: "Mengirim..." }));
    fireEvent.click(screen.getByRole("button", { name: "Mengirim..." }));

    await waitFor(() => expect(sendCount).toBe(1));

    // resolve to clean up
    (resolveSend as ((v: Response) => void) | undefined)?.(jsonResponse({
      status: "ok",
      conversation: convRan,
      user_message: msgUser,
      assistant_message: msgAsst,
      usage: { total_tokens: 1 },
      budget: { pricing_validated: true, warnings: [] },
    }));
    expect(await screen.findByText("Halo! Ada yang bisa saya bantu?")).toBeTruthy();
  });

  it("keeps agent locked when opening existing conversation (no cross-agent mixing)", async () => {
    installFetch(async (url) => {
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) {
        return jsonResponse({ status: "ok", items: [convChar] });
      }
      if (url.endsWith(`/api/v1/ai/conversations/${convChar.id}`)) {
        return jsonResponse({ conversation: convChar, messages: [] });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    renderPage();
    fireEvent.click(await screen.findByText("Draft finance"));

    expect(await screen.findByText("Conversation tersimpan")).toBeTruthy();
    // Agent selector shows CHAR active and is disabled
    const charRadio = screen.getByRole("radio", { name: /CHAR/i }) as HTMLButtonElement;
    const ranRadio = screen.getByRole("radio", { name: /RAN/i }) as HTMLButtonElement;
    expect(charRadio.getAttribute("aria-checked")).toBe("true");
    expect(ranRadio.disabled).toBe(true);
    expect(charRadio.disabled).toBe(true);
  });
});
