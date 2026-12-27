import { API_BASE_URL } from "../config/env";

/** Unduh PDF laporan. Rentang kosong = seluruh data sampai hari ini. */
export async function downloadFinanceReport(start?: string, end?: string): Promise<void> {
  const query = new URLSearchParams();
  if (start) query.set("start", start);
  if (end) query.set("end", end);
  const res = await fetch(`${API_BASE_URL}/api/v1/reports/finance.pdf?${query}`, { credentials: "include" }).catch(() => null);
  if (!res?.ok) {
    throw new Error(
      res?.status === 403 ? "Laporan hanya untuk Owner."
        : res?.status === 401 ? "Sesi habis. Silakan login kembali."
          : res?.status === 422 ? "Rentang tanggal tidak valid."
            : "Gagal membuat PDF. Coba lagi.",
    );
  }
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `laporan-keuangan-${start || "awal"}-${end || "hari-ini"}.pdf`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const MONTHS = ["januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus", "september", "oktober", "november", "desember"];

const iso = (y: number, m: number, d: number) => {
  const date = new Date(Date.UTC(y, m, d));
  return date.toISOString().slice(0, 10);
};

export function asksForReport(text: string): boolean {
  return /\b(pdf|laporan(nya)?)\b/i.test(text);
}

/** Membaca periode dari permintaan user tanpa AI: "November 2026", "bulan ini", "bulan lalu", "tahun ini". */
export function reportPeriod(text: string, now = new Date()): { start?: string; end?: string; label: string } {
  const t = text.toLowerCase();
  const year = now.getFullYear();
  const month = now.getMonth();
  const monthOf = (y: number, m: number) => {
    const d = new Date(Date.UTC(y, m, 1));
    const name = MONTHS[d.getUTCMonth()];
    return { start: iso(y, m, 1), end: iso(y, m + 1, 0), label: `${name[0].toUpperCase()}${name.slice(1)} ${d.getUTCFullYear()}` };
  };

  const named = MONTHS.findIndex((name) => new RegExp(`\\b${name}\\b`).test(t));
  if (named >= 0) {
    const explicit = t.match(/\b(20\d{2})\b/);
    // Tanpa tahun: bulan yang sudah lewat paling dekat.
    return monthOf(explicit ? Number(explicit[1]) : named > month ? year - 1 : year, named);
  }
  if (/bulan (lalu|kemarin)/.test(t)) return monthOf(year, month - 1);
  if (/bulan ini/.test(t)) return monthOf(year, month);
  if (/tahun ini/.test(t)) return { start: iso(year, 0, 1), end: iso(year, 11, 31), label: `Tahun ${year}` };
  return { label: "Seluruh data" };
}
