import { describe, expect, it } from "vitest";
import { asksForReport, reportPeriod } from "../lib/api/reports";
import { splitProposals } from "../features/ai-workspace/components/draftProposals";

describe("laporan dan usulan transaksi di chat", () => {
  const now = new Date(2026, 11, 26);

  it("membaca periode dari permintaan", () => {
    expect(asksForReport("minta laporan pdf bulan lalu")).toBe(true);
    expect(asksForReport("berapa saldo kas?")).toBe(false);
    expect(reportPeriod("laporan bulan lalu", now)).toMatchObject({ start: "2026-11-01", end: "2026-11-30" });
    expect(reportPeriod("pdf Februari 2026", now)).toMatchObject({ start: "2026-02-01", end: "2026-02-28" });
    expect(reportPeriod("buatkan pdf", now).start).toBeUndefined();
  });

  it("hanya menerima usulan yang lengkap", () => {
    const block = (body: string) => "Ini usulannya.\n```transaksi\n" + body + "\n```";
    const valid = '{"jenis":"pengeluaran","tanggal":"2026-12-26","nominal":500000,"deskripsi":"Jersey","akun_kas":"D-1001","akun_lawan":"D-5005"}';
    expect(splitProposals(block(`[${valid}]`))).toMatchObject({ text: "Ini usulannya.", proposals: [{ nominal: 500000 }] });
    expect(splitProposals(block('[{"jenis":"pengeluaran","nominal":-1}]')).proposals).toHaveLength(0);
    expect(splitProposals(block("bukan json")).proposals).toHaveLength(0);
  });
});
