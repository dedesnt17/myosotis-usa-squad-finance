import { DownloadSimple, LinkSimple, WarningCircle } from "@phosphor-icons/react";
import { useState } from "react";
import { downloadFinanceReport } from "../../lib/api/reports";
import { fetchShareLink } from "../../lib/api/summary";

export function ReportsPage() {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [link, setLink] = useState("");
  const [linkNote, setLinkNote] = useState("");

  const copyLink = async () => {
    setLinkNote("");
    try {
      const url = await fetchShareLink();
      if (!url) {
        setLinkNote("Link belum diaktifkan. Isi EXECUTIVE_SHARE_TOKEN di backend/.env lalu restart backend.");
        return;
      }
      setLink(url);
      await navigator.clipboard.writeText(url).then(
        () => setLinkNote("Link disalin."),
        () => setLinkNote("Salin link di atas secara manual."),
      );
    } catch (e) {
      setLinkNote(e instanceof Error ? e.message : "Gagal mengambil link.");
    }
  };

  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadFinanceReport(start, end);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gagal membuat PDF.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <h2>Reports</h2>
          <p>Laporan keuangan PDF dari jurnal yang sudah diposting. Khusus Owner.</p>
        </div>
      </header>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h3>Laporan keuangan</h3>
            <p className="panel-label">Kosongkan tanggal untuk seluruh data sampai hari ini.</p>
          </div>
        </div>
        <div className="row-actions report-form">
          <label className="field"><span>Dari tanggal</span><input type="date" value={start} max={end || undefined} onChange={(e) => setStart(e.target.value)} /></label>
          <label className="field"><span>Sampai tanggal</span><input type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} /></label>
          <button type="button" className="btn btn-primary" onClick={() => void download()} disabled={busy}>
            <DownloadSimple size={16} aria-hidden="true" />{busy ? "Membuat..." : "Unduh PDF"}
          </button>
        </div>
        {error && <div className="notice notice-error mt-12" role="alert"><WarningCircle size={18} aria-hidden="true" />{error}</div>}
      </section>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h3>Ringkasan untuk petinggi (tanpa login)</h3>
            <p className="panel-label">Siapa pun yang memegang link ini bisa melihat ringkasan angka. Kirim hanya ke yang berhak.</p>
          </div>
        </div>
        {link && <label className="field"><span>Link rahasia</span><input readOnly value={link} onFocus={(e) => e.target.select()} /></label>}
        <div className="row-actions mt-12">
          <button type="button" className="btn btn-primary" onClick={() => void copyLink()}>
            <LinkSimple size={16} aria-hidden="true" />Salin link
          </button>
          {linkNote && <span className="muted small" role="status">{linkNote}</span>}
        </div>
      </section>
    </div>
  );
}
