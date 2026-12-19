import { vi } from "vitest";
import type { UserPublic } from "../types/api";

export type FakePurpose = "pre_auth" | "authenticated";

export function fakeCsrfToken(purpose: FakePurpose): string {
  const payload = {
    n: "phase22-test-nonce-1234",
    iat: 1_700_000_000,
    exp: 4_102_444_800,
    p: purpose,
    s: purpose === "authenticated" ? "test-session-id" : "anon",
  };
  const encoded = btoa(JSON.stringify(payload))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `${encoded}.test-signature`;
}

export function setCsrfCookie(token: string): void {
  document.cookie = `myosotis_csrf=${encodeURIComponent(token)}; path=/`;
}

export function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

export function makeUser(role: string, username = "phase22_test"): UserPublic {
  return {
    id: "11111111-1111-4111-8111-111111111111",
    username,
    display_name: `Phase22 Test ${role}`,
    role,
    is_active: true,
    last_login_at: null,
  };
}

export function meBody(user: UserPublic) {
  return { status: "ok", user, session_expires_at: "2099-01-01T00:00:00Z" };
}

export function loginBody(user: UserPublic, csrfToken: string) {
  return { status: "ok", user, csrf_token: csrfToken };
}

export function installFetch(
  handler: (url: string, init?: RequestInit) => Response | Promise<Response>,
) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : String(input);
    return handler(url, init);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

export function header(init: RequestInit | undefined, name: string): string | null {
  if (!init?.headers) return null;
  const headers = new Headers(init.headers);
  return headers.get(name);
}
