import { apiRequest } from "./client";

export type FinanceAccountType = "asset" | "liability" | "equity" | "income" | "expense";
export type FinanceAccountSubtype =
  | "cash" | "bank" | "accounts_receivable" | "other_asset"
  | "accounts_payable" | "other_liability"
  | "opening_balance_equity" | "retained_earnings"
  | "sponsorship_income" | "tournament_prize_income" | "other_income"
  | "player_salary" | "coach_analyst_salary" | "tournament_expenses" | "jersey_equipment" | "operations" | "other_expense";
export type FinanceTxType = "income" | "expense" | "transfer" | "opening_balance" | "adjustment";
export type FinanceTxStatus = "draft" | "pending_approval" | "approved" | "posted" | "rejected" | "cancelled";

export interface ChartOfAccount {
  id: string;
  code: string;
  name: string;
  category: string | null;
  account_type: FinanceAccountType;
  account_subtype: FinanceAccountSubtype | null;
  cashflow_category: string | null;
  normal_balance: "debit" | "credit";
  parent_id: string | null;
  is_postable: boolean;
  is_active: boolean;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface FinancialTransaction {
  id: string;
  reference_no: string;
  idempotency_key: string | null;
  transaction_date: string;
  recorded_at: string;
  transaction_type: FinanceTxType;
  status: FinanceTxStatus;
  amount: string | number;
  currency: string;
  description: string;
  category: string | null;
  counterparty: string | null;
  notes: string | null;
  source_account_id: string | null;
  destination_account_id: string | null;
  created_by_user_id: string;
  submitted_by_user_id: string | null;
  approved_by_user_id: string | null;
  posted_by_user_id: string | null;
  rejected_by_user_id: string | null;
  cancelled_by_user_id: string | null;
  submitted_at: string | null;
  approved_at: string | null;
  posted_at: string | null;
  rejected_at: string | null;
  cancelled_at: string | null;
  rejection_reason: string | null;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface AccountBalance {
  account_id: string;
  code: string;
  name: string;
  account_type: FinanceAccountType;
  account_subtype: FinanceAccountSubtype | null;
  normal_balance: "debit" | "credit";
  debit_total: string | number;
  credit_total: string | number;
  balance: string | number;
}

export interface CashflowSummary {
  cash_on_hand: string | number;
  bank_balance: string | number;
  total_cash_and_cash_equivalents: string | number;
  accounts_receivable: string | number;
  accounts_payable: string | number;
  total_income: string | number;
  total_expense: string | number;
  net_cashflow: string | number;
  currency: "IDR";
}

export interface JournalLine {
  id: string;
  journal_entry_id: string;
  account_id: string;
  line_no: number;
  debit_amount: string | number;
  credit_amount: string | number;
  memo: string | null;
  created_at: string;
}

export interface JournalEntry {
  id: string;
  entry_no: string;
  transaction_id: string | null;
  reversal_of_journal_entry_id: string | null;
  entry_date: string;
  description: string | null;
  status: "posted";
  posted_by_user_id: string | null;
  posted_at: string | null;
  source_type: string;
  correlation_id: string | null;
  created_at: string;
  lines: JournalLine[];
}

export interface TransactionApproval {
  id: string;
  transaction_id: string;
  action: string;
  actor_user_id: string;
  note: string | null;
  correlation_id: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

export interface TransactionDraftInput {
  transaction_date: string;
  transaction_type: FinanceTxType;
  amount: string;
  description: string;
  source_account_id: string;
  destination_account_id: string;
  reference_no?: string;
  idempotency_key?: string;
  currency?: "IDR";
  category?: string;
  counterparty?: string;
  notes?: string;
}

export type TransactionDraftUpdate = Partial<TransactionDraftInput>;

export interface TransactionActionInput {
  note?: string | null;
  idempotency_key?: string;
}

export type FinanceCashflowCategory = "operating" | "investing" | "financing" | "non_cash";
export type FinanceNormalBalance = "debit" | "credit";

export interface ChartOfAccountCreateInput {
  code: string;
  name: string;
  category?: string | null;
  account_type: FinanceAccountType;
  account_subtype?: FinanceAccountSubtype | null;
  cashflow_category?: FinanceCashflowCategory | null;
  normal_balance?: FinanceNormalBalance | null;
  parent_id?: string | null;
  is_postable?: boolean;
  is_active?: boolean;
  description?: string | null;
}

export async function fetchAccounts(): Promise<ChartOfAccount[]> {
  // Backend Phase D mengembalikan array bare untuk GET /finance/accounts.
  // Bentuk { items } tetap diterima agar client aman jika kontrak dibungkus later.
  const res = await apiRequest<ChartOfAccount[] | { status?: string; items: ChartOfAccount[] }>(
    "/api/v1/finance/accounts",
  );
  return Array.isArray(res) ? res : res.items;
}

export async function createAccount(payload: ChartOfAccountCreateInput): Promise<ChartOfAccount> {
  return apiRequest<ChartOfAccount>("/api/v1/finance/accounts", {
    method: "POST",
    body: payload,
    csrf: true,
  });
}

export async function fetchTransactions(status?: string): Promise<FinancialTransaction[]> {
  const q = status ? `?status=${encodeURIComponent(status)}` : "";
  const res = await apiRequest<{ status: string; items: FinancialTransaction[] }>(`/api/v1/finance/transactions${q}`);
  return res.items;
}

export async function fetchPendingApprovals(): Promise<FinancialTransaction[]> {
  const res = await apiRequest<{ status: string; items: FinancialTransaction[] }>("/api/v1/finance/transactions/pending-approvals");
  return res.items;
}

export async function fetchTransaction(txId: string): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}`);
}

export async function fetchTransactionApprovals(txId: string): Promise<TransactionApproval[]> {
  const res = await apiRequest<{ status: string; items: TransactionApproval[] }>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/approvals`);
  return res.items;
}

export async function fetchJournal(journalId: string): Promise<JournalEntry> {
  return apiRequest<JournalEntry>(`/api/v1/finance/journals/${encodeURIComponent(journalId)}`);
}

export async function fetchJournals(limit = 200): Promise<JournalEntry[]> {
  const res = await apiRequest<{ status: string; items: JournalEntry[] }>(`/api/v1/finance/journals?limit=${limit}`);
  return res.items;
}

export async function fetchAccountBalances(): Promise<AccountBalance[]> {
  const res = await apiRequest<{ status: string; items: AccountBalance[] }>("/api/v1/finance/balances/accounts");
  return res.items;
}

export async function fetchCashflowSummary(): Promise<CashflowSummary> {
  const res = await apiRequest<{ status: string; summary: CashflowSummary }>("/api/v1/finance/balances/cashflow-summary");
  return res.summary;
}

export async function createTransactionDraft(payload: TransactionDraftInput): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>("/api/v1/finance/transactions/drafts", {
    method: "POST",
    body: payload,
    csrf: true,
  });
}

export async function updateTransactionDraft(txId: string, payload: TransactionDraftUpdate): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}`, {
    method: "PATCH",
    body: payload,
    csrf: true,
  });
}

export async function submitTransaction(txId: string, action: TransactionActionInput = {}): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/submit`, {
    method: "POST",
    body: action,
    csrf: true,
  });
}

export async function approveTransaction(txId: string, note?: string, idempotencyKey?: string): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/approve`, {
    method: "POST",
    body: { note: note || null, idempotency_key: idempotencyKey ?? null },
    csrf: true,
  });
}

export async function rejectTransaction(txId: string, note: string, idempotencyKey?: string): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/reject`, {
    method: "POST",
    body: { note, idempotency_key: idempotencyKey ?? null },
    csrf: true,
  });
}

export async function cancelTransaction(txId: string, action: TransactionActionInput = {}): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/cancel`, {
    method: "POST",
    body: action,
    csrf: true,
  });
}

export async function postTransaction(txId: string, action: TransactionActionInput = {}): Promise<FinancialTransaction> {
  return apiRequest<FinancialTransaction>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/post`, {
    method: "POST",
    body: action,
    csrf: true,
  });
}

export async function reverseTransaction(txId: string, action: TransactionActionInput): Promise<JournalEntry> {
  return apiRequest<JournalEntry>(`/api/v1/finance/transactions/${encodeURIComponent(txId)}/reverse`, {
    method: "POST",
    body: action,
    csrf: true,
  });
}

export interface ImportRow {
  row: number;
  transaction_date: string;
  type: string;
  amount: string;
  description: string;
  errors: string[];
  already_imported: boolean;
  possible_duplicate: boolean;
}

export interface ImportResult {
  committed: boolean;
  created: number;
  total: number;
  invalid: number;
  rows: ImportRow[];
}

export async function importTransactions(file: File, commit: boolean): Promise<ImportResult> {
  return apiRequest<ImportResult>(`/api/v1/finance/transactions/import?commit=${commit}`, {
    method: "POST",
    file,
    csrf: true,
  });
}

export function newIdempotencyKey(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  return `tx-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export function formatIDR(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "Rp 0";
  const n = typeof value === "number" ? value : Number(String(value));
  if (!Number.isFinite(n)) return "Rp 0";
  return new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
}

export function shortID(id: string | null | undefined): string {
  if (!id) return "-";
  return id.length > 8 ? `${id.slice(0, 8)}…` : id;
}

export function txStatusLabel(status: FinanceTxStatus): string {
  const map: Record<FinanceTxStatus, string> = {
    draft: "Draft",
    pending_approval: "Pending Approval",
    approved: "Approved",
    posted: "Posted",
    rejected: "Rejected",
    cancelled: "Cancelled",
  };
  return map[status] || status;
}

export function txTypeLabel(type: FinanceTxType): string {
  const map: Record<FinanceTxType, string> = {
    income: "Income",
    expense: "Expense",
    transfer: "Transfer",
    opening_balance: "Opening Balance",
    adjustment: "Adjustment",
  };
  return map[type] || type;
}

export function txActionLabel(action: string): string {
  const map: Record<string, string> = {
    submitted: "Disubmit",
    approved: "Disetujui",
    rejected: "Ditolak",
    cancelled: "Dibatalkan",
    posted: "Diposting",
    reversed: "Dibalik",
  };
  return map[action] || action;
}

/** Menerima input rupiah bebas ("1.250,50" / "1250.50") atau null. */
export function parseIDRAmount(raw: string): string | null {
  const cleaned = raw.trim().replace(/\./g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
  const value = Number(cleaned);
  if (!Number.isFinite(value) || value <= 0) return null;
  return value.toFixed(2);
}
