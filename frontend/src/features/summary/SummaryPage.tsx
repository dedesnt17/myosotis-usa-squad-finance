import { ArrowsLeftRight, Coins, CreditCard, HandCoins, Receipt, Wallet } from "@phosphor-icons/react";
import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { CHART_BLUE, CHART_RED, ChartCard, DonutChart, MonthlyTrend } from "../../components/charts/Charts";
import { ErrorState } from "../../components/feedback/States";
import { MetricCard } from "../../components/ui/MetricCard";
import { formatIDR } from "../../lib/api/finance";
import { fetchPublicSummary, type PublicSummary } from "../../lib/api/summary";

const monthName = (value: string) =>
  new Date(`${value}-01T00:00:00`).toLocaleDateString("id-ID", { month: "short", year: "2-digit" });

export function SummaryPage() {
  const token = useLocation().hash.slice(1);
  const [data, setData] = useState<PublicSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    setData(null);
    try {
      if (!token) throw new Error("Link tidak berlaku. Minta link baru ke Owner.");
      setData(await fetchPublicSummary(token));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gagal memuat ringkasan.");
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <main className="summary-page page-stack">
      <header className="page-heading">
        <div>
          <h2>Ringkasan keuangan</h2>
          <p>Myosotis × USA Squad{data && ` · per ${new Date(`${data.as_of}T00:00:00`).toLocaleDateString("id-ID", { dateStyle: "long" })}`}</p>
        </div>
      </header>
      {error && <ErrorState title="Tidak bisa dibuka" detail={error} onRetry={load} />}
      {!data && !error && <div className="skeleton" style={{ height: 260 }} role="status"><span className="sr-only">Memuat ringkasan...</span></div>}
      {data && (
        <>
          <section className="kpi-grid" aria-label="Metrik utama">
            <MetricCard highlight icon={Wallet} label="Uang tersedia" note="Kas + bank" value={formatIDR(data.total_cash_and_cash_equivalents)} />
            <MetricCard icon={Coins} tone="blue" label="Total pemasukan" note="Seluruh periode" value={formatIDR(data.total_income)} />
            <MetricCard icon={CreditCard} tone="red" label="Total pengeluaran" note="Seluruh periode" value={formatIDR(data.total_expense)} />
            <MetricCard icon={ArrowsLeftRight} label="Selisih" note="Pemasukan dikurangi pengeluaran" value={formatIDR(data.net_cashflow)} />
            <MetricCard icon={HandCoins} label="Piutang" note="Belum diterima" value={formatIDR(data.accounts_receivable)} />
            <MetricCard icon={Receipt} label="Kewajiban" note="Belum dibayar" value={formatIDR(data.accounts_payable)} />
          </section>
          <div className="chart-grid">
            <ChartCard span={8} title="Tren bulanan" description="Pemasukan dan pengeluaran per bulan">
              <MonthlyTrend data={data.monthly.map((m) => ({ name: monthName(m.month), income: Number(m.income), expense: Number(m.expense) }))} />
            </ChartCard>
            <ChartCard span={4} title="Posisi uang" description="Porsi tunai dan bank">
              <DonutChart label="Grafik posisi uang" data={[
                { name: "Tunai", value: Number(data.cash_on_hand), color: CHART_RED },
                { name: "Bank", value: Number(data.bank_balance), color: CHART_BLUE },
              ]} />
            </ChartCard>
          </div>
          <p className="muted small">Angka hanya dari transaksi yang sudah diposting. Halaman ini hanya untuk dilihat.</p>
        </>
      )}
    </main>
  );
}
