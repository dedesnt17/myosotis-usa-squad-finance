import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AuthProvider, useAuth } from "../lib/auth/AuthContext";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { fakeCsrfToken, installFetch, jsonResponse, makeUser, meBody, setCsrfCookie } from "./helpers";

const AUTH = fakeCsrfToken("authenticated");
const DASHBOARD = {
  status: "ok",
  dashboard: "executive",
  access: "aggregate_read_only",
  widgets: {
    total_cash_on_hand: { status: "ok", value: "0.00", currency: "IDR" },
    total_bank_balance: { status: "ok", value: "0.00", currency: "IDR" },
    total_cash_and_cash_equivalents: { status: "ok", value: "0.00", currency: "IDR" },
    accounts_receivable: { status: "ok", value: "0.00", currency: "IDR" },
    accounts_payable: { status: "ok", value: "0.00", currency: "IDR" },
    pemasukan: { status: "ok", value: "0.00", currency: "IDR" },
    pengeluaran: { status: "ok", value: "0.00", currency: "IDR" },
    cashflow: { status: "ok", value: "0.00", currency: "IDR" },
    pending_approvals: { status: "ok", count: 0, items: [] },
  },
  notes: [],
};

function AuthDisplay() {
  const { status, authMessage } = useAuth();
  return (
    <div>
      <span data-testid="status">{status}</span>
      <span data-testid="auth-message">{authMessage ?? ""}</span>
    </div>
  );
}

function renderDashboard(dashboardHandler: () => Response | Promise<Response>) {
  setCsrfCookie(AUTH);
  installFetch((url) => {
    if (url.includes("/auth/me")) return jsonResponse(meBody(makeUser("owner")));
    if (url.includes("/dashboard/executive")) return dashboardHandler();
    if (url.includes("/finance/transactions/pending-approvals")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/transactions")) return jsonResponse({ status: "ok", items: [] });
    throw new Error(`Unexpected fetch: ${url}`);
  });
  render(
    <AuthProvider>
      <AuthDisplay />
      <DashboardPage />
    </AuthProvider>,
  );
}

describe("dashboard network error handling", () => {
  it("backend unreachable menampilkan pesan network dan retry manual berhasil", async () => {
    let calls = 0;
    let offline = true;
    renderDashboard(() => {
      calls += 1;
      if (offline) throw new Error("ECONNREFUSED internal detail");
      return jsonResponse(DASHBOARD);
    });

    await waitFor(() => expect(screen.getByText("Backend tidak terjangkau")).toBeTruthy());
    expect(screen.getByText(/Tidak dapat terhubung ke server/)).toBeTruthy();
    expect(screen.queryByText(/ECONNREFUSED/)).toBeNull();
    expect(calls).toBe(1);

    offline = false;
    fireEvent.click(screen.getByRole("button", { name: "Coba lagi" }));

    await waitFor(() => expect(screen.getByText("Terhubung (API)")).toBeTruthy());
    expect(calls).toBe(2);
    expect(screen.queryByText("Backend tidak terjangkau")).toBeNull();
  });

  it.each([
    [401, {}, "Sesi Anda berakhir. Silakan login kembali.", "status"],
    [403, {}, "Akses ke dashboard ditolak oleh backend", "error"],
    [429, { "Retry-After": "7" }, "Coba lagi dalam 7 detik", "error"],
    [503, {}, "Server sedang mengalami gangguan", "error"],
  ] as const)("HTTP %i ditampilkan sesuai jenisnya", async (status, headers, expected, target) => {
    let calls = 0;
    renderDashboard(() => {
      calls += 1;
      return jsonResponse({ detail: "internal debug should not leak" }, status, headers);
    });

    if (target === "status") {
      await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("anonymous"));
      expect(screen.getByTestId("auth-message").textContent).toContain(expected);
    } else {
      await waitFor(() => expect(screen.getByText(new RegExp(expected.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")))).toBeTruthy());
      expect(screen.queryByText(/internal debug should not leak/)).toBeNull();
    }
    expect(calls).toBe(1);
    // 401 mengarah ke login, bukan menampilkan retry manual di dashboard.
    if (target !== "status") {
      expect(screen.getByRole("button", { name: "Coba lagi" })).toBeTruthy();
    }
  });
});
