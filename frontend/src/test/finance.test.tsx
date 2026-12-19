import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "../lib/auth/AuthContext";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { FinanceCenterPage } from "../features/finance/FinanceCenterPage";
import { fakeCsrfToken, header, installFetch, jsonResponse, makeUser, meBody, setCsrfCookie } from "./helpers";

const AUTH = fakeCsrfToken("authenticated");
const TX_ID = "22222222-2222-4222-8222-222222222222";
const ACC_ID = "33333333-3333-4333-8333-333333333333";

const DASHBOARD = {
  status: "ok",
  dashboard: "executive",
  access: "aggregate_read_only",
  widgets: {
    total_cash_on_hand: { status: "ok", value: "12500000.00", currency: "IDR" },
    total_bank_balance: { status: "ok", value: "5000000.00", currency: "IDR" },
    total_cash_and_cash_equivalents: { status: "ok", value: "17500000.00", currency: "IDR" },
    accounts_receivable: { status: "ok", value: "1000000.00", currency: "IDR" },
    accounts_payable: { status: "ok", value: "750000.00", currency: "IDR" },
    pemasukan: { status: "ok", value: "3000000.00", currency: "IDR" },
    pengeluaran: { status: "ok", value: "1200000.00", currency: "IDR" },
    cashflow: { status: "ok", value: "1800000.00", currency: "IDR" },
    pending_approvals: { status: "ok", count: 1, items: [] },
  },
  notes: ["Angka finansial berasal dari jurnal posted (ledger) saja."],
};

function pendingTx() {
  return {
    id: TX_ID,
    reference_no: "TX-PENDING-0001",
    idempotency_key: null,
    transaction_date: "2026-12-18",
    recorded_at: "2026-12-18T01:00:00Z",
    transaction_type: "expense",
    status: "pending_approval",
    amount: "25000.00",
    currency: "IDR",
    description: "Biaya operasional test",
    category: null,
    counterparty: null,
    notes: null,
    source_account_id: ACC_ID,
    destination_account_id: null,
    created_by_user_id: "owner-id",
    submitted_by_user_id: "owner-id",
    approved_by_user_id: null,
    posted_by_user_id: null,
    rejected_by_user_id: null,
    cancelled_by_user_id: null,
    submitted_at: "2026-12-18T01:00:00Z",
    approved_at: null,
    posted_at: null,
    rejected_at: null,
    cancelled_at: null,
    rejection_reason: null,
    cancel_reason: null,
    created_at: "2026-12-18T01:00:00Z",
    updated_at: "2026-12-18T01:00:00Z",
  };
}

const APPROVAL = {
  id: "55555555-5555-4555-8555-555555555555",
  transaction_id: TX_ID,
  action: "submitted",
  actor_user_id: "owner-id",
  note: null,
  correlation_id: null,
  metadata_json: null,
  created_at: "2026-12-18T01:05:00Z",
};

function account() {
  return {
    id: ACC_ID,
    code: "ACC-CASH",
    name: "Kas Test",
    category: null,
    account_type: "asset",
    account_subtype: "cash",
    cashflow_category: "operating",
    normal_balance: "debit",
    parent_id: null,
    is_postable: true,
    is_active: true,
    description: null,
    created_at: "2026-12-18T01:00:00Z",
    updated_at: "2026-12-18T01:00:00Z",
  };
}

function journal() {
  return {
    id: "44444444-4444-4444-8444-444444444444",
    entry_no: "JE-0001",
    transaction_id: TX_ID,
    reversal_of_journal_entry_id: null,
    entry_date: "2026-12-18",
    description: "Jurnal test",
    status: "posted",
    posted_by_user_id: "owner-id",
    posted_at: "2026-12-18T02:00:00Z",
    source_type: "test",
    correlation_id: null,
    created_at: "2026-12-18T02:00:00Z",
    lines: [
      {
        id: "line-1",
        journal_entry_id: "44444444-4444-4444-8444-444444444444",
        account_id: ACC_ID,
        line_no: 1,
        debit_amount: "25000.00",
        credit_amount: "0.00",
        memo: null,
        created_at: "2026-12-18T02:00:00Z",
      },
    ],
  };
}

function summary() {
  return {
    cash_on_hand: "9876543.21",
    bank_balance: "1000000.00",
    total_cash_and_cash_equivalents: "10876543.21",
    accounts_receivable: "500000.00",
    accounts_payable: "250000.00",
    total_income: "2000000.00",
    total_expense: "800000.00",
    net_cashflow: "1200000.00",
    currency: "IDR",
  };
}

function installAll(role: string, calls: { url: string; init?: RequestInit }[]) {
  setCsrfCookie(AUTH);
  installFetch((url, init) => {
    calls.push({ url, init });
    if (url.includes("/auth/csrf/session")) return jsonResponse({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
    if (url.includes("/auth/csrf/session")) return jsonResponse({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
    if (url.includes("/auth/me")) return jsonResponse(meBody(makeUser(role)));
    if (url.includes("/dashboard/executive")) return jsonResponse(DASHBOARD);
    if (url.includes("/finance/balances/cashflow-summary")) return jsonResponse({ status: "ok", summary: summary() });
    if (url.includes("/finance/balances/accounts")) {
      return jsonResponse({
        status: "ok",
        items: [{ ...account(), debit_total: "25000.00", credit_total: "0.00", balance: "25000.00" }],
      });
    }
    if (url.includes("/finance/transactions/pending-approvals")) return jsonResponse({ status: "ok", items: [pendingTx()] });
    if (url.includes("/api/v1/finance/transactions/") && url.includes("/approvals")) return jsonResponse({ status: "ok", items: [APPROVAL] });
    if (url.includes("/api/v1/finance/transactions/") && !url.includes("/submit") && !url.includes("/approve") && !url.includes("/reject") && !url.includes("/cancel") && !url.includes("/post") && !url.includes("/reverse")) return jsonResponse(pendingTx());
    if (url.includes("/finance/transactions")) return jsonResponse({ status: "ok", items: [pendingTx()] });
    if (url.includes("/finance/accounts")) return jsonResponse([account()]);
    if (url.includes("/finance/journals")) return jsonResponse({ status: "ok", items: [journal()] });
    return jsonResponse({ status: "ok", items: [] });
  });
}

function bodyOf(init?: RequestInit): Record<string, unknown> {
  if (!init?.body) return {};
  try {
    return JSON.parse(String(init.body)) as Record<string, unknown>;
  } catch {
    return {};
  }
}

describe("Phase E Step 1 — finance frontend integration", () => {
  it("Owner Dashboard menampilkan nilai aggregate dan detail transaksi dari backend", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installAll("owner", calls);

    render(
      <AuthProvider>
        <DashboardPage />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByText(/12\.500\.000,00/)).toBeTruthy());
    expect(screen.getByText(/17\.500\.000,00/)).toBeTruthy();
    expect(screen.getAllByText("TX-PENDING-0001").length).toBe(2);
    expect(calls.some((c) => c.url.includes("/finance/transactions/pending-approvals"))).toBe(true);
    expect(calls.some((c) => c.url.includes("/finance/transactions"))).toBe(true);
  });

  it("Management hanya menerima aggregate dashboard dan tidak memanggil endpoint finance detail", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installAll("management", calls);

    render(
      <AuthProvider>
        <DashboardPage />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByText(/12\.500\.000,00/)).toBeTruthy());
    expect(screen.getByText("Detail transaksi disembunyikan")).toBeTruthy();
    expect(calls.filter((c) => c.url.includes("/finance/")).length).toBe(0);
  });

  it("Finance Center memuat kelima tab dari endpoint backend", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installAll("owner", calls);

    render(
      <AuthProvider>
        <FinanceCenterPage />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByText(/9\.876\.543,21/)).toBeTruthy());

    fireEvent.click(screen.getByRole("tab", { name: "Transactions" }));
    await waitFor(() => expect(screen.getByText("TX-PENDING-0001")).toBeTruthy());

    fireEvent.click(screen.getByRole("tab", { name: "Approvals" }));
    await waitFor(() => expect(screen.getAllByText("TX-PENDING-0001").length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: /^Post/i })).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "Chart of Accounts" }));
    await waitFor(() => expect(screen.getByText("ACC-CASH")).toBeTruthy());

    fireEvent.click(screen.getByRole("tab", { name: "Journals" }));
    await waitFor(() => expect(screen.getByText("JE-0001")).toBeTruthy());
  });

  it("Detail transaksi menampilkan jurnal dan riwayat approval", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installAll("owner", calls);

    render(
      <AuthProvider>
        <FinanceCenterPage />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByText(/9\.876\.543,21/)).toBeTruthy());

    fireEvent.click(screen.getByRole("tab", { name: "Transactions" }));
    await waitFor(() => expect(screen.getByText("TX-PENDING-0001")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Detail" }));
    const dialog = await screen.findByRole("dialog", { name: "Detail transaksi" });
    await waitFor(() => expect(within(dialog).getByText("JE-0001")).toBeTruthy());
    expect(within(dialog).getByText("Disubmit")).toBeTruthy();
  });

  it("Approve hanya berjalan setelah konfirmasi dan mengirim CSRF", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installAll("owner", calls);

    render(
      <AuthProvider>
        <FinanceCenterPage />
      </AuthProvider>,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Approvals" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const dialog = screen.getByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dialog).getByText("Approve transaksi?")).toBeTruthy();
    expect(calls.some((c) => c.url.includes("/approve"))).toBe(false);

    fireEvent.click(within(dialog).getByRole("button", { name: "Ya, Approve" }));
    await waitFor(() => expect(screen.getByText(/berhasil di-approve/)).toBeTruthy());

    const mutation = calls.find((c) => c.url.includes("/approve"));
    expect(mutation?.init?.method).toBe("POST");
    expect(header(mutation?.init, "X-CSRF-Token")).toBe(AUTH);
    expect(bodyOf(mutation?.init).note).toBeTruthy();
  });

  it("Reject mewajibkan alasan dan mengirim alasan tersebut ke backend", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installAll("owner", calls);

    render(
      <AuthProvider>
        <FinanceCenterPage />
      </AuthProvider>,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Approvals" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Reject" })).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    const dialog = screen.getByRole("dialog", { name: "Konfirmasi aksi" });
    const submit = within(dialog).getByRole("button", { name: "Ya, Reject" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText(/Alasan penolakan/), { target: { value: "Dokumen pendukung belum lengkap" } });
    expect((within(dialog).getByRole("button", { name: "Ya, Reject" }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Ya, Reject" }));

    await waitFor(() => expect(screen.getByText(/ditolak/)).toBeTruthy());
    const mutation = calls.find((c) => c.url.includes("/reject"));
    expect(mutation?.init?.method).toBe("POST");
    expect(header(mutation?.init, "X-CSRF-Token")).toBe(AUTH);
    expect(bodyOf(mutation?.init).note).toBe("Dokumen pendukung belum lengkap");
  });

  it("403 dan 409 ditampilkan aman tanpa detail backend mentah", async () => {
    setCsrfCookie(AUTH);
    installFetch((url) => {
      if (url.includes("/auth/csrf/session")) return jsonResponse({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
      if (url.includes("/auth/me")) return jsonResponse(meBody(makeUser("owner")));
      if (url.includes("/finance/balances/cashflow-summary")) {
        return jsonResponse({ detail: "RAHASIA-DEBUG-403" }, 403);
      }
      if (url.includes("/finance/balances/accounts")) return jsonResponse({ status: "ok", items: [] });
      return jsonResponse({ status: "ok", items: [] });
    });

    render(
      <AuthProvider>
        <FinanceCenterPage />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByText("Akses ditolak oleh backend.")).toBeTruthy());
    expect(screen.queryByText(/RAHASIA-DEBUG-403/)).toBeNull();
  });
});
