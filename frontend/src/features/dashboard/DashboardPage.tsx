import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../../lib/auth/AuthContext";
import { EmptyState, ErrorState } from "../../components/feedback/States";
import { fetchExecutiveDashboard } from "../../lib/api/dashboard";
import { fetchPendingApprovals, fetchTransactions, formatIDR, txStatusLabel, txTypeLabel, type FinancialTransaction } from "../../lib/api/finance";
import { ApiError, NetworkError } from "../../lib/api/client";
import type { ExecutiveDashboardResponse } from "../../types/api";
import { isOwnerRole, isManagementRole, roleLabel } from "../../lib/auth/roles";

function isValueWidget(v: unknown): v is { status?: string; value?: unknown; currency?: string } {
  return !!v && typeof v === "object" && "value" in (v as Record<string, unknown>);
}

function formatMoneyWidget(widget: unknown): string {
  if (!isValueWidget(widget)) return "Rp 0,00";
  const val = widget.value;
  if (val === null || val === undefined || val === "") return "Rp 0,00";
  return formatIDR(String(val));
}

function widgetBadge(widget: unknown): string {
  if (!widget || typeof widget !== "object") return "Belum tersedia";
  const status = (widget as { status?: unknown }).status;
  if (status === "empty" || status === "unavailable" || status === "not_available") return "Belum tersedia";
  if (status === "ok" || status === "ready") return "Terhubung";
  return "Belum tersedia";
}

function KpiCard({ title, subtitle, widget }: { title: string; subtitle: string; widget: unknown }) {
  return (
    <div className="panel kpi-card">
      <div className="panel-head">
        <div>
          <p className="panel-label">{title}</p>
          <h3 className="kpi-value">{formatMoneyWidget(widget)}</h3>
        </div>
        <span className="empty-badge">{widgetBadge(widget)}</span>
      </div>
      <p className="muted small">{subtitle}</p>
    </div>
  );
}

function LoadingBlock({ label }: { label: string }) {
  return (
    <div className="state-card" style={{ marginTop: 8 }}>
      <div className="spinner" aria-hidden="true" />
      <p>{label}</p>
    </div>
  );
}

function errMessage(err: unknown): { msg: string; kind: "generic" | "forbidden" | "rate" | "network" | "server" } {
  if (err instanceof NetworkError) return { kind: "network", msg: "Tidak dapat terhubung ke server. Periksa koneksi/backend lalu coba lagi." };
  if (err instanceof ApiError) {
    if (err.status === 401) return { kind: "generic", msg: "Sesi berakhir." };
    if (err.status === 403) return { kind: "forbidden", msg: "Akses ke dashboard ditolak oleh backend." };
    if (err.status === 429) return { kind: "rate", msg: err.retryAfterSeconds ? `Terlalu banyak permintaan. Coba lagi dalam ${err.retryAfterSeconds} detik.` : "Terlalu banyak permintaan. Coba lagi sebentar lagi." };
    if (err.status >= 500) return { kind: "server", msg: "Server sedang mengalami gangguan. Coba lagi sebentar." };
    return { kind: "generic", msg: err.detail || "Gagal memuat dashboard." };
  }
  return { kind: "network", msg: "Tidak dapat terhubung ke server. Periksa koneksi/backend lalu coba lagi." };
}

export function DashboardPage() {
  const { user, status, markSessionExpired } = useAuth();
  const isOwner = isOwnerRole(user?.role);
  const isManagement = isManagementRole(user?.role);

  const [data, setData] = useState<ExecutiveDashboardResponse | null>(null);
  const [recentTx, setRecentTx] = useState<FinancialTransaction[]>([]);
  const [pending, setPending] = useState<FinancialTransaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [errorKind, setErrorKind] = useState<"generic" | "forbidden" | "rate" | "network" | "server">("generic");
  const [detailError, setDetailError] = useState<string | null>(null);

  const load = useCallback(async () => {
    // Jangan panggil API sebelum bootstrap auth selesai. Ini mencegah fetch
    // anonymous/double-load saat peran belum diketahui.
    if (status !== "authenticated") return;
    setLoading(true);
    setError(null);
    setDetailError(null);
    setErrorKind("generic");
    try {
      const res = await fetchExecutiveDashboard();
      setData(res);

      if (isOwner) {
        // Owner-only detail lists (backend enforces). Management must not see transaction details.
        const [txRes, pendingRes] = await Promise.allSettled([fetchTransactions(), fetchPendingApprovals()]);
        if (txRes.status === "fulfilled") setRecentTx(txRes.value.slice(0, 8));
        else if (txRes.reason instanceof ApiError && txRes.reason.status === 401) { markSessionExpired(); return; }
        else setDetailError("Sebagian data transaksi tidak dapat dimuat.");

        if (pendingRes.status === "fulfilled") setPending(pendingRes.value.slice(0, 8));
        else if (pendingRes.reason instanceof ApiError && pendingRes.reason.status === 401) { markSessionExpired(); return; }
        else setDetailError((p) => p || "Sebagian data approval tidak dapat dimuat.");
      } else {
        setRecentTx([]);
        setPending([]);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) { markSessionExpired("Sesi Anda berakhir. Silakan login kembali."); return; }
      const e = errMessage(err);
      setErrorKind(e.kind);
      setError(e.msg);
    } finally {
      setLoading(false);
    }
  }, [isOwner, markSessionExpired, status]);

  useEffect(() => {
    if (status === "authenticated") void load();
  }, [load, status]);

  const widgets = data?.widgets;
  const pendingCount = typeof widgets?.pending_approvals?.count === "number" ? widgets.pending_approvals.count : pending.length;

  return (
    <div className="page-stack">
      <section className="page-intro panel">
        <div>
          <p className="eyebrow">USA Squad × Myosotis Tech Hub</p>
          <h2>Owner Dashboard</h2>
          <p className="muted">
            Ringkasan finansial berasal dari backend (jurnal posted). Tidak ada angka palsu, tidak ada data historis/dummy.
          </p>
        </div>
        <div className="intro-meta">
          <div className="meta-box">
            <span className="meta-label">Akses</span>
            <strong>{isOwner ? "Owner (penuh)" : isManagement ? "Management (agregat read-only)" : roleLabel(user?.role)}</strong>
          </div>
          <div className="meta-box">
            <span className="meta-label">Status data</span>
            <strong>{loading ? "Memuat..." : data ? "Terhubung (API)" : "Belum tersedia"}</strong>
          </div>
        </div>
      </section>

      {!isOwner && isManagement && (
        <div className="notice notice-info">
          Tampilan dibatasi untuk peran <strong>Management</strong> (Executive Dashboard agregat saja). Detail transaksi/approval finance tidak ditampilkan.
        </div>
      )}

      {error && !loading && (
        <ErrorState
          title={errorKind === "forbidden" ? "Akses ditolak" : errorKind === "network" ? "Backend tidak terjangkau" : errorKind === "server" ? "Gangguan server" : errorKind === "rate" ? "Terlalu banyak permintaan" : "Gagal memuat dashboard"}
          detail={error}
          onRetry={load}
        />
      )}

      {loading ? (
        <LoadingBlock label="Memuat ringkasan dashboard..." />
      ) : data ? (
        <>
          <section className="kpi-grid">
            <KpiCard title="Total Cash on Hand" subtitle="Saldo kas (posted ledger)." widget={widgets?.total_cash_on_hand ?? widgets?.total_saldo} />
            <KpiCard title="Total Bank Balance" subtitle="Saldo bank (posted ledger)." widget={widgets?.total_bank_balance} />
            <KpiCard title="Total Cash & Cash Equivalents" subtitle="Kas + bank (posted ledger)." widget={widgets?.total_cash_and_cash_equivalents ?? widgets?.total_saldo} />
            <KpiCard title="Accounts Receivable" subtitle="Piutang (posted ledger)." widget={widgets?.accounts_receivable} />
            <KpiCard title="Accounts Payable" subtitle="Kewajiban/hutang (posted ledger)." widget={widgets?.accounts_payable ?? widgets?.kewajiban} />
            <KpiCard title="Total Income" subtitle="Pemasukan (posted)." widget={widgets?.pemasukan} />
            <KpiCard title="Total Expense" subtitle="Pengeluaran (posted)." widget={widgets?.pengeluaran} />
            <KpiCard title="Net Cashflow" subtitle="Income - expense (posted)." widget={widgets?.cashflow} />
          </section>

          <section className="dashboard-grid">
            <div className="panel">
              <div className="panel-head">
                <div>
                  <p className="panel-label">Pending Approvals</p>
                  <h3>Menunggu persetujuan Owner</h3>
                </div>
                <span className="empty-badge">{pendingCount > 0 ? `${pendingCount} item` : "Kosong"}</span>
              </div>
              {!isOwner ? (
                <p className="muted">Ringkasan agregat: {pendingCount} pending approval. Detail hanya untuk Owner.</p>
              ) : pending.length === 0 ? (
                <EmptyState title="Belum ada approval pending" detail="Transaksi yang menunggu persetujuan akan muncul di sini." />
              ) : (
                <div className="simple-list-wrap">
                  <ul className="simple-list">
                    {pending.map((t) => (
                      <li key={t.id}><strong>{t.reference_no}</strong> — {t.description} ({formatIDR(t.amount)})</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            <div className="panel">
              <div className="panel-head">
                <div>
                  <p className="panel-label">Recent Transactions</p>
                  <h3>Transaksi terbaru</h3>
                </div>
                <span className="empty-badge">{isOwner ? (recentTx.length > 0 ? "Terhubung" : "Kosong") : "Terbatas"}</span>
              </div>
              {!isOwner ? (
                <EmptyState title="Detail transaksi disembunyikan" detail="Management hanya melihat ringkasan agregat pada dashboard ini." />
              ) : recentTx.length === 0 ? (
                <EmptyState title="Belum ada transaksi" detail="Transaksi yang dibuat akan muncul di sini (data dari backend)." />
              ) : (
                <div className="simple-list-wrap">
                  <ul className="simple-list">
                    {recentTx.map((t) => (
                      <li key={t.id}>
                        <strong>{t.reference_no}</strong> · {txTypeLabel(t.transaction_type)} · {formatIDR(t.amount)} · <span className="muted">{txStatusLabel(t.status)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </section>

          {detailError && <div className="notice notice-warn">{detailError}</div>}

          {data?.notes && data.notes.length > 0 && (
            <div className="panel">
              <p className="panel-label">Catatan Sistem</p>
              <ul className="simple-list">
                {data.notes.map((n, i) => <li key={`${i}-${n}`}>{n}</li>)}
              </ul>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
