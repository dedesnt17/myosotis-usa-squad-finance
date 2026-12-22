import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowsLeftRight, Bank, Clock, Coins, CreditCard, HandCoins, Info, Money, Receipt, ShieldCheck, Wallet, WarningCircle } from "@phosphor-icons/react";
import { LineAreaChart, ChartCard, DonutChart, CHART_BLACK, CHART_BLUE, CHART_GRAY, CHART_RED } from "../../components/charts/Charts";
import { MetricCard } from "../../components/ui/MetricCard";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useAuth } from "../../lib/auth/AuthContext";
import { EmptyState, ErrorState } from "../../components/feedback/States";
import { fetchExecutiveDashboard } from "../../lib/api/dashboard";
import { fetchPendingApprovals, fetchTransactions, formatIDR, txTypeLabel, type FinancialTransaction } from "../../lib/api/finance";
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

function widgetNumber(widget: unknown): number {
  if (!isValueWidget(widget)) return 0;
  const n = Number(widget.value);
  return Number.isFinite(n) ? n : 0;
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
  const [recentAll, setRecentAll] = useState<FinancialTransaction[]>([]);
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
        if (txRes.status === "fulfilled") setRecentAll(txRes.value);
        else if (txRes.reason instanceof ApiError && txRes.reason.status === 401) { markSessionExpired(); return; }
        else setDetailError("Sebagian data transaksi tidak dapat dimuat.");

        if (pendingRes.status === "fulfilled") setPending(pendingRes.value.slice(0, 8));
        else if (pendingRes.reason instanceof ApiError && pendingRes.reason.status === 401) { markSessionExpired(); return; }
        else setDetailError((p) => p || "Sebagian data approval tidak dapat dimuat.");
      } else {
        setRecentAll([]);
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

  const recentTx = recentAll.slice(0, 8);
  const widgets = data?.widgets;
  const pendingCount = typeof widgets?.pending_approvals?.count === "number" ? widgets.pending_approvals.count : pending.length;

  const statusData = useMemo(() => {
    const count = (...list: string[]) => recentAll.filter((t) => list.includes(t.status)).length;
    return [
      { name: "Posted", value: count("posted"), color: CHART_BLUE },
      { name: "Approved", value: count("approved"), color: CHART_BLACK },
      { name: "Pending", value: count("pending_approval"), color: "#c18a22" },
      { name: "Draft", value: count("draft"), color: CHART_GRAY },
      { name: "Ditolak/batal", value: count("rejected", "cancelled"), color: CHART_RED },
    ].filter((d) => d.value > 0);
  }, [recentAll]);

  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <h2>Halo, {user?.display_name || "tim"}</h2>
          <p>Ringkasan keuangan dari jurnal yang sudah diposting.</p>
        </div>
        <div className="chip-row">
          <span className="chip"><ShieldCheck size={15} aria-hidden="true" /><span>{isOwner ? "Owner (penuh)" : isManagement ? "Management (agregat read-only)" : roleLabel(user?.role)}</span></span>
          <span className="chip"><ArrowsLeftRight size={15} aria-hidden="true" /><span>{loading ? "Memuat..." : data ? "Terhubung (API)" : "Belum tersedia"}</span></span>
        </div>
      </header>

      {!isOwner && isManagement && (
        <div className="notice notice-info">
          <Info size={18} aria-hidden="true" />
          <div>Peran <strong>Management</strong> hanya melihat ringkasan agregat. Detail transaksi dan approval tidak ditampilkan.</div>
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
        <div className="kpi-grid" role="status">
          <span className="sr-only">Memuat ringkasan dashboard...</span>
          {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <div key={i} className="skeleton" style={{ height: 128 }} />)}
        </div>
      ) : data ? (
        <>
          <section className="kpi-grid" aria-label="Metrik utama">
            <MetricCard highlight icon={Wallet} label="Kas & setara kas" note="Kas + bank" value={formatMoneyWidget(widgets?.total_cash_and_cash_equivalents ?? widgets?.total_saldo)} />
            <MetricCard icon={Coins} tone="blue" label="Total pemasukan" note="Posted" value={formatMoneyWidget(widgets?.pemasukan)} />
            <MetricCard icon={CreditCard} tone="red" label="Total pengeluaran" note="Posted" value={formatMoneyWidget(widgets?.pengeluaran)} />
            <MetricCard icon={ArrowsLeftRight} label="Arus kas bersih" note="Pemasukan dikurangi pengeluaran" value={formatMoneyWidget(widgets?.cashflow)} />
            <MetricCard icon={Money} label="Kas tunai" note="Saldo kas" value={formatMoneyWidget(widgets?.total_cash_on_hand ?? widgets?.total_saldo)} />
            <MetricCard icon={Bank} label="Saldo bank" note="Saldo rekening" value={formatMoneyWidget(widgets?.total_bank_balance)} />
            <MetricCard icon={HandCoins} label="Piutang" note="Belum diterima" value={formatMoneyWidget(widgets?.accounts_receivable)} />
            <MetricCard icon={Receipt} label="Kewajiban" note="Belum dibayar" value={formatMoneyWidget(widgets?.accounts_payable ?? widgets?.kewajiban)} />
          </section>

          <div className="chart-grid">
            <ChartCard span={8} title="Arus kas" description="Pemasukan, pengeluaran, dan selisihnya">
              <LineAreaChart label="Grafik arus kas" data={[
                { name: "Pemasukan", value: widgetNumber(widgets?.pemasukan), color: CHART_BLUE },
                { name: "Pengeluaran", value: widgetNumber(widgets?.pengeluaran), color: CHART_RED },
                { name: "Bersih", value: widgetNumber(widgets?.cashflow), color: CHART_BLACK },
              ]} />
            </ChartCard>
            <ChartCard span={4} title="Posisi kas" description="Porsi tunai dan bank">
              <DonutChart label="Grafik posisi kas" data={[
                { name: "Tunai", value: widgetNumber(widgets?.total_cash_on_hand), color: CHART_RED },
                { name: "Bank", value: widgetNumber(widgets?.total_bank_balance), color: CHART_BLUE },
              ]} />
            </ChartCard>
            <ChartCard span={isOwner ? 6 : 8} title="Piutang vs kewajiban" description="Posisi yang belum diselesaikan">
              <LineAreaChart label="Grafik piutang dan kewajiban" data={[
                { name: "Piutang", value: widgetNumber(widgets?.accounts_receivable), color: CHART_BLUE },
                { name: "Kewajiban", value: widgetNumber(widgets?.accounts_payable ?? widgets?.kewajiban), color: CHART_RED },
              ]} />
            </ChartCard>
            {isOwner ? (
              <ChartCard span={6} title="Status transaksi" description="Jumlah transaksi per status">
                <DonutChart label="Grafik status transaksi" data={statusData} format={(v) => `${v} transaksi`} />
              </ChartCard>
            ) : (
              <ChartCard span={4} title="Pending approval" description="Menunggu keputusan Owner">
                <div className="chart-body"><p className="kpi-value">{pendingCount} transaksi</p></div>
              </ChartCard>
            )}

            <section className="panel col-6">
              <div className="panel-head">
                <h3>Menunggu persetujuan</h3>
                <span className="status-pill pill-warn"><Clock size={13} weight="fill" aria-hidden="true" />{pendingCount} item</span>
              </div>
              {!isOwner ? (
                <p className="muted">Ringkasan agregat: {pendingCount} pending approval. Detail hanya untuk Owner.</p>
              ) : pending.length === 0 ? (
                <EmptyState icon={Clock} title="Tidak ada yang menunggu" detail="Transaksi yang disubmit untuk persetujuan muncul di sini." />
              ) : (
                <ul className="simple-list">
                  {pending.map((t) => (
                    <li key={t.id}>
                      <div className="list-main"><strong className="mono">{t.reference_no}</strong><div className="muted small">{t.description}</div></div>
                      <span className="list-amount">{formatIDR(t.amount)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel col-6">
              <div className="panel-head"><h3>Transaksi terbaru</h3></div>
              {!isOwner ? (
                <EmptyState icon={ShieldCheck} title="Detail transaksi disembunyikan" detail="Management hanya melihat ringkasan agregat." />
              ) : recentTx.length === 0 ? (
                <EmptyState icon={Receipt} title="Belum ada transaksi" detail="Buat draft pertama di Finance center." />
              ) : (
                <ul className="simple-list">
                  {recentTx.map((t) => (
                    <li key={t.id}>
                      {t.transaction_type === "income" ? <ArrowDown size={18} aria-hidden="true" /> : t.transaction_type === "expense" ? <ArrowUp size={18} aria-hidden="true" /> : <ArrowsLeftRight size={18} aria-hidden="true" />}
                      <div className="list-main"><strong className="mono">{t.reference_no}</strong><div className="muted small">{txTypeLabel(t.transaction_type)}</div></div>
                      <span className="list-amount">{formatIDR(t.amount)}</span>
                      <StatusBadge status={t.status} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          {detailError && <div className="notice notice-warn"><WarningCircle size={18} aria-hidden="true" />{detailError}</div>}
        </>
      ) : null}
    </div>
  );
}
