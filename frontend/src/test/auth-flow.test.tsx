import { StrictMode, useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AuthProvider, useAuth } from "../lib/auth/AuthContext";
import { getCsrfPurpose, getCsrfToken } from "../lib/api/csrf";
import { LoginPage } from "../features/auth/LoginPage";
import {
  fakeCsrfToken,
  header,
  installFetch,
  jsonResponse,
  loginBody,
  makeUser,
  meBody,
  setCsrfCookie,
} from "./helpers";

const PRE = fakeCsrfToken("pre_auth");
const AUTH = fakeCsrfToken("authenticated");

function AuthProbe() {
  const { status, user, authMessage, logout } = useAuth();
  const [failure, setFailure] = useState<string | null>(null);
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="role">{user?.role ?? "none"}</span>
      <span data-testid="auth-message">{authMessage ?? ""}</span>
      <span data-testid="failure">{failure ?? ""}</span>
      <button
        onClick={async () => {
          try {
            await logout();
          } catch {
            setFailure("caught");
          }
        }}
      >
        Keluar
      </button>
    </div>
  );
}

function fillLogin() {
  fireEvent.change(screen.getByLabelText("Username"), { target: { value: "phase22_owner" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Pass!12345" } });
  fireEvent.click(screen.getByRole("button", { name: "Masuk" }));
}

describe("auth flow", () => {
  it("anonymous bootstrap mempertahankan CSRF pre-auth dan login mengirim header", async () => {
    const owner = makeUser("owner", "phase22_owner");
    let sessionValid = false;
    const fetchMock = installFetch((url, init) => {
      if (url.includes("/auth/me")) {
        return jsonResponse(
          sessionValid ? meBody(owner) : { detail: "Authentication required." },
          sessionValid ? 200 : 401,
        );
      }
      if (url.includes("/auth/csrf")) {
        setCsrfCookie(PRE);
        return jsonResponse({ status: "ok", csrf_token: PRE, header_name: "X-CSRF-Token" });
      }
      if (url.includes("/auth/login")) {
        setCsrfCookie(AUTH);
        sessionValid = true;
        return jsonResponse(loginBody(owner, AUTH));
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <StrictMode>
        <MemoryRouter>
          <AuthProvider>
            <LoginPage />
          </AuthProvider>
        </MemoryRouter>
      </StrictMode>,
    );

    // /me 401 (bisa dua kali karena StrictMode) tidak boleh menghapus token pre-auth.
    await waitFor(() => expect(getCsrfPurpose()).toBe("pre_auth"));
    expect(getCsrfToken()).toBe(PRE);
    expect(fetchMock.mock.calls.filter(([u]) => String(u).includes("/auth/me")).length).toBeGreaterThanOrEqual(1);

    fillLogin();

    await waitFor(() => expect(sessionValid).toBe(true));
    const loginCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/auth/login"));
    expect(loginCall).toBeTruthy();
    expect(header(loginCall![1], "X-CSRF-Token")).toBe(PRE);
    expect(getCsrfPurpose()).toBe("authenticated");
    expect(screen.queryByText(/Permintaan ditolak/)).toBeNull();
  });

  it("logout setelah reload memakai CSRF authenticated dan mencabut session", async () => {
    setCsrfCookie(AUTH);
    let sessionValid = true;
    let preAuthCsrfCalled = false;
    let sessionCsrfCalled = false;
    const fetchMock = installFetch((url, init) => {
      if (url.includes("/auth/csrf/session")) {
        sessionCsrfCalled = true;
        // Server returns the same authenticated CSRF token bound to session.
        setCsrfCookie(AUTH);
        return jsonResponse({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
      }
      if (url.includes("/auth/me")) {
        return jsonResponse(
          sessionValid ? meBody(makeUser("owner")) : { detail: "Authentication required." },
          sessionValid ? 200 : 401,
        );
      }
      if (url.includes("/auth/csrf")) {
        preAuthCsrfCalled = true;
        setCsrfCookie(PRE);
        return jsonResponse({ status: "ok", csrf_token: PRE, header_name: "X-CSRF-Token" });
      }
      if (url.includes("/auth/logout")) {
        expect(header(init, "X-CSRF-Token")).toBe(AUTH);
        sessionValid = false;
        setCsrfCookie(PRE);
        return jsonResponse({ status: "ok", csrf_token: PRE });
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("authenticated"));
    expect(sessionCsrfCalled).toBe(true);
    expect(preAuthCsrfCalled).toBe(false);
    expect(getCsrfPurpose()).toBe("authenticated");

    fireEvent.click(screen.getByRole("button", { name: "Keluar" }));

    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("anonymous"));
    expect(sessionValid).toBe(false);
    expect(preAuthCsrfCalled).toBe(false);
    expect(getCsrfPurpose()).toBe("pre_auth");
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/auth/logout"))).toBe(true);
  });

  it("logout gagal tidak dilaporkan sukses dan status tetap authenticated", async () => {
    setCsrfCookie(AUTH);
    installFetch((url) => {
      if (url.includes("/auth/csrf/session")) {
        setCsrfCookie(AUTH);
        return jsonResponse({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
      }
      if (url.includes("/auth/me")) return jsonResponse(meBody(makeUser("owner")));
      if (url.includes("/auth/logout")) return jsonResponse({ detail: "CSRF token purpose mismatch." }, 403);
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <AuthProvider>
        <AuthProbe />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("authenticated"));
    fireEvent.click(screen.getByRole("button", { name: "Keluar" }));

    await waitFor(() => expect(screen.getByTestId("failure").textContent).toBe("caught"));
    expect(screen.getByTestId("status").textContent).toBe("authenticated");
    expect(screen.getByTestId("auth-message").textContent).toContain("Sesi masih aktif");
  });

  it("CSRF login invalid menampilkan error dan menyiapkan token baru tanpa auto-retry", async () => {
    const owner = makeUser("owner", "phase22_owner");
    let csrfCalls = 0;
    const fetchMock = installFetch((url) => {
      if (url.includes("/auth/me")) return jsonResponse({ detail: "Authentication required." }, 401);
      if (url.includes("/auth/csrf")) {
        csrfCalls += 1;
        setCsrfCookie(PRE);
        return jsonResponse({ status: "ok", csrf_token: PRE, header_name: "X-CSRF-Token" });
      }
      if (url.includes("/auth/login")) return jsonResponse({ detail: "CSRF token purpose mismatch." }, 403);
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <MemoryRouter>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => expect(csrfCalls).toBe(1));
    fillLogin();

    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("CSRF/Origin"));
    await waitFor(() => expect(csrfCalls).toBe(2));
    expect(fetchMock.mock.calls.filter(([u]) => String(u).includes("/auth/login")).length).toBe(1);
    expect(owner.username).toBe("phase22_owner");
  });
});
