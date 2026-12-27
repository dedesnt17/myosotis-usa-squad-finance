import { CheckCircle, DownloadSimple, FloppyDisk, Warning, WarningCircle, X } from "@phosphor-icons/react";
import { useState } from "react";
import { ApiError } from "../../../lib/api/client";
import { formatIDR, importTransactions, type ImportResult, type ImportRow } from "../../../lib/api/finance";
import { useAuth } from "../../../lib/auth/AuthContext";

type Props = { onClose: () => void; onImported: (created: number) => void };

function RowStatus({ row }: { row: ImportRow }) {
  if (row.errors.length) return <span className="status-pill pill-danger"><WarningCircle size={13} weight="fill" aria-hidden="true" />{row.errors.join(" ")}</span>;
  if (row.already_imported) return <span className="status-pill">Sudah diimpor, dilewati</span>;
  if (row.possible_duplicate) return <span className="status-pill pill-warn"><Warning size={13} weight="fill" aria-hidden="true" />Mirip transaksi yang sudah ada</span>;
  return <span className="status-pill pill-ok"><CheckCircle size={13} weight="fill" aria-hidden="true" />Siap</span>;
}

export function ImportModal({ onClose, onImported }: Props) {
  const { markSessionExpired } = useAuth();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async (target: File, commit: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const result = await importTransactions(target, commit);
      if (result.committed) onImported(result.created);
      else setPreview(result);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { markSessionExpired(); return; }
      setError(e instanceof ApiError ? e.detail : "Impor gagal. Coba lagi.");
    } finally {
      setBusy(false);
    }
  };

  const ready = preview ? preview.rows.filter((r) => !r.errors.length && !r.already_imported).length : 0;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Impor Excel" onClick={() => !busy && onClose()}>
      <div className="modal-card modal-card-wide" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <div>
            <h3>Impor transaksi dari Excel</h3>
            <p className="panel-label">Semua baris masuk sebagai draft. Belum mengubah saldo.</p>
          </div>
          <button className="btn btn-ghost btn-small" onClick={onClose} disabled={busy}><X size={15} aria-hidden="true" />Tutup</button>
        </div>

        <div className="row-actions">
          <a className="btn btn-secondary" href="/template_transaksi.xlsx" download><DownloadSimple size={16} aria-hidden="true" />Unduh template</a>
          <input
            type="file"
            accept=".xlsx"
            aria-label="File Excel"
            disabled={busy}
            onChange={(e) => {
              const next = e.target.files?.[0] ?? null;
              setFile(next);
              setPreview(null);
              setError(null);
              if (next) void send(next, false);
            }}
          />
        </div>

        {busy && <p className="muted mt-12" role="status">Memproses...</p>}
        {error && <div className="notice notice-error" role="alert"><WarningCircle size={18} aria-hidden="true" />{error}</div>}

        {preview && (
          <>
            {preview.invalid > 0 && (
              <div className="notice notice-warn">
                <Warning size={18} aria-hidden="true" />
                {preview.invalid} baris bermasalah. Perbaiki di Excel lalu pilih file lagi; belum ada yang disimpan.
              </div>
            )}
            <div className="table-wrap table-cards mt-12">
              <table className="data-table">
                <thead><tr><th>Baris</th><th>Tanggal</th><th>Jenis</th><th>Deskripsi</th><th className="num">Nominal</th><th>Status</th></tr></thead>
                <tbody>
                  {preview.rows.map((r) => (
                    <tr key={r.row}>
                      <td data-label="Baris">{r.row}</td>
                      <td data-label="Tanggal">{r.transaction_date}</td>
                      <td data-label="Jenis">{r.type}</td>
                      <td data-label="Deskripsi">{r.description}</td>
                      <td data-label="Nominal" className="num">{Number.isFinite(Number(r.amount)) && r.amount ? formatIDR(r.amount) : r.amount}</td>
                      <td data-label="Status"><RowStatus row={r} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="form-actions">
              <button className="btn btn-secondary" onClick={onClose} disabled={busy}>Batal</button>
              <button className="btn btn-primary" disabled={busy || preview.invalid > 0 || ready === 0} onClick={() => file && void send(file, true)}>
                <FloppyDisk size={16} aria-hidden="true" />Simpan {ready} draft
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
