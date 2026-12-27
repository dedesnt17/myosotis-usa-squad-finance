import { ChartDonut, ChartLine } from "@phosphor-icons/react";
import { useId, type ReactNode } from "react";
import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatIDR } from "../../lib/api/finance";
import { EmptyState } from "../feedback/States";

/** Chart hanya memvisualkan angka yang sudah dihitung backend. */
export type ChartDatum = { name: string; value: number; color: string };

export const CHART_RED = "#bd1a2d";
export const CHART_BLUE = "#174a7e";
export const CHART_BLACK = "#24262b";
export const CHART_GRAY = "#b9bdc6";

const compact = new Intl.NumberFormat("id-ID", { notation: "compact", maximumFractionDigits: 1 });
const axisProps = { tickLine: false, axisLine: false, tick: { fill: "#62666e", fontSize: 11 } };

export function ChartCard({ title, description, span, children }: { title: string; description: string; span: 4 | 6 | 8; children: ReactNode }) {
  return (
    <section className={`panel chart-card col-${span}`}>
      <div className="panel-head">
        <div>
          <h3>{title}</h3>
          <p className="panel-label">{description}</p>
        </div>
      </div>
      {children}
    </section>
  );
}

type TipProps = { active?: boolean; payload?: { payload: ChartDatum }[]; format: (v: number) => string };

function ChartTooltip({ active, payload, format }: TipProps) {
  const item = payload?.[0]?.payload;
  if (!active || !item) return null;
  return (
    <div className="chart-tooltip">
      {item.name}
      <strong>{format(item.value)}</strong>
    </div>
  );
}

function summary(data: ChartDatum[], format: (v: number) => string): string {
  return data.map((d) => `${d.name}: ${format(d.value)}`).join("; ");
}

export function LineAreaChart({ label, data }: { label: string; data: ChartDatum[] }) {
  const gradientId = useId();
  if (!data.some((d) => d.value !== 0)) {
    return <div className="chart-body"><EmptyState icon={ChartLine} title="Belum ada angka untuk digambar" detail="Grafik muncul setelah ada transaksi yang diposting." /></div>;
  }
  return (
    <div className="chart-body" role="img" aria-label={`${label}. ${summary(data, formatIDR)}`}>
      <ResponsiveContainer width="100%" height={260}>
        <AreaChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={CHART_BLUE} stopOpacity={0.22} />
              <stop offset="100%" stopColor={CHART_BLUE} stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#eceef1" vertical={false} />
          <XAxis dataKey="name" {...axisProps} interval={0} padding={{ left: 28, right: 28 }} tickFormatter={(v: string) => (data.length > 4 && v.length > 14 ? `${v.slice(0, 13)}…` : v)} />
          <YAxis width={54} {...axisProps} tickFormatter={(v: number) => compact.format(v)} />
          <Tooltip cursor={{ stroke: CHART_GRAY, strokeDasharray: "3 3" }} content={<ChartTooltip format={formatIDR} />} />
          <Area type="monotone" dataKey="value" stroke={CHART_BLUE} strokeWidth={2.5} fill={`url(#${gradientId})`} isAnimationActive={false}
            dot={({ cx, cy, index, payload }) => <circle key={index} cx={cx} cy={cy} r={4.5} fill={(payload as ChartDatum).color} stroke="#fff" strokeWidth={2} />} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DonutChart({ label, data, format = formatIDR }: { label: string; data: ChartDatum[]; format?: (v: number) => string }) {
  // Porsi hanya bermakna untuk nilai positif.
  const total = data.reduce((sum, d) => sum + Math.max(d.value, 0), 0);
  if (total <= 0 || data.some((d) => d.value < 0)) {
    return <div className="chart-body"><EmptyState icon={ChartDonut} title="Komposisi belum tersedia" detail="Belum ada nilai positif untuk dibandingkan." /></div>;
  }
  return (
    <>
      <div className="chart-body" role="img" aria-label={`${label}. ${summary(data, format)}`}>
        <ResponsiveContainer width="100%" height={220}>
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius={62} outerRadius={92} paddingAngle={2} isAnimationActive={false}>
              {data.map((d) => <Cell key={d.name} fill={d.color} />)}
            </Pie>
            <Tooltip content={<ChartTooltip format={format} />} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="chart-legend">
        {data.map((d) => (
          <li key={d.name}>
            <i style={{ background: d.color }} />
            {d.name} <b>{Math.round((d.value / total) * 100)}%</b>
          </li>
        ))}
      </ul>
    </>
  );
}

/** Tren bulanan dua seri: pemasukan dan pengeluaran. */
export function MonthlyTrend({ data }: { data: { name: string; income: number; expense: number }[] }) {
  if (!data.length) {
    return <div className="chart-body"><EmptyState icon={ChartLine} title="Belum ada angka untuk digambar" detail="Grafik muncul setelah ada transaksi yang diposting." /></div>;
  }
  const text = data.map((d) => `${d.name}: pemasukan ${formatIDR(d.income)}, pengeluaran ${formatIDR(d.expense)}`).join("; ");
  return (
    <>
      <div className="chart-body" role="img" aria-label={`Tren bulanan. ${text}`}>
        <ResponsiveContainer width="100%" height={260}>
          <AreaChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#eceef1" vertical={false} />
            <XAxis dataKey="name" {...axisProps} padding={{ left: 16, right: 16 }} />
            <YAxis width={54} {...axisProps} tickFormatter={(v: number) => compact.format(v)} />
            <Tooltip formatter={(v) => formatIDR(Number(v))} />
            <Area type="monotone" dataKey="income" name="Pemasukan" stroke={CHART_BLUE} strokeWidth={2.5} fill={CHART_BLUE} fillOpacity={0.12} isAnimationActive={false} />
            <Area type="monotone" dataKey="expense" name="Pengeluaran" stroke={CHART_RED} strokeWidth={2.5} fill={CHART_RED} fillOpacity={0.1} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <ul className="chart-legend">
        <li><i style={{ background: CHART_BLUE }} />Pemasukan</li>
        <li><i style={{ background: CHART_RED }} />Pengeluaran</li>
      </ul>
    </>
  );
}
