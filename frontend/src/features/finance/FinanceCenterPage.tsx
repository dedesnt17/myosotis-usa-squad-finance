import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowClockwise, ArrowsLeftRight, Bank, BookOpen, Check, CheckCircle, Coins, Eye, HandCoins, MagnifyingGlass, Money, PaperPlaneTilt, PencilSimple, Plus, Prohibit, Receipt, SquaresFour, TreeStructure, ArrowCounterClockwise, UploadSimple, FileXls, Wallet, WarningCircle, X } from "@phosphor-icons/react";
import { LineAreaChart, ChartCard, DonutChart, CHART_BLACK, CHART_BLUE, CHART_RED } from "../../components/charts/Charts";
import { MetricCard } from "../../components/ui/MetricCard";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useAuth } from "../../lib/auth/AuthContext";
import { EmptyState, ErrorState } from "../../components/feedback/States";
import { ApiError, NetworkError } from "../../lib/api/client";
import { ImportModal } from "./components/ImportModal";
import { TransactionFormModal } from "./components/TransactionFormModal";
import { AccountFormModal } from "./components/AccountFormModal";
import {
  approveTransaction,
  cancelTransaction,
  createAccount,
  createTransactionDraft,
  fetchAccountBalances,
  fetchAccounts,
  fetchCashflowSummary,
  fetchJournals,
  fetchPendingApprovals,
  fetchTransaction,
  fetchTransactionApprovals,
  fetchTransactions,
  formatIDR,
  newIdempotencyKey,
  postTransaction,
  rejectTransaction,
  reverseTransaction,
  shortID,
  submitTransaction,
  txActionLabel,
  txStatusLabel,
  txTypeLabel,
  updateTransactionDraft,
  type AccountBalance,
  type CashflowSummary,
  type ChartOfAccount,
  type ChartOfAccountCreateInput,
  type FinancialTransaction,
  type JournalEntry,
  type TransactionApproval,
  type TransactionDraftInput,
  type TransactionDraftUpdate,
} from "../../lib/api/finance";

type TabKey = "overview" | "transactions" | "approvals" | "coa" | "journals";

const TABS: { key: TabKey; label: string; icon: typeof Wallet }[] = [
  { key: "overview", label: "Overview", icon: SquaresFour },
  { key: "transactions", label: "Transactions", icon: ArrowsLeftRight },
  { key: "approvals", label: "Approvals", icon: CheckCircle },
  { key: "coa", label: "Chart of Accounts", icon: TreeStructure },
  { key: "journals", label: "Journals", icon: BookOpen },
];

function errMsg(err: unknown): string {
  if (err instanceof NetworkError) return "Tidak dapat terhubung ke server. Periksa koneksi/backend lalu coba lagi.";
  if (err instanceof ApiError) {
    if (err.status === 403) return "Akses ditolak oleh backend.";
    if (err.status === 404) return "Data tidak ditemukan.";
    if (err.status === 409) return "Konflik status data. Muat ulang lalu coba lagi.";
    if (err.status === 422) return "Data tidak valid atau alasan penolakan tidak memenuhi syarat.";
    if (err.status === 429) return err.retryAfterSeconds ? `Terlalu banyak permintaan. Coba lagi dalam ${err.retryAfterSeconds} detik.` : "Terlalu banyak permintaan.";
    if (err.status >= 500) return "Server sedang mengalami gangguan. Coba lagi sebentar.";
    return err.detail || "Permintaan gagal.";
  }
  return "Terjadi kesalahan. Coba lagi.";
}

function LoadingBlock({ label }: { label: string }) {
  return (
    <div className="state-card" style={{ marginTop: 8 }}>
      <div className="spinner" aria-hidden="true" />
      <p>{label}</p>
    </div>
  );
}

function fmtDate(v: string | null | undefined): string {
  if (!v) return "-";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return String(v);
  return d.toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" });
}

function fmtDateOnly(v: string | null | undefined): string {
  if (!v) return "-";
  const d = new Date(`${v}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(v);
  return d.toLocaleDateString("id-ID", { dateStyle: "medium" });
}

function DetailRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="detail-row">
      <span className="detail-label">{label}</span>
      <span className="detail-value">{value}</span>
    </div>
  );
}

function JournalCard({ journal, accountLabel }: { journal: JournalEntry; accountLabel: (id: string | null | undefined) => string }) {
  const debit = journal.lines.reduce((sum, line) => sum + Number(line.debit_amount || 0), 0);
  const credit = journal.lines.reduce((sum, line) => sum + Number(line.credit_amount || 0), 0);
  return (
    <div className="history-item">
      <div className="history-head">
        <strong className="mono">{journal.entry_no}</strong>
        <span className="muted small">
          {journal.source_type} · {fmtDate(journal.posted_at)} · oleh {shortID(journal.posted_by_user_id)}
          {journal.reversal_of_journal_entry_id ? ` · pembalik ${shortID(journal.reversal_of_journal_entry_id)}` : ""}
        </span>
      </div>
      <p className="muted small" style={{ margin: "6px 0 8px" }}>{journal.description}</p>
      <div className="table-wrap table-cards">
        <table className="data-table">
          <thead><tr><th>Akun</th><th className="num">Debit</th><th className="num">Credit</th><th>Memo</th></tr></thead>
          <tbody>
            {journal.lines.map((line) => (
              <tr key={line.id}>
                <td data-label="Akun">{accountLabel(line.account_id)}</td>
                <td data-label="Debit" className="num">{Number(line.debit_amount) > 0 ? formatIDR(line.debit_amount) : "-"}</td>
                <td data-label="Credit" className="num">{Number(line.credit_amount) > 0 ? formatIDR(line.credit_amount) : "-"}</td>
                <td data-label="Memo" className="muted small">{line.memo || "-"}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr><td><strong>Total</strong></td><td className="num"><strong>{formatIDR(debit)}</strong></td><td className="num"><strong>{formatIDR(credit)}</strong></td><td /></tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}

function ApprovalHistory({ items }: { items: TransactionApproval[] }) {
  if (items.length === 0) return <EmptyState title="Belum ada riwayat approval" detail="Riwayat akan muncul setelah draft disubmit atau diproses Owner." />;
  return (
    <div className="history-list">
      {items.map((item) => (
        <div className="history-item" key={item.id}>
          <div className="history-head">
            <strong>{txActionLabel(item.action)}</strong>
            <span className="muted small">{fmtDate(item.created_at)} · actor {shortID(item.actor_user_id)}</span>
          </div>
          {item.note && <p className="muted small" style={{ margin: "6px 0 0" }}>Catatan: {item.note}</p>}
        </div>
      ))}
    </div>
  );
}

type ConfirmKind = "approve" | "reject" | "submit" | "cancel" | "post" | "reverse";

const CONFIRM_TITLE: Record<ConfirmKind, string> = {
  approve: "Approve transaksi?",
  reject: "Reject transaksi?",
  submit: "Submit draft untuk approval?",
  cancel: "Batalkan transaksi?",
  post: "Posting transaksi?",
  reverse: "Balik jurnal posted?",
};

const CONFIRM_BUTTON: Record<ConfirmKind, string> = {
  approve: "Ya, Approve",
  reject: "Ya, Reject",
  submit: "Ya, Submit",
  cancel: "Ya, Cancel",
  post: "Ya, Post",
  reverse: "Ya, Reverse",
};

export function FinanceCenterPage() {
  const { markSessionExpired, user } = useAuth();
  const isOwner = user?.role === "owner";
  const canManageFinance = isOwner;
  const visibleTabs = useMemo(() => (canManageFinance ? TABS : TABS.filter((t) => t.key !== "approvals")), [canManageFinance]);
  const [tab, setTab] = useState<TabKey>("overview");

  const [summary, setSummary] = useState<CashflowSummary | null>(null);
  const [balances, setBalances] = useState<AccountBalance[]>([]);
  const [accounts, setAccounts] = useState<ChartOfAccount[]>([]);
  const [transactions, setTransactions] = useState<FinancialTransaction[]>([]);
  const [pending, setPending] = useState<FinancialTransaction[]>([]);
  const [journals, setJournals] = useState<JournalEntry[]>([]);

  const [loading, setLoading] = useState<Record<TabKey, boolean>>({ overview: false, transactions: false, approvals: false, coa: false, journals: false });
  const [errors, setErrors] = useState<Record<TabKey, string | null>>({ overview: null, transactions: null, approvals: null, coa: null, journals: null });
  const [loaded, setLoaded] = useState<Record<TabKey, boolean>>({ overview: false, transactions: false, approvals: false, coa: false, journals: false });

  const [draftForm, setDraftForm] = useState<{ mode: "create" | "edit"; tx?: FinancialTransaction } | null>(null);
  const [showAccountForm, setShowAccountForm] = useState(false);
  const [accountSaveBusy, setAccountSaveBusy] = useState(false);
  const [accountSaveError, setAccountSaveError] = useState<string | null>(null);
  const [selectedTx, setSelectedTx] = useState<FinancialTransaction | null>(null);
  const [detailApprovals, setDetailApprovals] = useState<TransactionApproval[]>([]);
  const [detailJournals, setDetailJournals] = useState<JournalEntry[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState<boolean>(false);
  const [actionMsg, setActionMsg] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [confirmAction, setConfirmAction] = useState<{ kind: ConfirmKind; tx: FinancialTransaction } | null>(null);
  const [actionNote, setActionNote] = useState("");
  const busyRef = useRef(false);
  const [query, setQuery] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");

  const visibleTransactions = transactions.filter((t) =>
    (!statusFilter || t.status === statusFilter) &&
    `${t.reference_no} ${t.description}`.toLowerCase().includes(query.trim().toLowerCase()),
  );

  const accountNameById = useMemo(() => {
    const m = new Map<string, string>();
    for (const a of accounts) m.set(a.id, `${a.code} — ${a.name}`);
    // also fallback from balances
    for (const b of balances) if (!m.has(b.account_id)) m.set(b.account_id, `${b.code} — ${b.name}`);
    return m;
  }, [accounts, balances]);

  const accountLabel = useCallback((id: string | null | undefined) => {
    if (!id) return "-";
    return accountNameById.get(id) || shortID(id);
  }, [accountNameById]);

  const handleErr = useCallback((err: unknown, key: TabKey) => {
    if (err instanceof ApiError && err.status === 401) { markSessionExpired(); return; }
    setErrors((p) => ({ ...p, [key]: errMsg(err) }));
  }, [markSessionExpired]);

  const loadOverview = useCallback(async () => {
    setLoading((p) => ({ ...p, overview: true }));
    setErrors((p) => ({ ...p, overview: null }));
    try {
      const [s, b] = await Promise.all([fetchCashflowSummary(), fetchAccountBalances()]);
      setSummary(s);
      setBalances(b);
      // also prime accounts for labels
      try { setAccounts(await fetchAccounts()); } catch { /* labels fallback to ids */ }
      setLoaded((p) => ({ ...p, overview: true }));
    } catch (e) { handleErr(e, "overview"); }
    finally { setLoading((p) => ({ ...p, overview: false })); }
  }, [handleErr]);

  const loadTransactions = useCallback(async () => {
    setLoading((p) => ({ ...p, transactions: true }));
    setErrors((p) => ({ ...p, transactions: null }));
    try {
      if (accounts.length === 0) { try { setAccounts(await fetchAccounts()); } catch { /* non-blocking */ } }
      const items = await fetchTransactions();
      setTransactions(items);
      setLoaded((p) => ({ ...p, transactions: true }));
    } catch (e) { handleErr(e, "transactions"); }
    finally { setLoading((p) => ({ ...p, transactions: false })); }
  }, [accounts.length, handleErr]);

  const loadApprovals = useCallback(async () => {
    if (!canManageFinance) {
      setPending([]);
      setErrors((p) => ({ ...p, approvals: null }));
      setLoaded((p) => ({ ...p, approvals: true }));
      setLoading((p) => ({ ...p, approvals: false }));
      return;
    }
    setLoading((p) => ({ ...p, approvals: true }));
    setErrors((p) => ({ ...p, approvals: null }));
    try {
      if (accounts.length === 0) { try { setAccounts(await fetchAccounts()); } catch { /* non-blocking */ } }
      const items = await fetchPendingApprovals();
      setPending(items);
      setLoaded((p) => ({ ...p, approvals: true }));
    } catch (e) { handleErr(e, "approvals"); }
    finally { setLoading((p) => ({ ...p, approvals: false })); }
  }, [accounts.length, canManageFinance, handleErr]);

  const loadCOA = useCallback(async () => {
    setLoading((p) => ({ ...p, coa: true }));
    setErrors((p) => ({ ...p, coa: null }));
    try {
      const items = await fetchAccounts();
      setAccounts(items);
      setLoaded((p) => ({ ...p, coa: true }));
    } catch (e) { handleErr(e, "coa"); }
    finally { setLoading((p) => ({ ...p, coa: false })); }
  }, [handleErr]);

  const loadJournals = useCallback(async () => {
    setLoading((p) => ({ ...p, journals: true }));
    setErrors((p) => ({ ...p, journals: null }));
    try {
      if (accounts.length === 0) { try { setAccounts(await fetchAccounts()); } catch { /* non-blocking */ } }
      const items = await fetchJournals(200);
      setJournals(items);
      setLoaded((p) => ({ ...p, journals: true }));
    } catch (e) { handleErr(e, "journals"); }
    finally { setLoading((p) => ({ ...p, journals: false })); }
  }, [accounts.length, handleErr]);

  const loadTab = useCallback((key: TabKey) => {
    if (key === "overview") void loadOverview();
    if (key === "transactions") void loadTransactions();
    if (key === "approvals" && canManageFinance) void loadApprovals();
    if (key === "coa") void loadCOA();
    if (key === "journals") void loadJournals();
  }, [loadOverview, loadTransactions, loadApprovals, loadCOA, loadJournals, canManageFinance]);

  useEffect(() => { void loadOverview(); }, [loadOverview]);
  useEffect(() => {
    if (!canManageFinance && tab === "approvals") { setTab("overview"); return; }
    if (tab !== "overview" && !loaded[tab]) loadTab(tab);
  }, [tab, loaded, loadTab, canManageFinance]);

  const refreshTxLists = useCallback((fresh: FinancialTransaction) => {
    setTransactions((prev) => prev.map((t) => (t.id === fresh.id ? fresh : t)));
    setPending((prev) => prev.map((t) => (t.id === fresh.id ? fresh : t)));
    setSelectedTx((prev) => (prev && prev.id === fresh.id ? fresh : prev));
  }, []);

  const refreshTxAfterConflict = async (txId: string) => {
    try {
      const fresh = await fetchTransaction(txId);
      refreshTxLists(fresh);
      return fresh;
    } catch {
      return null;
    }
  };

  const refreshWorkflowData = useCallback(async () => {
    const tasks: Promise<unknown>[] = [loadTransactions(), loadOverview(), loadJournals()];
    if (canManageFinance) tasks.push(loadApprovals());
    await Promise.allSettled(tasks);
  }, [loadTransactions, loadApprovals, loadOverview, loadJournals, canManageFinance]);

  const openTxDetail = async (tx: FinancialTransaction) => {
    setSelectedTx(tx);
    setDetailLoading(true);
    setDetailError(null);
    setDetailApprovals([]);
    setDetailJournals([]);
    try {
      const [fresh, approvals, allJournals] = await Promise.all([
        fetchTransaction(tx.id),
        fetchTransactionApprovals(tx.id),
        fetchJournals(500),
      ]);
      const original = allJournals.find((j) => j.transaction_id === tx.id) || null;
      const reversal = original ? allJournals.find((j) => j.reversal_of_journal_entry_id === original.id) || null : null;
      const detailJournals = [original, reversal].filter((j): j is JournalEntry => j !== null);
      setSelectedTx(fresh);
      setDetailApprovals(approvals);
      setDetailJournals(detailJournals);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { markSessionExpired(); return; }
      setDetailError(errMsg(e));
    } finally {
      setDetailLoading(false);
    }
  };

  const openCreateForm = async () => {
    if (!canManageFinance || actionBusy) return;
    try {
      if (accounts.length === 0) { setAccounts(await fetchAccounts()); }
    } catch (e) { handleErr(e, "transactions"); return; }
    setDraftForm({ mode: "create" });
  };

  const submitAccountForm = async (payload: ChartOfAccountCreateInput) => {
    if (accountSaveBusy) return;
    setAccountSaveBusy(true);
    setAccountSaveError(null);
    try {
      await createAccount(payload);
      setShowAccountForm(false);
      setActionMsg({ tone: "ok", text: `Akun ${payload.code} - ${payload.name} berhasil dibuat.` });
      await loadCOA();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { markSessionExpired(); return; }
      if (e instanceof ApiError && (e.status === 409 || e.status === 422)) {
        const safeDetail = e.detail?.trim();
        setAccountSaveError(safeDetail || errMsg(e));
        return;
      }
      setAccountSaveError(errMsg(e));
    } finally {
      setAccountSaveBusy(false);
    }
  };

  const openEditForm = (tx: FinancialTransaction) => { if (!canManageFinance) return; setDraftForm({ mode: "edit", tx }); };

  const submitDraftForm = async (payload: TransactionDraftInput | TransactionDraftUpdate, mode: "create" | "edit") => {
    if (actionBusy || busyRef.current) return;
    busyRef.current = true;
    setActionBusy(true);
    setActionMsg(null);
    try {
      if (mode === "create") {
        const created = await createTransactionDraft(payload as TransactionDraftInput);
        setActionMsg({ tone: "ok", text: `Draft ${created.reference_no} tersimpan.` });
      } else {
        if (!draftForm?.tx) return;
        const updated = await updateTransactionDraft(draftForm.tx.id, payload as TransactionDraftUpdate);
        setActionMsg({ tone: "ok", text: `Draft ${updated.reference_no} diperbarui.` });
      }
      setDraftForm(null);
      await refreshWorkflowData();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { markSessionExpired(); return; }
      setActionMsg({ tone: "err", text: errMsg(e) });
    } finally {
      busyRef.current = false;
      setActionBusy(false);
    }
  };

  const openConfirm = (kind: ConfirmKind, tx: FinancialTransaction) => {
    if (!canManageFinance) return;
    setConfirmAction({ kind, tx });
    if (kind === "post" && tx.transaction_type === "adjustment") {
      setActionNote(tx.notes || "");
    } else if (kind === "cancel") {
      setActionNote(tx.cancel_reason || "");
    } else {
      setActionNote("");
    }
    setActionMsg(null);
  };

  const onApprove = (tx: FinancialTransaction) => openConfirm("approve", tx);
  const onReject = (tx: FinancialTransaction) => openConfirm("reject", tx);
  const onSubmit = (tx: FinancialTransaction) => openConfirm("submit", tx);
  const onCancel = (tx: FinancialTransaction) => openConfirm("cancel", tx);
  const onPost = (tx: FinancialTransaction) => openConfirm("post", tx);
  const onReverse = (tx: FinancialTransaction) => openConfirm("reverse", tx);

  const submitConfirm = async () => {
    if (!confirmAction) return;
    const { kind, tx } = confirmAction;
    const needsNote = kind === "reject" || kind === "reverse" || (kind === "post" && tx.transaction_type === "adjustment");
    if (needsNote && !actionNote.trim()) {
      setActionMsg({ tone: "err", text: kind === "reverse" ? "Alasan pembalikan wajib diisi." : "Alasan penolakan wajib diisi." });
      return;
    }
    if (actionBusy || busyRef.current) return;
    busyRef.current = true;
    setActionBusy(true);
    setActionMsg(null);
    try {
      let successText = "";
      if (kind === "approve") {
        const updated = await approveTransaction(tx.id, "Approved from Finance Center");
        successText = `Transaksi ${updated.reference_no} berhasil di-approve.`;
      } else if (kind === "reject") {
        const updated = await rejectTransaction(tx.id, actionNote.trim());
        successText = `Transaksi ${updated.reference_no} ditolak.`;
      } else if (kind === "submit") {
        const updated = await submitTransaction(tx.id, { idempotency_key: newIdempotencyKey() });
        successText = `Draft ${updated.reference_no} disubmit untuk approval.`;
      } else if (kind === "cancel") {
        const updated = await cancelTransaction(tx.id, { note: actionNote.trim() || null, idempotency_key: newIdempotencyKey() });
        successText = `Transaksi ${updated.reference_no} dibatalkan.`;
      } else if (kind === "post") {
        const note = tx.transaction_type === "adjustment" ? actionNote.trim() : (actionNote.trim() || null);
        const updated = await postTransaction(tx.id, { note, idempotency_key: newIdempotencyKey() });
        successText = `Transaksi ${updated.reference_no} diposting.`;
      } else if (kind === "reverse") {
        const journal = await reverseTransaction(tx.id, { note: actionNote.trim(), idempotency_key: newIdempotencyKey() });
        successText = `Jurnal pembalik ${journal.entry_no} dibuat.`;
      }
      setConfirmAction(null);
      setActionNote("");
      await refreshWorkflowData();
      if (selectedTx && selectedTx.id === tx.id) {
        await openTxDetail(selectedTx);
      }
      setActionMsg({ tone: "ok", text: successText });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { markSessionExpired(); return; }
      if (e instanceof NetworkError || (e instanceof ApiError && (e.status === 409 || e.status === 422))) {
        const fresh = await refreshTxAfterConflict(tx.id);
        setActionMsg({ tone: "err", text: `Aksi gagal: ${errMsg(e)}${fresh ? ` Status terbaru: ${txStatusLabel(fresh.status)}.` : " Status tidak dapat dimuat."} Coba lagi.` });
        if (fresh) { await refreshWorkflowData(); }
      } else {
        setActionMsg({ tone: "err", text: errMsg(e) });
      }
    } finally {
      busyRef.current = false;
      setActionBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <h2>Finance Center</h2>
          <p>Transaksi, persetujuan, akun, dan jurnal. Saldo hanya berasal dari jurnal posted.</p>
        </div>
      </header>

      <div className="tab-bar" role="tablist" aria-label="Finance tabs">
        {visibleTabs.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} className={`tab-btn ${tab === t.key ? "active" : ""}`} onClick={() => setTab(t.key)}>
            <t.icon size={16} aria-hidden="true" />
            {t.label}
          </button>
        ))}
      </div>

      {!canManageFinance && (
        <div className="notice notice-info">
          Mode <strong>read-only</strong>: Anda dapat melihat data finance, tetapi tidak dapat membuat/mengubah/menyetujui/mem-posting transaksi atau mengubah COA.
        </div>
      )}

      {actionMsg && (
        <div className={`notice ${actionMsg.tone === "ok" ? "notice-info" : "notice-error"}`}>{actionMsg.tone === "ok" ? <CheckCircle size={18} aria-hidden="true" /> : <WarningCircle size={18} aria-hidden="true" />}{actionMsg.text}</div>
      )}

      {tab === "overview" && (
        <section className="page-stack">
          {errors.overview && <ErrorState title="Gagal memuat overview" detail={errors.overview} onRetry={loadOverview} />}
          {loading.overview ? <LoadingBlock label="Memuat ringkasan finance..." /> : summary ? (
            <>
              <section className="kpi-grid kpi-grid-3">
                <MetricCard highlight icon={Wallet} label="Cash & Cash Equivalents" note="Kas + bank" value={formatIDR(summary.total_cash_and_cash_equivalents)} />
                <MetricCard icon={Money} label="Cash on Hand" note="Akun kas" value={formatIDR(summary.cash_on_hand)} />
                <MetricCard icon={Bank} label="Bank Balance" note="Akun bank" value={formatIDR(summary.bank_balance)} />
                <MetricCard icon={HandCoins} tone="blue" label="Accounts Receivable" note="Piutang" value={formatIDR(summary.accounts_receivable)} />
                <MetricCard icon={Receipt} tone="red" label="Accounts Payable" note="Kewajiban" value={formatIDR(summary.accounts_payable)} />
                <MetricCard icon={Coins} label="Net Cashflow" note="Pemasukan dikurangi pengeluaran" value={formatIDR(summary.net_cashflow)} />
              </section>
              <div className="chart-grid">
                <ChartCard span={8} title="Saldo per akun" description="Akun bersaldo, 8 terbesar">
                  <LineAreaChart label="Grafik saldo per akun" data={balances
                    .filter((b) => Number(b.balance) !== 0)
                    .sort((a, b) => Math.abs(Number(b.balance)) - Math.abs(Number(a.balance)))
                    .slice(0, 8)
                    .map((b) => ({ name: `${b.code} ${b.name}`, value: Number(b.balance), color: b.account_type === "expense" || b.account_type === "liability" ? CHART_RED : b.account_type === "equity" ? CHART_BLACK : CHART_BLUE }))} />
                </ChartCard>
                <ChartCard span={4} title="Pemasukan vs pengeluaran" description="Porsi dari total posted">
                  <DonutChart label="Grafik pemasukan dan pengeluaran" data={[
                    { name: "Pemasukan", value: Number(summary.total_income), color: CHART_BLUE },
                    { name: "Pengeluaran", value: Number(summary.total_expense), color: CHART_RED },
                  ]} />
                </ChartCard>
              </div>
              <div className="panel">
                <div className="panel-head">
                  <div><p className="panel-label">Account Balances</p><h3>Saldo per akun (posted)</h3></div>
                  <span className="empty-badge">{balances.length} akun</span>
                </div>
                {balances.length === 0 ? (
                  <EmptyState title="Belum ada akun / saldo" detail="Chart of Accounts dan saldo akan muncul setelah akun dibuat dan transaksi diposting." />
                ) : (
                  <div className="table-wrap table-cards">
                    <table className="data-table">
                      <thead><tr><th>Code</th><th>Name</th><th>Type</th><th>Subtype</th><th className="num">Balance</th></tr></thead>
                      <tbody>
                        {balances.map((b) => (
                          <tr key={b.account_id}>
                            <td data-label="Code">{b.code}</td>
                            <td data-label="Name">{b.name}</td>
                            <td data-label="Type">{b.account_type}</td>
                            <td data-label="Subtype">{b.account_subtype || "-"}</td>
                            <td data-label="Balance" className="num">{formatIDR(b.balance)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          ) : !errors.overview ? <EmptyState title="Belum ada data" detail="Overview finance belum tersedia." /> : null}
        </section>
      )}

      {tab === "transactions" && (
        <section className="panel">
          <div className="panel-head">
            <div><p className="panel-label">Transactions</p><h3>Daftar transaksi</h3></div>
            <div className="row-actions">
              <button className="btn btn-secondary btn-small" onClick={() => void loadTransactions()} disabled={loading.transactions}><ArrowClockwise size={15} aria-hidden="true" />Refresh</button>
              <button className="btn btn-secondary btn-small" onClick={() => setShowImport(true)} disabled={actionBusy}><FileXls size={15} aria-hidden="true" />Impor Excel</button>
              <button className="btn btn-primary btn-small" onClick={() => void openCreateForm()} disabled={actionBusy}><Plus size={15} aria-hidden="true" />Buat Draft</button>
            </div>
          </div>
          <div className="toolbar">
            <label className="input-icon">
              <MagnifyingGlass size={18} aria-hidden="true" />
              <input type="search" aria-label="Cari transaksi" placeholder="Cari referensi atau keterangan" value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
            <select className="control" aria-label="Filter status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">Semua status</option>
              {(["draft", "pending_approval", "approved", "posted", "rejected", "cancelled"] as const).map((v) => <option key={v} value={v}>{txStatusLabel(v)}</option>)}
            </select>
          </div>
          {errors.transactions && <ErrorState title="Gagal memuat transaksi" detail={errors.transactions} onRetry={loadTransactions} />}
          {loading.transactions ? <LoadingBlock label="Memuat transaksi..." /> : transactions.length === 0 && !errors.transactions ? (
            <EmptyState title="Belum ada transaksi" detail="Transaksi akan muncul setelah dibuat melalui workflow backend." />
          ) : transactions.length > 0 && visibleTransactions.length === 0 ? (
            <EmptyState icon={MagnifyingGlass} title="Tidak ada yang cocok" detail="Ubah kata kunci atau filter status." />
          ) : (
            <div className="table-wrap table-cards">
              <table className="data-table">
                <thead><tr><th>Ref</th><th>Date</th><th>Type</th><th>Description</th><th className="num">Amount</th><th>Status</th><th></th></tr></thead>
                <tbody>
                  {visibleTransactions.map((t) => (
                    <tr key={t.id}>
                      <td data-label="Ref" className="mono">{t.reference_no}</td>
                      <td data-label="Date">{fmtDateOnly(t.transaction_date)}</td>
                      <td data-label="Type">{txTypeLabel(t.transaction_type)}</td>
                      <td data-label="Description" className="truncate-cell" title={t.description}>{t.description}</td>
                      <td data-label="Amount" className="num">{formatIDR(t.amount)}</td>
                      <td data-label="Status"><StatusBadge status={t.status} /></td>
                      <td>
                        <div className="row-actions">
                          <button className="btn btn-ghost btn-small" onClick={() => void openTxDetail(t)}><Eye size={15} aria-hidden="true" />Detail</button>
                          {canManageFinance && t.status === "draft" && (
                            <>
                              <button className="btn btn-secondary btn-small" onClick={() => openEditForm(t)} disabled={actionBusy}><PencilSimple size={15} aria-hidden="true" />Edit</button>
                              <button className="btn btn-primary btn-small" onClick={() => onSubmit(t)} disabled={actionBusy}><PaperPlaneTilt size={15} aria-hidden="true" />Submit</button>
                            </>
                          )}
                          {canManageFinance && (t.status === "draft" || t.status === "pending_approval" || t.status === "approved") && (
                            <button className="btn btn-ghost btn-small" onClick={() => onCancel(t)} disabled={actionBusy}><Prohibit size={15} aria-hidden="true" />Cancel</button>
                          )}
                          {canManageFinance && t.status === "approved" && (
                            <button className="btn btn-primary btn-small" onClick={() => onPost(t)} disabled={actionBusy}><UploadSimple size={15} aria-hidden="true" />Post</button>
                          )}
                          {canManageFinance && t.status === "posted" && (
                            <button className="btn btn-danger btn-small" onClick={() => onReverse(t)} disabled={actionBusy}><ArrowCounterClockwise size={15} aria-hidden="true" />Reverse</button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === "approvals" && (
        <section className="panel">
          <div className="panel-head">
            <div><p className="panel-label">Approvals</p><h3>Transaksi menunggu persetujuan</h3></div>
            <button className="btn btn-secondary btn-small" onClick={() => void loadApprovals()} disabled={loading.approvals}><ArrowClockwise size={15} aria-hidden="true" />Refresh</button>
          </div>
          {errors.approvals && <ErrorState title="Gagal memuat approvals" detail={errors.approvals} onRetry={loadApprovals} />}
          {loading.approvals ? <LoadingBlock label="Memuat pending approvals..." /> : pending.length === 0 && !errors.approvals ? (
            <EmptyState title="Tidak ada pending approval" detail="Transaksi yang disubmit akan muncul di sini untuk diputuskan Owner." />
          ) : (
            <div className="table-wrap table-cards">
              <table className="data-table">
                <thead><tr><th>Ref</th><th>Type</th><th>Description</th><th>Source</th><th>Destination</th><th className="num">Amount</th><th>Aksi</th></tr></thead>
                <tbody>
                  {pending.map((t) => (
                    <tr key={t.id}>
                      <td data-label="Ref" className="mono">{t.reference_no}</td>
                      <td data-label="Type">{txTypeLabel(t.transaction_type)}</td>
                      <td data-label="Description" className="truncate-cell" title={t.description}>{t.description}</td>
                      <td data-label="Source" className="truncate-cell" title={accountLabel(t.source_account_id)}>{accountLabel(t.source_account_id)}</td>
                      <td data-label="Destination" className="truncate-cell" title={accountLabel(t.destination_account_id)}>{accountLabel(t.destination_account_id)}</td>
                      <td data-label="Amount" className="num">{formatIDR(t.amount)}</td>
                      <td data-label="Aksi">
                        <div className="row-actions">
                          <button className="btn btn-ghost btn-small" onClick={() => void openTxDetail(t)}><Eye size={15} aria-hidden="true" />Detail</button>
                          {canManageFinance && <button className="btn btn-primary btn-small" onClick={() => onApprove(t)} disabled={actionBusy}><Check size={15} aria-hidden="true" />Approve</button>}
                          {canManageFinance && <button className="btn btn-danger btn-small" onClick={() => onReject(t)} disabled={actionBusy}><X size={15} aria-hidden="true" />Reject</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted small mt-12">Approve/Reject memanggil API backend dan memerlukan konfirmasi. Reject wajib alasan. Tidak ada approval massal.</p>
        </section>
      )}

      {tab === "coa" && (
        <section className="panel">
          <div className="panel-head">
            <div><p className="panel-label">Chart of Accounts</p><h3>Daftar akun</h3></div>
            <div className="row-actions">
              <button className="btn btn-secondary btn-small" onClick={() => void loadCOA()} disabled={loading.coa}><ArrowClockwise size={15} aria-hidden="true" />Refresh</button>
              {isOwner && (
                <button
                  className="btn btn-primary btn-small"
                  onClick={() => { setAccountSaveError(null); setShowAccountForm(true); }}
                  disabled={loading.coa || accountSaveBusy}
                >
                  <Plus size={15} aria-hidden="true" />Tambah Akun
                </button>
              )}
            </div>
          </div>
          {errors.coa && <ErrorState title="Gagal memuat COA" detail={errors.coa} onRetry={loadCOA} />}
          {loading.coa ? <LoadingBlock label="Memuat chart of accounts..." /> : accounts.length === 0 && !errors.coa ? (
            <EmptyState title="Belum ada akun" detail="Chart of Accounts belum tersedia. Akun akan muncul setelah dibuat (tanpa seed data operasional)." />
          ) : (
            <div className="table-wrap table-cards">
              <table className="data-table">
                <thead><tr><th>Code</th><th>Name</th><th>Type</th><th>Subtype</th><th>Normal</th><th>Postable</th><th>Active</th></tr></thead>
                <tbody>
                  {accounts.map((a) => (
                    <tr key={a.id}>
                      <td data-label="Code" className="mono">{a.code}</td>
                      <td data-label="Name">{a.name}</td>
                      <td data-label="Type">{a.account_type}</td>
                      <td data-label="Subtype">{a.account_subtype || "-"}</td>
                      <td data-label="Normal">{a.normal_balance}</td>
                      <td data-label="Postable">{a.is_postable ? "Yes" : "No"}</td>
                      <td data-label="Active">{a.is_active ? "Active" : "Inactive"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === "journals" && (
        <section className="panel">
          <div className="panel-head">
            <div><p className="panel-label">Journals</p><h3>Jurnal posted (immutable)</h3></div>
            <button className="btn btn-secondary btn-small" onClick={() => void loadJournals()} disabled={loading.journals}><ArrowClockwise size={15} aria-hidden="true" />Refresh</button>
          </div>
          {errors.journals && <ErrorState title="Gagal memuat jurnal" detail={errors.journals} onRetry={loadJournals} />}
          {loading.journals ? <LoadingBlock label="Memuat jurnal..." /> : journals.length === 0 && !errors.journals ? (
            <EmptyState title="Belum ada jurnal" detail="Jurnal hanya dibuat saat transaksi diposting. Draft/pending/approved tidak menghasilkan jurnal." />
          ) : (
            <div className="table-wrap table-cards">
              <table className="data-table">
                <thead><tr><th>Entry No</th><th>Date</th><th>Source</th><th>Description</th><th className="num">Lines</th><th className="num">Debit</th><th className="num">Credit</th></tr></thead>
                <tbody>
                  {journals.map((j) => {
                    const debit = j.lines.reduce((s, l) => s + Number(l.debit_amount || 0), 0);
                    const credit = j.lines.reduce((s, l) => s + Number(l.credit_amount || 0), 0);
                    return (
                      <tr key={j.id}>
                        <td data-label="Entry No" className="mono">{j.entry_no}</td>
                        <td data-label="Date">{fmtDateOnly(j.entry_date)}</td>
                        <td data-label="Source">{j.source_type}</td>
                        <td data-label="Description" className="truncate-cell" title={j.description || ""}>{j.description || "-"}</td>
                        <td data-label="Lines" className="num">{j.lines.length}</td>
                        <td data-label="Debit" className="num">{formatIDR(debit)}</td>
                        <td data-label="Credit" className="num">{formatIDR(credit)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {selectedTx && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Detail transaksi" onClick={() => setSelectedTx(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="panel-head">
              <div>
                <p className="panel-label">Transaction Detail</p>
                <h3>{selectedTx.reference_no}</h3>
              </div>
              <button className="btn btn-ghost btn-small" onClick={() => setSelectedTx(null)}><X size={15} aria-hidden="true" />Tutup</button>
            </div>
            {detailLoading ? (
              <LoadingBlock label="Memuat detail transaksi..." />
            ) : detailError ? (
              <ErrorState title="Gagal memuat detail transaksi" detail={detailError} onRetry={() => void openTxDetail(selectedTx)} />
            ) : (
              <>
                <div className="detail-grid">
                  <DetailRow label="Reference" value={<span className="mono">{selectedTx.reference_no}</span>} />
                  <DetailRow label="Type" value={txTypeLabel(selectedTx.transaction_type)} />
                  <DetailRow label="Status" value={<StatusBadge status={selectedTx.status} />} />
                  <DetailRow label="Amount" value={formatIDR(selectedTx.amount)} />
                  <DetailRow label="Description" value={selectedTx.description} />
                  <DetailRow label="Source account" value={accountLabel(selectedTx.source_account_id)} />
                  <DetailRow label="Destination account" value={accountLabel(selectedTx.destination_account_id)} />
                  <DetailRow label="Transaction date" value={fmtDateOnly(selectedTx.transaction_date)} />
                  <DetailRow label="Created at" value={fmtDate(selectedTx.created_at)} />
                  <DetailRow label="Created by (actor)" value={<span className="mono">{shortID(selectedTx.created_by_user_id)}</span>} />
                  <DetailRow label="Submitted by" value={<span className="mono">{shortID(selectedTx.submitted_by_user_id)}</span>} />
                  <DetailRow label="Approved by" value={<span className="mono">{shortID(selectedTx.approved_by_user_id)}</span>} />
                  <DetailRow label="Posted by" value={<span className="mono">{shortID(selectedTx.posted_by_user_id)}</span>} />
                  <DetailRow label="Rejection reason" value={selectedTx.rejection_reason || "-"} />
                  <DetailRow label="Cancel reason" value={selectedTx.cancel_reason || "-"} />
                </div>
                {canManageFinance && (selectedTx.status === "pending_approval" || selectedTx.status === "draft" || selectedTx.status === "approved") && (
                  <div className="row-actions mt-16">
                    {selectedTx.status === "pending_approval" && (
                      <>
                        <button className="btn btn-primary" onClick={() => onApprove(selectedTx)} disabled={actionBusy}><Check size={15} aria-hidden="true" />Approve</button>
                        <button className="btn btn-danger" onClick={() => onReject(selectedTx)} disabled={actionBusy}><X size={15} aria-hidden="true" />Reject</button>
                      </>
                    )}
                    {(selectedTx.status === "draft" || selectedTx.status === "pending_approval" || selectedTx.status === "approved") && (
                      <button className="btn btn-ghost" onClick={() => onCancel(selectedTx)} disabled={actionBusy}><Prohibit size={15} aria-hidden="true" />Cancel</button>
                    )}
                  </div>
                )}
                {canManageFinance && selectedTx.status === "approved" && (
                  <div className="row-actions mt-16">
                    <button className="btn btn-primary" onClick={() => onPost(selectedTx)} disabled={actionBusy}><UploadSimple size={15} aria-hidden="true" />Post</button>
                  </div>
                )}
                {canManageFinance && selectedTx.status === "posted" && (
                  <div className="row-actions mt-16">
                    <button className="btn btn-danger" onClick={() => onReverse(selectedTx)} disabled={actionBusy}><ArrowCounterClockwise size={15} aria-hidden="true" />Reverse</button>
                  </div>
                )}
                <p className="subsection-title">Jurnal</p>
                {detailJournals.length === 0 ? (
                  <EmptyState title="Belum ada jurnal" detail="Jurnal dibuat hanya setelah transaksi diposting." />
                ) : (
                  detailJournals.map((j) => <JournalCard key={j.id} journal={j} accountLabel={accountLabel} />)
                )}
                <p className="subsection-title">Riwayat approval</p>
                <ApprovalHistory items={detailApprovals} />
              </>
            )}
          </div>
        </div>
      )}

      {showImport && (
        <ImportModal
          onClose={() => setShowImport(false)}
          onImported={(created) => {
            setShowImport(false);
            setActionMsg({ tone: "ok", text: `${created} draft dibuat dari Excel. Submit dan approve seperti biasa.` });
            void refreshWorkflowData();
          }}
        />
      )}

      {draftForm && (
        <TransactionFormModal
          accounts={accounts}
          initial={draftForm.mode === "edit" ? (draftForm.tx ?? null) : null}
          busy={actionBusy}
          error={actionMsg && actionMsg.tone === "err" ? actionMsg.text : null}
          onClose={() => setDraftForm(null)}
          onSubmit={submitDraftForm}
        />
      )}

      {showAccountForm && isOwner && (
        <AccountFormModal
          busy={accountSaveBusy}
          error={accountSaveError}
          onClose={() => { if (!accountSaveBusy) { setShowAccountForm(false); setAccountSaveError(null); } }}
          onSubmit={submitAccountForm}
        />
      )}

      {confirmAction && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Konfirmasi aksi" onClick={() => !actionBusy && setConfirmAction(null)}>
          <div className="modal-card modal-card-small" onClick={(e) => e.stopPropagation()}>
            <div className="panel-head">
              <div>
                <p className="panel-label">Konfirmasi</p>
                <h3>{CONFIRM_TITLE[confirmAction.kind]}</h3>
              </div>
            </div>
            <p className="muted">
              <strong>{confirmAction.tx.reference_no}</strong> — {confirmAction.tx.description} ({formatIDR(confirmAction.tx.amount)})
            </p>
            {confirmAction.kind === "reject" && (
              <label className="field">
                <span>Alasan penolakan (wajib)</span>
                <textarea className="input textarea" value={actionNote} onChange={(e) => setActionNote(e.target.value)} placeholder="Tulis alasan penolakan..." rows={3} maxLength={1000} />
              </label>
            )}
            {confirmAction.kind === "reverse" && (
              <label className="field">
                <span>Alasan pembalikan (wajib)</span>
                <textarea className="input textarea" value={actionNote} onChange={(e) => setActionNote(e.target.value)} placeholder="Tulis alasan pembalikan..." rows={3} maxLength={500} />
              </label>
            )}
            {(confirmAction.kind === "post" && confirmAction.tx.transaction_type === "adjustment") && (
              <label className="field">
                <span>Alasan penyesuaian (wajib)</span>
                <textarea className="input textarea" value={actionNote} onChange={(e) => setActionNote(e.target.value)} placeholder="Tulis alasan penyesuaian..." rows={3} />
              </label>
            )}
            {confirmAction.kind === "cancel" && (
              <label className="field">
                <span>Catatan pembatalan (opsional)</span>
                <textarea className="input textarea" value={actionNote} onChange={(e) => setActionNote(e.target.value)} placeholder="Catatan opsional..." rows={3} />
              </label>
            )}
            {actionMsg && actionMsg.tone === "err" && <div className="notice notice-error">{actionMsg.text}</div>}
            <div className="row-actions mt-16">
              <button className="btn btn-secondary" onClick={() => setConfirmAction(null)} disabled={actionBusy}>Batal</button>
              <button
                className={`btn ${confirmAction.kind === "reject" ? "btn-danger" : "btn-primary"}`}
                onClick={() => void submitConfirm()}
                disabled={actionBusy || ((confirmAction.kind === "reject" || confirmAction.kind === "reverse" || (confirmAction.kind === "post" && confirmAction.tx.transaction_type === "adjustment")) && !actionNote.trim())}
              >
                {actionBusy ? "Memproses..." : CONFIRM_BUTTON[confirmAction.kind]}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
