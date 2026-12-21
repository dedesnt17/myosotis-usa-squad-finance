import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "../app/App";
import { AuthProvider } from "../lib/auth/AuthContext";
import {
  fakeCsrfToken,
  installFetch,
  jsonResponse,
  makeUser,
  meBody,
  setCsrfCookie,
} from "./helpers";

const AUTH = fakeCsrfToken("authenticated");
const PRE = fakeCsrfToken("pre_auth");
const DASHBOARD = { status: "ok", dashboard: "executive", access: "aggregate_read_only", widgets: {} };

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="pathname">{location.pathname}</span>;
}

function renderApp(path: string, role: string | null) {
  if (role) setCsrfCookie(AUTH);
  installFetch((url) => {
    if (url.includes("/auth/me")) {
      return role
        ? jsonResponse(meBody(makeUser(role)))
        : jsonResponse({ detail: "Authentication required." }, 401);
    }
    if (url.includes("/auth/csrf")) {
      setCsrfCookie(PRE);
      return jsonResponse({ status: "ok", csrf_token: PRE, header_name: "X-CSRF-Token" });
    }
    if (url.includes("/dashboard/executive")) return jsonResponse(DASHBOARD);
    if (url.includes("/finance/transactions/pending-approvals")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/transactions")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/accounts")) return jsonResponse([]);
    if (url.includes("/finance/journals")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/balances/accounts")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/balances/cashflow-summary")) return jsonResponse({ status: "ok", summary: { cash_on_hand: 0, bank_balance: 0, total_cash_and_cash_equivalents: 0, accounts_receivable: 0, accounts_payable: 0, total_income: 0, total_expense: 0, net_cashflow: 0, currency: "IDR" } });
    throw new Error(`Unexpected fetch: ${url}`);
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
        <LocationProbe />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("RBAC frontend regression", () => {
  it("Owner memiliki tujuh menu navigasi", async () => {
    renderApp("/", "owner");
    await waitFor(() => expect(screen.getByText("Phase22 Test owner")).toBeTruthy());
    expect(document.querySelectorAll("nav a").length).toBe(7);
    await waitFor(() => expect(screen.getByText("Owner (penuh)")).toBeTruthy());
    expect(screen.getByTestId("pathname").textContent).toBe("/");
  });

  it("Management hanya memiliki Executive Dashboard", async () => {
    renderApp("/", "management");
    await waitFor(() => expect(screen.getByText("Phase22 Test management")).toBeTruthy());
    expect(document.querySelectorAll("nav a").length).toBe(1);
    expect(screen.getByText("Mode management (read-only)")).toBeTruthy();
  });

  it("unknown role deny-by-default ke access-denied", async () => {
    renderApp("/", "viewer");
    await waitFor(() => expect(screen.getAllByText(/Akses Ditolak/i).length).toBeGreaterThan(0));
    expect(document.querySelectorAll("nav a").length).toBe(0);
    expect(screen.getByTestId("pathname").textContent).toBe("/access-denied");
  });

  it("Management tidak bisa membuka URL internal langsung", async () => {
    renderApp("/finance", "management");
    await waitFor(() => expect(screen.getByTestId("pathname").textContent).toBe("/access-denied"));
    expect(screen.getAllByText(/Akses Ditolak/i).length).toBeGreaterThan(0);
  });

  it("anonymous langsung ke /finance diarahkan ke login", async () => {
    renderApp("/finance", null);
    await waitFor(() => expect(screen.getByTestId("pathname").textContent).toBe("/login"));
    expect(screen.getByText("Masuk ke workspace")).toBeTruthy();
  });
});
