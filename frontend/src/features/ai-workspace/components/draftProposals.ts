export type Proposal = {
  jenis: "pemasukan" | "pengeluaran" | "transfer";
  tanggal: string;
  nominal: number;
  deskripsi: string;
  akun_kas: string;
  akun_lawan: string;
};

const BLOCK = /```transaksi\s*\n([\s\S]*?)(```|$)/g;

function isProposal(value: unknown): value is Proposal {
  const p = value as Proposal;
  return !!p && ["pemasukan", "pengeluaran", "transfer"].includes(p.jenis)
    && /^\d{4}-\d{2}-\d{2}$/.test(p.tanggal) && typeof p.nominal === "number" && p.nominal > 0
    && !!p.deskripsi && typeof p.akun_kas === "string" && typeof p.akun_lawan === "string";
}

/** Pisahkan teks jawaban dari blok usulan transaksi. Isi blok dianggap data tak tepercaya. */
export function splitProposals(content: string): { text: string; proposals: Proposal[] } {
  const proposals: Proposal[] = [];
  const text = content.replace(BLOCK, (_all, body: string) => {
    try {
      const parsed: unknown = JSON.parse(body);
      for (const item of Array.isArray(parsed) ? parsed : [parsed]) {
        if (isProposal(item)) proposals.push(item);
      }
    } catch {
      return proposals.length ? "" : "_Usulan transaksi tidak terbaca. Minta CHAR mengulang._";
    }
    return "";
  });
  return { text: text.trim(), proposals: proposals.slice(0, 20) };
}
