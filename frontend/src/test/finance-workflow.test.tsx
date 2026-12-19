import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "../lib/auth/AuthContext";
import { FinanceCenterPage } from "../features/finance/FinanceCenterPage";
import { fakeCsrfToken, header, installFetch, jsonResponse, makeUser, setCsrfCookie } from "./helpers";

const AUTH = fakeCsrfToken("authenticated");
const USER_ID = "owner-id";
const T0 = "2026-12-18T01:00:00Z";

// ---------- fixtures ----------

function acc(id: string, code: string, name: string, type: string, subtype: string | null, normal: "debit" | "credit") {
  return {
    id, code, name, category: null, account_type: type, account_subtype: subtype,
    cashflow_category: "operating", normal_balance: normal, parent_id: null,
    is_postable: true, is_active: true, description: null,
    created_at: T0, updated_at: T0,
  };
}

const accCash = acc("acc-cash-1", "ACC-CASH", "Kas", "asset", "cash", "debit");
const accBank = acc("acc-bank-1", "ACC-BANK", "Bank", "asset", "bank", "debit");
const accExpense = acc("acc-exp-1", "ACC-EXP", "Operasi", "expense", "other_expense", "credit");
const accIncome = acc("acc-inc-1", "ACC-INC", "Pendapatan", "income", "other_income", "credit");

function makeTx(over: Record<string, unknown> = {}): any {
  return {
    id: `tx-${Math.random().toString(36).slice(2, 10)}`,
    reference_no: `TX-${Math.random().toString(36).slice(2, 8).toUpperCase()}`,
    idempotency_key: null,
    transaction_date: "2026-12-18",
    recorded_at: T0,
    transaction_type: "expense",
    status: "draft",
    amount: "5000.00",
    currency: "IDR",
    description: "Biaya operasional",
    category: null,
    counterparty: null,
    notes: null,
    source_account_id: "acc-exp-1",
    destination_account_id: "acc-cash-1",
    created_by_user_id: USER_ID,
    submitted_by_user_id: null,
    approved_by_user_id: null,
    posted_by_user_id: null,
    rejected_by_user_id: null,
    cancelled_by_user_id: null,
    submitted_at: null,
    approved_at: null,
    posted_at: null,
    rejected_at: null,
    cancelled_at: null,
    rejection_reason: null,
    cancel_reason: null,
    created_at: T0,
    updated_at: T0,
    ...over,
  };
}

function summaryFixture() {
  return {
    cash_on_hand: "0.00", bank_balance: "0.00", total_cash_and_cash_equivalents: "0.00",
    accounts_receivable: "0.00", accounts_payable: "0.00", total_income: "0.00",
    total_expense: "0.00", net_cashflow: "0.00", currency: "IDR",
  };
}

// ---------- mock backend ----------

type Call = { url: string; init?: RequestInit; status?: number };

function bodyOf(init?: RequestInit) {
  if (!init?.body) return {};
  try { return JSON.parse(String(init.body)); } catch { return {}; }
}

function createWorkflowMock(role: "owner" | "management") {
  const calls: Call[] = [];
  const store = {
    accounts: [accCash, accBank, accExpense, accIncome],
    txs: [] as any[],
    approvals: [] as any[],
    journals: [] as any[],
  };
  let seq = 0;
  const nid = (p: string) => `${p}-${++seq}`;
  const nowIso = () => new Date().toISOString();

  function send(body: unknown, status = 200) {
    return jsonResponse(body, status);
  }
  function fail(status: number, detail: string) {
    return send({ detail }, status);
  }

  const accountById = (id: string) => store.accounts.find((a) => a.id === id);
  const txById = (id: string) => store.txs.find((t) => t.id === id);

  const isCashBank = (a: any) => a && a.account_type === "asset" && (a.account_subtype === "cash" || a.account_subtype === "bank");
  const isIncome = (a: any) => a && a.account_type === "income";
  const isExpense = (a: any) => a && a.account_type === "expense";
  const isAsset = (a: any) => a && a.account_type === "asset";
  const isEquity = (a: any) => a && a.account_type === "equity";

  function validateDraft(p: any): string | null {
    if (!p || !["income", "expense", "transfer", "opening_balance", "adjustment"].includes(p.transaction_type)) return "Invalid transaction type.";
    const amt = Number(String(p.amount));
    if (!Number.isFinite(amt) || amt <= 0) return "Amount must be greater than zero.";
    if (!p.description || !String(p.description).trim()) return "Description must not be blank.";
    if (!p.source_account_id || !p.destination_account_id) return "Source and destination accounts are required.";
    if (p.source_account_id === p.destination_account_id) return "source and destination must differ.";
    const s = accountById(p.source_account_id);
    const d = accountById(p.destination_account_id);
    if (!s || !d) return "Account not found.";
    const t = p.transaction_type;
    if (t === "income" && !(isCashBank(s) && isIncome(d))) return "Invalid accounts for transaction type.";
    if (t === "expense" && !(isExpense(s) && isCashBank(d))) return "Invalid accounts for transaction type.";
    if (t === "transfer" && !(isCashBank(s) && isCashBank(d))) return "Invalid accounts for transaction type.";
    if (t === "opening_balance" && !(isAsset(s) && isEquity(d))) return "Invalid accounts for transaction type.";
    if (!s.is_postable || !d.is_postable) return "Accounts must be postable.";
    return null;
  }

  function addApproval(txId: string, action: string, note: string | null) {
    store.approvals.push({
      id: nid("appr"), transaction_id: txId, action, actor_user_id: USER_ID,
      note, correlation_id: null, metadata_json: null, created_at: nowIso(),
    });
  }

  function postJournalForTx(tx: any) {
    const s = accountById(tx.source_account_id);
    const d = accountById(tx.destination_account_id);
    const srcDebit = s ? s.normal_balance === "debit" : false;
    const dstDebit = d ? d.normal_balance === "debit" : false;
    const entryId = nid("je");
    const lines = [
      { id: nid("line"), journal_entry_id: entryId, account_id: tx.source_account_id, line_no: 1, debit_amount: srcDebit ? tx.amount : "0.00", credit_amount: srcDebit ? "0.00" : tx.amount, memo: null, created_at: nowIso() },
      { id: nid("line"), journal_entry_id: entryId, account_id: tx.destination_account_id, line_no: 2, debit_amount: dstDebit ? tx.amount : "0.00", credit_amount: dstDebit ? "0.00" : tx.amount, memo: null, created_at: nowIso() },
    ];
    const entry = {
      id: entryId, entry_no: nid("JE"), transaction_id: tx.id,
      reversal_of_journal_entry_id: null, entry_date: tx.transaction_date,
      description: tx.description, status: "posted", posted_by_user_id: USER_ID,
      posted_at: nowIso(), source_type: "transaction", correlation_id: null,
      created_at: nowIso(), lines,
    };
    store.journals.push(entry);
    return entry;
  }

  function readBody(init?: RequestInit) {
    if (!init?.body) return {};
    try { return JSON.parse(String(init.body)); } catch { return {}; }
  }

  function createDraft(init?: RequestInit) {
    const body = readBody(init);
    const problem = validateDraft(body);
    if (problem) return fail(422, problem);
    if (body.idempotency_key && store.txs.some((t) => t.idempotency_key === body.idempotency_key)) {
      return fail(409, "Transaction idempotency conflict.");
    }
    const tx = makeTx({
      ...body,
      status: "draft",
      id: nid("tx"),
      reference_no: body.reference_no || `TX-${String(store.txs.length + 1).padStart(4, "0")}`,
      idempotency_key: body.idempotency_key ?? null,
    });
    store.txs.push(tx);
    return send(tx, 201);
  }

  function updateDraft(id: string, init?: RequestInit) {
    const tx = txById(id);
    if (!tx) return fail(404, "Transaction not found.");
    if (tx.status !== "draft") return fail(409, "Only draft transactions can be updated.");
    const body = readBody(init);
    if (body.amount !== undefined) {
      const amt = Number(String(body.amount));
      if (!Number.isFinite(amt) || amt <= 0) return fail(422, "Amount must be greater than zero.");
      tx.amount = String(body.amount);
    }
    if (body.description !== undefined) {
      if (!String(body.description).trim()) return fail(422, "Description must not be blank.");
      tx.description = String(body.description).trim();
    }
    if (body.source_account_id || body.destination_account_id) {
      if (body.source_account_id && body.destination_account_id && body.source_account_id === body.destination_account_id) {
        return fail(422, "source and destination must differ.");
      }
      if (body.source_account_id) {
        if (!accountById(body.source_account_id)) return fail(422, "Account not found.");
        tx.source_account_id = body.source_account_id;
      }
      if (body.destination_account_id) {
        if (!accountById(body.destination_account_id)) return fail(422, "Account not found.");
        tx.destination_account_id = body.destination_account_id;
      }
    }
    tx.updated_at = nowIso();
    return send(tx);
  }

  function action(id: string, actionName: string, init?: RequestInit) {
    const tx = txById(id);
    if (!tx) return fail(404, "Transaction not found.");
    const body = readBody(init);
    if (actionName === "submit") {
      if (tx.status !== "draft") return fail(409, "Only draft transactions can be submitted.");
      tx.status = "pending_approval";
      tx.submitted_at = nowIso();
      tx.submitted_by_user_id = USER_ID;
      tx.updated_at = nowIso();
      addApproval(tx.id, "submitted", body.note ?? null);
      // delay the response so a duplicate submission can happen before refresh
      return (async () => {
        await new Promise((r) => setTimeout(r, 25));
        return send(tx);
      })();
    }
    if (actionName === "approve") {
      if (tx.status !== "pending_approval") return fail(409, "Only pending transactions can be approved.");
      tx.status = "approved";
      tx.approved_at = nowIso();
      tx.approved_by_user_id = USER_ID;
      tx.updated_at = nowIso();
      addApproval(tx.id, "approved", body.note ?? null);
      return send(tx);
    }
    if (actionName === "reject") {
      if (tx.status !== "pending_approval") return fail(409, "Only pending transactions can be rejected.");
      if (!body.note || !String(body.note).trim()) return fail(422, "Rejection note is required.");
      tx.status = "rejected";
      tx.rejected_at = nowIso();
      tx.rejection_reason = String(body.note).trim();
      tx.updated_at = nowIso();
      addApproval(tx.id, "rejected", body.note);
      return send(tx);
    }
    if (actionName === "cancel") {
      if (!["draft", "pending_approval", "approved"].includes(tx.status)) return fail(409, "Only non-posted transactions can be cancelled.");
      tx.status = "cancelled";
      tx.cancelled_at = nowIso();
      tx.cancel_reason = body.note ?? null;
      tx.updated_at = nowIso();
      addApproval(tx.id, "cancelled", body.note ?? null);
      return send(tx);
    }
    if (actionName === "post") {
      if (tx.status !== "approved") return fail(409, "Only approved transactions can be posted.");
      tx.status = "posted";
      tx.posted_at = nowIso();
      tx.posted_by_user_id = USER_ID;
      tx.updated_at = nowIso();
      postJournalForTx(tx);
      return send(tx);
    }
    if (actionName === "reverse") {
      if (tx.status !== "posted") return fail(409, "Only posted transactions can be reversed.");
      if (!body.note || !String(body.note).trim()) return fail(422, "Reversal note is required.");
      if (String(body.note).trim().length > 500) return fail(422, "Reversal note too long.");
      const original = store.journals.find((j) => j.transaction_id === tx.id);
      if (!original) return fail(409, "Posted transaction has no journal entry.");
      if (store.journals.some((j) => j.reversal_of_journal_entry_id === original.id)) {
        return fail(409, "Transaction journal has already been reversed.");
      }
      const reversalId = nid("je");
      const reversal = {
        id: reversalId,
        entry_no: nid("JE"),
        transaction_id: null,
        reversal_of_journal_entry_id: original.id,
        entry_date: tx.transaction_date,
        description: `Reversal of ${original.entry_no} (${tx.reference_no}): ${String(body.note).trim()}`,
        status: "posted",
        posted_by_user_id: USER_ID,
        posted_at: nowIso(),
        source_type: "transaction_reversal",
        correlation_id: null,
        created_at: nowIso(),
        lines: original.lines.map((l: any, i: number) => ({
          ...l,
          id: nid("line"),
          journal_entry_id: reversalId,
          debit_amount: l.credit_amount,
          credit_amount: l.debit_amount,
          memo: l.memo ? `Reversal: ${l.memo}` : "Reversal",
          line_no: i + 1,
        })),
      };
      store.journals.push(reversal);
      addApproval(tx.id, "reversed", body.note);
      tx.updated_at = nowIso();
      return send(reversal);
    }
    return fail(404, "Unknown action");
  }

  function route(url: string, init?: RequestInit): Response | Promise<Response> {
    const method = (init?.method ?? "GET").toUpperCase();
    if (url.includes("/auth/csrf/session")) {
      return send({ status: "ok", csrf_token: AUTH, header_name: "X-CSRF-Token" });
    }
    if (url.includes("/auth/me")) {
      return send({ status: "ok", user: makeUser(role), session_expires_at: "2099-01-01T00:00:00Z" });
    }
    if (role === "management") {
      return fail(403, "Akses ditolak oleh backend.");
    }
    if (url.includes("/finance/balances/cashflow-summary")) {
      return send({ status: "ok", summary: summaryFixture() });
    }
    if (url.includes("/finance/balances/accounts")) {
      return send({ status: "ok", items: [] });
    }
    if (url.includes("/finance/accounts")) {
      return send({ status: "ok", items: store.accounts });
    }
    if (url.includes("/finance/transactions/pending-approvals")) {
      return send({ status: "ok", items: store.txs.filter((t) => t.status === "pending_approval") });
    }
    if (method === "POST" && url.includes("/api/v1/finance/transactions/drafts")) {
      return createDraft(init);
    }
    let m = url.match(/\/api\/v1\/finance\/transactions\/([^/]+)(\/approvals)?$/);
    if (m) {
      const tx = txById(m[1]);
      if (!tx) return fail(404, "Transaction not found.");
      if (m[2]) return send({ status: "ok", items: store.approvals.filter((a) => a.transaction_id === tx.id) });
      return send(tx);
    }
    m = url.match(/\/api\/v1\/finance\/transactions\/([^/]+)\/(submit|approve|reject|cancel|post|reverse)$/);
    if (m) return action(m[1], m[2], init);
    m = url.match(/\/api\/v1\/finance\/transactions\/([^/]+)$/);
    if (m && method === "PATCH") {
      return updateDraft(m[1], init);
    }
    if (url.includes("/api/v1/finance/transactions")) {
      return send({ status: "ok", items: store.txs });
    }
    if (url.includes("/api/v1/finance/journals")) {
      return send({ status: "ok", items: store.journals });
    }
    return fail(404, "Unknown endpoint");
  }

  const handler = (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return Promise.resolve(route(url, init)).then((res) => {
      const call = calls[calls.length - 1];
      call.status = res.status;
      return res;
    });
  };

  installFetch(handler);
  setCsrfCookie(AUTH);
  return { calls, store };
}

async function renderFinance(role: "owner" | "management") {
  const mock = createWorkflowMock(role);
  render(
    <AuthProvider>
      <FinanceCenterPage />
    </AuthProvider>,
  );
  await screen.findByRole("tab", { name: "Transactions" });
  return mock;
}

function goTransactionsTab() {
  fireEvent.click(screen.getByRole("tab", { name: "Transactions" }));
}

function findCall(mock: any, predicate: (c: Call) => boolean) {
  return mock.calls.find(predicate);
}

// ---------- tests ----------

describe("Phase E Step 2 — workflow finance (owner)", () => {
  it("Membuat draft melalui form (Buat Draft) mengirim POST /transactions/drafts dengan CSRF", async () => {
    const mock = await renderFinance("owner");
    goTransactionsTab();
    fireEvent.click(await screen.findByRole("button", { name: "Buat Draft" }));
    const dialog = await screen.findByRole("dialog", { name: "Form draft transaksi" });
    fireEvent.change(within(dialog).getByLabelText(/Jenis transaksi/), { target: { value: "expense" } });
    fireEvent.change(within(dialog).getByLabelText(/Tanggal transaksi/), { target: { value: "2026-12-18" } });
    fireEvent.change(within(dialog).getByLabelText(/Nominal/), { target: { value: "5000" } });
    fireEvent.change(within(dialog).getByLabelText(/Deskripsi/), { target: { value: "Biaya operasional uji" } });
    fireEvent.change(within(dialog).getByLabelText(/Source account/), { target: { value: "acc-exp-1" } });
    fireEvent.change(within(dialog).getByLabelText(/Destination account/), { target: { value: "acc-cash-1" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Draft" }));

    await waitFor(() => {
      expect(mock.calls.some((c) => c.url.includes("/api/v1/finance/transactions/drafts") && c.init?.method === "POST")).toBe(true);
    });
    const call = findCall(mock, (c) => c.url.includes("/api/v1/finance/transactions/drafts") && c.init?.method === "POST");
    expect(header(call?.init, "X-CSRF-Token")).toBe(AUTH);
    const body = bodyOf(call?.init);
    expect(body.transaction_type).toBe("expense");
    expect(body.amount).toBe("5000.00");
    expect(body.description).toBe("Biaya operasional uji");
    expect(body.source_account_id).toBe("acc-exp-1");
    expect(body.destination_account_id).toBe("acc-cash-1");
    expect(typeof body.idempotency_key).toBe("string");
    await waitFor(() => expect(screen.getByText("Biaya operasional uji")).toBeTruthy());
  });

  it("Edit draft memanggil PATCH dan memperbarui deskripsi", async () => {
    const mock = await renderFinance("owner");
    const draft = makeTx({ reference_no: "TX-EDIT-0001", description: "Biaya awal" });
    mock.store.txs.push(draft);
    goTransactionsTab();
    await waitFor(() => expect(screen.getByText("TX-EDIT-0001")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: /Form edit draft/ });
    fireEvent.change(within(dialog).getByLabelText(/Deskripsi/), { target: { value: "Biaya diubah" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Perubahan" }));
    await waitFor(() => {
      expect(findCall(mock, (c) => c.url.includes(`/api/v1/finance/transactions/${draft.id}`) && c.init?.method === "PATCH")).toBeTruthy();
    });
    const patch = findCall(mock, (c) => c.url.includes(`/api/v1/finance/transactions/${draft.id}`) && c.init?.method === "PATCH");
    expect(bodyOf(patch?.init).description).toBe("Biaya diubah");
  });

  it("Submit draft memerlukan konfirmasi; klik ganda tidak mengirim request duplikat", async () => {
    const mock = await renderFinance("owner");
    const draft = makeTx({ reference_no: "TX-SUB-0001" });
    mock.store.txs.push(draft);
    goTransactionsTab();
    await waitFor(() => expect(screen.getByText("TX-SUB-0001")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Submit" }));
    const dlg = await screen.findByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dlg).getByText("Submit draft untuk approval?")).toBeTruthy();
    const submitBtn = within(dlg).getByRole("button", { name: "Ya, Submit" }) as HTMLButtonElement;
    fireEvent.click(submitBtn);
    // klik lagi segera (duplikat) harus diabaikan karena aksi sedang berjalan
    fireEvent.click(submitBtn);

    await waitFor(() => {
      const submits = mock.calls.filter((c) => c.url.includes("/submit"));
      expect(submits.length).toBe(1);
    });
  });

  it("Approve dari tab Approvals dengan konfirmasi", async () => {
    const mock = await renderFinance("owner");
    const pending = makeTx({ reference_no: "TX-APR-0001", status: "pending_approval" });
    mock.store.txs.push(pending);
    fireEvent.click(screen.getByRole("tab", { name: "Approvals" }));
    await waitFor(() => expect(screen.getByText("TX-APR-0001")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const dlg = await screen.findByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dlg).getByText("Approve transaksi?")).toBeTruthy();
    fireEvent.click(within(dlg).getByRole("button", { name: "Ya, Approve" }));
    await waitFor(() => {
      expect(findCall(mock, (c) => c.url.includes("/approve"))).toBeTruthy();
    });
    const call = findCall(mock, (c) => c.url.includes("/approve"));
    expect(header(call?.init, "X-CSRF-Token")).toBe(AUTH);
    expect(bodyOf(call?.init)).toMatchObject({ note: "Approved from Finance Center" });
  });

  it("Reject mewajibkan alasan penolakan dan mengirim alasan ke backend", async () => {
    const mock = await renderFinance("owner");
    const pending = makeTx({ reference_no: "TX-REJ-0001", status: "pending_approval" });
    mock.store.txs.push(pending);
    fireEvent.click(screen.getByRole("tab", { name: "Approvals" }));
    await waitFor(() => expect(screen.getByText("TX-REJ-0001")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    const dlg = await screen.findByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dlg).getByText("Reject transaksi?")).toBeTruthy();
    const submit = within(dlg).getByRole("button", { name: "Ya, Reject" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(within(dlg).getByLabelText(/Alasan penolakan/), { target: { value: "Dokumen belum lengkap" } });
    expect((within(dlg).getByRole("button", { name: "Ya, Reject" }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(within(dlg).getByRole("button", { name: "Ya, Reject" }));
    await waitFor(() => {
      expect(findCall(mock, (c) => c.url.includes("/reject"))).toBeTruthy();
    });
    const call = findCall(mock, (c) => c.url.includes("/reject"));
    expect(header(call?.init, "X-CSRF-Token")).toBe(AUTH);
    expect(bodyOf(call?.init).note).toBe("Dokumen belum lengkap");
  });

  it("Post memerlukan konfirmasi dan membuat jurnal", async () => {
    const mock = await renderFinance("owner");
    const approved = makeTx({ reference_no: "TX-POST-0001", status: "approved", approved_at: T0, approved_by_user_id: USER_ID });
    mock.store.txs.push(approved);
    goTransactionsTab();
    await waitFor(() => expect(screen.getByText("TX-POST-0001")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Post" }));
    const dlg = await screen.findByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dlg).getByText("Posting transaksi?")).toBeTruthy();
    fireEvent.click(within(dlg).getByRole("button", { name: "Ya, Post" }));
    await waitFor(() => {
      expect(findCall(mock, (c) => c.url.includes("/post"))).toBeTruthy();
    });
    expect(mock.store.journals.some((j) => j.transaction_id === approved.id)).toBe(true);
  });

  it("Reverse memerlukan alasan pembalikan dan membuat jurnal pembalik", async () => {
    const mock = await renderFinance("owner");
    const posted = makeTx({ reference_no: "TX-REV-0001", status: "posted", posted_at: T0, posted_by_user_id: USER_ID });
    const journal = {
      id: "je-orig-1", entry_no: "JE-0001", transaction_id: posted.id,
      reversal_of_journal_entry_id: null, entry_date: "2026-12-18",
      description: "Biaya operasional", status: "posted", posted_by_user_id: USER_ID,
      posted_at: T0, source_type: "transaction", correlation_id: null,
      created_at: T0,
      lines: [
        { id: "l1", journal_entry_id: "je-orig-1", account_id: "acc-exp-1", line_no: 1, debit_amount: "0.00", credit_amount: "5000.00", memo: null, created_at: T0 },
        { id: "l2", journal_entry_id: "je-orig-1", account_id: "acc-cash-1", line_no: 2, debit_amount: "5000.00", credit_amount: "0.00", memo: null, created_at: T0 },
      ],
    };
    mock.store.txs.push(posted);
    mock.store.journals.push(journal);
    goTransactionsTab();
    await waitFor(() => expect(screen.getByText("TX-REV-0001")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Reverse" }));
    const dlg = await screen.findByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dlg).getByText("Balik jurnal posted?")).toBeTruthy();
    const noteInput = within(dlg).getByLabelText(/Alasan pembalikan/);
    expect((within(dlg).getByRole("button", { name: "Ya, Reverse" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(noteInput, { target: { value: "Saldo tidak tepat" } });
    expect((within(dlg).getByRole("button", { name: "Ya, Reverse" }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(within(dlg).getByRole("button", { name: "Ya, Reverse" }));
    await waitFor(() => {
      expect(findCall(mock, (c) => c.url.includes("/reverse"))).toBeTruthy();
    });
    const call = findCall(mock, (c) => c.url.includes("/reverse"));
    expect(header(call?.init, "X-CSRF-Token")).toBe(AUTH);
    expect(bodyOf(call?.init).note).toBe("Saldo tidak tepat");
    expect(mock.store.journals.filter((j) => j.reversal_of_journal_entry_id !== null).length).toBe(1);
  });

  it("Cancel memanggil endpoint cancel", async () => {
    const mock = await renderFinance("owner");
    const draft = makeTx({ reference_no: "TX-CAN-0001" });
    mock.store.txs.push(draft);
    goTransactionsTab();
    await waitFor(() => expect(screen.getByText("TX-CAN-0001")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    const dlg = await screen.findByRole("dialog", { name: "Konfirmasi aksi" });
    expect(within(dlg).getByText("Batalkan transaksi?")).toBeTruthy();
    fireEvent.click(within(dlg).getByRole("button", { name: "Ya, Cancel" }));
    await waitFor(() => {
      expect(findCall(mock, (c) => c.url.includes("/cancel"))).toBeTruthy();
    });
    expect(bodyOf(findCall(mock, (c) => c.url.includes("/cancel"))?.init).note).toBeNull();
  });

  it("Nominal invalid pada form draft ditolak tanpa request", async () => {
    const mock = await renderFinance("owner");
    goTransactionsTab();
    fireEvent.click(await screen.findByRole("button", { name: "Buat Draft" }));
    const dialog = await screen.findByRole("dialog", { name: "Form draft transaksi" });
    fireEvent.change(within(dialog).getByLabelText(/Jenis transaksi/), { target: { value: "expense" } });
    fireEvent.change(within(dialog).getByLabelText(/Tanggal transaksi/), { target: { value: "2026-12-18" } });
    fireEvent.change(within(dialog).getByLabelText(/Nominal/), { target: { value: "abc" } });
    fireEvent.change(within(dialog).getByLabelText(/Deskripsi/), { target: { value: "Biaya uji" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Draft" }));
    expect(within(dialog).getByText(/Nominal harus lebih dari 0/)).toBeTruthy();
    expect(mock.calls.some((c) => c.url.includes("/transactions/drafts"))).toBe(false);
  });

  it("Sumber/destination belum dipilih pada form draft ditolak", async () => {
    const mock = await renderFinance("owner");
    goTransactionsTab();
    fireEvent.click(await screen.findByRole("button", { name: "Buat Draft" }));
    const dialog = await screen.findByRole("dialog", { name: "Form draft transaksi" });
    fireEvent.change(within(dialog).getByLabelText(/Jenis transaksi/), { target: { value: "expense" } });
    fireEvent.change(within(dialog).getByLabelText(/Tanggal transaksi/), { target: { value: "2026-12-18" } });
    fireEvent.change(within(dialog).getByLabelText(/Nominal/), { target: { value: "5000" } });
    fireEvent.change(within(dialog).getByLabelText(/Deskripsi/), { target: { value: "Biaya uji" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Simpan Draft" }));
    expect(within(dialog).getByText(/Source account dan destination account wajib dipilih/)).toBeTruthy();
    expect(mock.calls.some((c) => c.url.includes("/transactions/drafts"))).toBe(false);
  });

  it("Management tidak dapat membuka form draft (akses finance ditolak)", async () => {
    const mock = await renderFinance("management");
    goTransactionsTab();
    fireEvent.click(await screen.findByRole("button", { name: "Buat Draft" }));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("dialog", { name: "Form draft transaksi" })).toBeNull();
    expect(mock.calls.some((c) => c.url.includes("/finance/accounts"))).toBe(true);
  });
});
