import { CheckCircle, FloppyDisk, WarningCircle } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { ApiError } from "../../../lib/api/client";
import { createTransactionDraft, formatIDR, fetchAccounts, type ChartOfAccount } from "../../../lib/api/finance";
import type { Proposal } from "./draftProposals";

/** Usulan dari CHAR. Baru tersimpan (sebagai draft) setelah user menekan tombol. */
export function ProposalCard({ proposal, idempotencyKey }: { proposal: Proposal; idempotencyKey: string }) {
  const [accounts, setAccounts] = useState<ChartOfAccount[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchAccounts().then(setAccounts).catch(() => setError("Gagal memuat daftar akun."));
  }, []);

  const cash = accounts?.find((a) => a.code === proposal.akun_kas);
  const other = accounts?.find((a) => a.code === proposal.akun_lawan);
  const unknown = accounts && (!cash || !other);
  const name = (a: ChartOfAccount | undefined, code: string) => (a ? `${a.code} ${a.name}` : `${code} (tidak ditemukan)`);

  const save = async () => {
    if (!cash || !other) return;
    setBusy(true);
    setError(null);
    // Pengeluaran: sumbernya akun beban, tujuannya kas/bank (sama dengan form dan impor Excel).
    const [source, dest] = proposal.jenis === "pengeluaran" ? [other, cash] : [cash, other];
    try {
      const tx = await createTransactionDraft({
        transaction_date: proposal.tanggal,
        transaction_type: proposal.jenis === "pemasukan" ? "income" : proposal.jenis === "pengeluaran" ? "expense" : "transfer",
        amount: proposal.nominal.toFixed(2),
        description: proposal.deskripsi,
        source_account_id: source.id,
        destination_account_id: dest.id,
        idempotency_key: idempotencyKey,
      });
      setSaved(tx.reference_no);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Gagal menyimpan draft.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="chat-attachment proposal-card">
      <dl>
        <dt>Jenis</dt><dd>{proposal.jenis}</dd>
        <dt>Tanggal</dt><dd>{proposal.tanggal}</dd>
        <dt>Nominal</dt><dd><strong>{formatIDR(proposal.nominal)}</strong></dd>
        <dt>Keterangan</dt><dd>{proposal.deskripsi}</dd>
        <dt>Kas/Bank</dt><dd>{accounts ? name(cash, proposal.akun_kas) : proposal.akun_kas}</dd>
        <dt>Akun lawan</dt><dd>{accounts ? name(other, proposal.akun_lawan) : proposal.akun_lawan}</dd>
      </dl>
      {saved ? (
        <span className="status-pill pill-ok" role="status"><CheckCircle size={13} weight="fill" aria-hidden="true" />Tersimpan sebagai draft {saved}</span>
      ) : (
        <button type="button" className="btn btn-primary btn-small" onClick={() => void save()} disabled={busy || !cash || !other}>
          <FloppyDisk size={15} aria-hidden="true" />{busy ? "Menyimpan..." : "Simpan draft"}
        </button>
      )}
      {unknown && <p className="muted small">Kode akun tidak ada. Minta CHAR memperbaiki.</p>}
      {error && <p className="small" role="alert"><WarningCircle size={14} aria-hidden="true" /> {error}</p>}
    </div>
  );
}
