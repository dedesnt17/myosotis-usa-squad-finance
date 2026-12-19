import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AiWorkspacePage } from "../features/ai-workspace/AiWorkspacePage";
import { installFetch, jsonResponse } from "./helpers";
import { clearCsrfToken, setCsrfToken } from "../lib/api/csrf";

const conv = {
  id: "11111111-1111-4111-8111-111111111111",
  user_id: "u1",
  agent_key: "char",
  title: "Test",
  status: "active",
  created_at: "2026-12-18T10:00:00Z",
  updated_at: "2026-12-18T10:00:00Z",
};

function renderPage() {
  return render(<MemoryRouter><AiWorkspacePage /></MemoryRouter>);
}

describe("AI Workspace Step 4 (UX/markdown/errors)", () => {
  beforeEach(() => {
    clearCsrfToken();
    setCsrfToken("test-csrf-token", "authenticated");
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders assistant markdown safely (no raw HTML execution)", async () => {
    const md = "# Judul\n\n**Tebal** dan *miring*\n\n- item satu\n- item dua\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n```js\nconst x = 1;\n```\n\n<script>alert('xss')</script>";
    installFetch(async (url) => {
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) return jsonResponse({ status: "ok", items: [conv] });
      if (url.endsWith(`/api/v1/ai/conversations/${conv.id}`)) {
        return jsonResponse({
          conversation: conv,
          messages: [
            { id: "m1", conversation_id: conv.id, role: "assistant", content: md, provider: "openrouter", model: "m", input_tokens: 1, output_tokens: 1, total_tokens: 2, correlation_id: "c1", created_at: "2026-12-18T10:00:02Z" },
          ],
        });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    const { container } = renderPage();
    fireEvent.click(await screen.findByText("Test"));

    expect(await screen.findByText("Judul")).toBeTruthy();
    expect(screen.getByText("Tebal")).toBeTruthy();
    expect(screen.getByText("miring")).toBeTruthy();
    expect(screen.getByText("item satu")).toBeTruthy();
    expect(screen.getByText("const x = 1;")).toBeTruthy();
    expect(screen.getByText("A")).toBeTruthy();
    // XSS: script tag must not exist as executable element
    expect(container.querySelector("script")).toBeNull();
    // but the text should be visible as plain text
    expect(screen.getByText("<script>alert('xss')</script>")).toBeTruthy();
  });

  it("maps ai_usage_unknown and preserves draft", async () => {
    installFetch(async (url, init) => {
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) return jsonResponse({ status: "ok", items: [conv] });
      if (url.endsWith(`/api/v1/ai/conversations/${conv.id}`)) return jsonResponse({ conversation: conv, messages: [] });
      if (url.endsWith(`/api/v1/ai/conversations/${conv.id}/messages`) && method === "POST") {
        return jsonResponse({ detail: { detail: "token usage unknown", code: "ai_usage_unknown" } }, 409);
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    renderPage();
    fireEvent.click(await screen.findByText("Test"));
    const textarea = await screen.findByLabelText("Pesan chat") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Draft aman" } });
    fireEvent.click(screen.getByRole("button", { name: "Kirim" }));

    expect(await screen.findByText("Usage token tidak diketahui")).toBeTruthy();
    expect(screen.getByDisplayValue("Draft aman")).toBeTruthy();
  });

  it("shows sending indicator while request is in flight", async () => {
    let resolveSend: ((v: Response) => void) | undefined;
    installFetch(async (url, init) => {
      const method = (init?.method || "GET").toUpperCase();
      if (url.endsWith("/api/v1/ai/conversations?limit=50")) return jsonResponse({ status: "ok", items: [conv] });
      if (url.endsWith(`/api/v1/ai/conversations/${conv.id}`)) return jsonResponse({ conversation: conv, messages: [] });
      if (url.endsWith(`/api/v1/ai/conversations/${conv.id}/messages`) && method === "POST") {
        return await new Promise<Response>((resolve) => { resolveSend = resolve; });
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    renderPage();
    fireEvent.click(await screen.findByText("Test"));
    const textarea = await screen.findByLabelText("Pesan chat");
    fireEvent.change(textarea, { target: { value: "Halo" } });
    fireEvent.click(screen.getByRole("button", { name: "Kirim" }));

    expect(await screen.findByText(/sedang memproses/i)).toBeTruthy();

    (resolveSend as ((v: Response) => void) | undefined)?.(jsonResponse({
      status: "ok",
      conversation: conv,
      user_message: { id: "u1m", conversation_id: conv.id, role: "user", content: "Halo", provider: "openrouter", model: "m", input_tokens: null, output_tokens: null, total_tokens: null, correlation_id: "c1", created_at: "2026-12-18T10:00:01Z" },
      assistant_message: { id: "a1m", conversation_id: conv.id, role: "assistant", content: "Hai", provider: "openrouter", model: "m", input_tokens: 1, output_tokens: 1, total_tokens: 2, correlation_id: "c1", created_at: "2026-12-18T10:00:02Z" },
      usage: { total_tokens: 2, estimated_cost_idr: "0.01", pricing_source: "test" },
      budget: { monthly_budget_idr: 100000, hard_cap_idr: 80000, reserve_idr: 20000, spent_idr: "0.01", remaining_to_hard_cap_idr: "79999.99", warnings: [], pricing_validated: true },
    }));
    expect(await screen.findByText("Hai")).toBeTruthy();
  });
});
