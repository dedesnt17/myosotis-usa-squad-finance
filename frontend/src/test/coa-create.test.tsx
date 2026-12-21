import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../lib/auth/AuthContext";
import { FinanceCenterPage } from "../features/finance/FinanceCenterPage";
import { AccountFormModal } from "../features/finance/components/AccountFormModal";
import { fakeCsrfToken, header, installFetch, jsonResponse, makeUser, meBody, setCsrfCookie } from "./helpers";

const AUTH = fakeCsrfToken("authenticated");
const ACC_ID = "33333333-3333-4333-8333-333333333333";

function account(overrides: Record<string, unknown> = {}) {
  return {
    id: ACC_ID,
    code: "1001",
    name: "Kas",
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
    ...overrides,
  };
}

function summary() {
  return {
    cash_on_hand: "0.00",
    bank_balance: "0.00",
    total_cash_and_cash_equivalents: "0.00",
    accounts_receivable: "0.00",
    accounts_payable: "0.00",
    total_income: "0.00",
    total_expense: "0.00",
    net_cashflow: "0.00",
    currency: "IDR",
  };
}

function installFinanceBase(role: string, calls: { url: string; init?: RequestInit }[], opts?: {
  accounts?: unknown[];
  postAccount?: (body: Record<string, unknown>) => Response;
}) {
  setCsrfCookie(AUTH);
  let accounts = (opts?.accounts ?? [account()]) as unknown[];
  installFetch((url, init) => {
    calls.push({ url, init });
    if (url.includes("/auth/csrf/session")) return jsonResponse({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
    if (url.includes("/auth/me")) return jsonResponse(meBody(makeUser(role)));
    if (url.includes("/finance/balances/cashflow-summary")) return jsonResponse({ status: "ok", summary: summary() });
    if (url.includes("/finance/balances/accounts")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/transactions/pending-approvals")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/transactions")) return jsonResponse({ status: "ok", items: [] });
    if (url.includes("/finance/journals")) return jsonResponse({ status: "ok", items: [] });
    if (url.endsWith("/finance/accounts") && (!init?.method || init.method === "GET")) return jsonResponse(accounts);
    if (url.endsWith("/finance/accounts") && init?.method === "POST") {
      const body = init.body ? JSON.parse(String(init.body)) as Record<string, unknown> : {};
      if (opts?.postAccount) return opts.postAccount(body);
      const created = account({ id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", code: body.code, name: body.name, account_type: body.account_type, account_subtype: body.account_subtype ?? null, normal_balance: body.normal_balance, is_active: body.is_active ?? true });
      accounts = [...accounts, created];
      return jsonResponse(created, 201);
    }
    return jsonResponse({ status: "ok", items: [] });
  });
}

function bodyOf(init?: RequestInit): Record<string, unknown> {
  if (!init?.body) return {};
  try { return JSON.parse(String(init.body)) as Record<string, unknown>; } catch { return {}; }
}

describe("COA create (frontend)", () => {
  it("renders required fields for create COA", () => {
    render(<AccountFormModal busy={false} onClose={vi.fn()} onSubmit={vi.fn(async () => {})} />);
    expect(screen.getByRole("dialog", { name: "Tambah akun COA" })).toBeTruthy();
    expect(screen.getByLabelText("Kode akun *")).toBeTruthy();
    expect(screen.getByLabelText("Nama akun *")).toBeTruthy();
    expect(screen.getByLabelText("Account type *")).toBeTruthy();
    expect(screen.getByLabelText("Account subtype (opsional)")).toBeTruthy();
    expect(screen.getByLabelText("Normal balance (otomatis)")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Simpan Akun" })).toBeTruthy();
  });

  it("subtype options follow selected account type and reset on type change", async () => {
    render(<AccountFormModal busy={false} onClose={vi.fn()} onSubmit={vi.fn(async () => {})} />);

    const typeSelect = screen.getByLabelText("Account type *") as HTMLSelectElement;
    const subtypeSelect = screen.getByLabelText("Account subtype (opsional)") as HTMLSelectElement;

    // before type selected
    expect(within(subtypeSelect).getByRole("option", { name: "Pilih account type dulu" })).toBeTruthy();

    fireEvent.change(typeSelect, { target: { value: "asset" } });
    expect(within(subtypeSelect).getByRole("option", { name: "Cash" })).toBeTruthy();
    expect(within(subtypeSelect).getByRole("option", { name: "Bank" })).toBeTruthy();
    expect(within(subtypeSelect).queryByRole("option", { name: "Player Salary" })).toBeNull();

    fireEvent.change(subtypeSelect, { target: { value: "cash" } });
    expect(subtypeSelect.value).toBe("cash");

    // change type -> subtype resets and options change
    fireEvent.change(typeSelect, { target: { value: "expense" } });
    expect(subtypeSelect.value).toBe("");
    expect(within(subtypeSelect).getByRole("option", { name: "Player Salary" })).toBeTruthy();
    expect(within(subtypeSelect).queryByRole("option", { name: "Cash" })).toBeNull();
  });

  it("normal balance is computed from account type and read-only", () => {
    render(<AccountFormModal busy={false} onClose={vi.fn()} onSubmit={vi.fn(async () => {})} />);
    const typeSelect = screen.getByLabelText("Account type *");
    const normal = screen.getByLabelText("Normal balance (otomatis)") as HTMLInputElement;

    expect(normal.readOnly).toBe(true);
    expect(normal.value).toBe("-");

    fireEvent.change(typeSelect, { target: { value: "asset" } });
    expect(normal.value).toBe("debit");
    fireEvent.change(typeSelect, { target: { value: "expense" } });
    expect(normal.value).toBe("debit");
    fireEvent.change(typeSelect, { target: { value: "liability" } });
    expect(normal.value).toBe("credit");
    fireEvent.change(typeSelect, { target: { value: "equity" } });
    expect(normal.value).toBe("credit");
    fireEvent.change(typeSelect, { target: { value: "income" } });
    expect(normal.value).toBe("credit");
  });

  it("submit sends payload matching API contract", async () => {
    const onSubmit = vi.fn(async () => {});
    render(<AccountFormModal busy={false} onClose={vi.fn()} onSubmit={onSubmit} />);

    fireEvent.change(screen.getByLabelText("Kode akun *"), { target: { value: " 1102 " } });
    fireEvent.change(screen.getByLabelText("Nama akun *"), { target: { value: " Bank Operasional " } });
    fireEvent.change(screen.getByLabelText("Account type *"), { target: { value: "asset" } });
    fireEvent.change(screen.getByLabelText("Account subtype (opsional)"), { target: { value: "bank" } });
    fireEvent.change(screen.getByLabelText("Cashflow category (opsional)"), { target: { value: "operating" } });
    fireEvent.change(screen.getByLabelText("Kategori (opsional)"), { target: { value: "Kas & Bank" } });
    fireEvent.change(screen.getByLabelText("Deskripsi (opsional)"), { target: { value: "Rekening operasional" } });

    fireEvent.click(screen.getByRole("button", { name: "Simpan Akun" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit).toHaveBeenCalledWith({
      code: "1102",
      name: "Bank Operasional",
      account_type: "asset",
      is_active: true,
      normal_balance: "debit",
      category: "Kas & Bank",
      description: "Rekening operasional",
      account_subtype: "bank",
      cashflow_category: "operating",
    });
  });

  it("create success closes modal and triggers COA refresh", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installFinanceBase("owner", calls);

    render(<AuthProvider><FinanceCenterPage /></AuthProvider>);

    fireEvent.click(await screen.findByRole("tab", { name: "Chart of Accounts" }));
    await screen.findByText("1001");

    fireEvent.click(screen.getByRole("button", { name: "Tambah Akun" }));
    const dialog = await screen.findByRole("dialog", { name: "Tambah akun COA" });

    fireEvent.change(within(dialog).getByLabelText("Kode akun *"), { target: { value: "2001" } });
    fireEvent.change(within(dialog).getByLabelText("Nama akun *"), { target: { value: "Utang Usaha" } });
    fireEvent.change(within(dialog).getByLabelText("Account type *"), { target: { value: "liability" } });

    const getAccountsBefore = calls.filter((c) => c.url.endsWith("/finance/accounts") && (!c.init?.method || c.init.method === "GET")).length;
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Akun" }));

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Tambah akun COA" })).toBeNull());
    await screen.findByText(/berhasil dibuat/);
    await screen.findByText("2001"); // refreshed list shows created account

    const post = calls.find((c) => c.url.endsWith("/finance/accounts") && c.init?.method === "POST");
    expect(post).toBeTruthy();
    expect(header(post?.init, "X-CSRF-Token")).toBe(AUTH);
    expect(bodyOf(post?.init)).toMatchObject({ code: "2001", name: "Utang Usaha", account_type: "liability", normal_balance: "credit" });

    const getAccountsAfter = calls.filter((c) => c.url.endsWith("/finance/accounts") && (!c.init?.method || c.init.method === "GET")).length;
    expect(getAccountsAfter).toBeGreaterThan(getAccountsBefore);
  });

  it("duplicate code (409) shows safe error in modal", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installFinanceBase("owner", calls, {
      postAccount: () => jsonResponse({ detail: "Account code already exists" }, 409),
    });

    render(<AuthProvider><FinanceCenterPage /></AuthProvider>);
    fireEvent.click(await screen.findByRole("tab", { name: "Chart of Accounts" }));
    await screen.findByText("1001");
    fireEvent.click(screen.getByRole("button", { name: "Tambah Akun" }));
    const dialog = await screen.findByRole("dialog", { name: "Tambah akun COA" });

    fireEvent.change(within(dialog).getByLabelText("Kode akun *"), { target: { value: "1001" } });
    fireEvent.change(within(dialog).getByLabelText("Nama akun *"), { target: { value: "Duplikat" } });
    fireEvent.change(within(dialog).getByLabelText("Account type *"), { target: { value: "asset" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Akun" }));

    await waitFor(() => expect(within(dialog).getByText("Account code already exists")).toBeTruthy());
    expect(screen.getByRole("dialog", { name: "Tambah akun COA" })).toBeTruthy(); // modal stays open
  });

  it("validation error (422) shows safe error in modal", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installFinanceBase("owner", calls, {
      postAccount: () => jsonResponse({ detail: "account_subtype does not match account_type" }, 422),
    });

    render(<AuthProvider><FinanceCenterPage /></AuthProvider>);
    fireEvent.click(await screen.findByRole("tab", { name: "Chart of Accounts" }));
    await screen.findByText("1001");
    fireEvent.click(screen.getByRole("button", { name: "Tambah Akun" }));
    const dialog = await screen.findByRole("dialog", { name: "Tambah akun COA" });

    fireEvent.change(within(dialog).getByLabelText("Kode akun *"), { target: { value: "1103" } });
    fireEvent.change(within(dialog).getByLabelText("Nama akun *"), { target: { value: "Bad subtype" } });
    fireEvent.change(within(dialog).getByLabelText("Account type *"), { target: { value: "asset" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Akun" }));

    await waitFor(() => expect(within(dialog).getByText("account_subtype does not match account_type")).toBeTruthy());
    expect(screen.getByRole("dialog", { name: "Tambah akun COA" })).toBeTruthy();
  });

  it("non-owner does not get add account button/modal entry point", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    installFinanceBase("management", calls);

    render(<AuthProvider><FinanceCenterPage /></AuthProvider>);
    fireEvent.click(await screen.findByRole("tab", { name: "Chart of Accounts" }));
    await screen.findByText("1001");

    expect(screen.queryByRole("button", { name: "Tambah Akun" })).toBeNull();
    expect(screen.queryByRole("dialog", { name: "Tambah akun COA" })).toBeNull();
  });
});
