import { useState, type FormEvent } from "react";
import { ApiError, NetworkError } from "../../lib/api/client";
import { changePassword } from "../../lib/api/auth";
import { useAuth } from "../../lib/auth/AuthContext";

export function AccountSecurityPage() {
  const { user } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setMessage(null);

    if (!currentPassword || !newPassword || !confirmPassword) {
      setMessage({ tone: "err", text: "Semua field password wajib diisi." });
      return;
    }
    if (newPassword.length < 8 || newPassword.length > 256) {
      setMessage({ tone: "err", text: "Password baru harus 8-256 karakter." });
      return;
    }
    if (newPassword !== confirmPassword) {
      setMessage({ tone: "err", text: "Konfirmasi password baru tidak cocok." });
      return;
    }
    if (newPassword === currentPassword) {
      setMessage({ tone: "err", text: "Password baru harus berbeda dari password saat ini." });
      return;
    }

    setBusy(true);
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setMessage({ tone: "ok", text: "Password berhasil diperbarui. Session ini tetap aktif; session lain telah dicabut." });
    } catch (err) {
      if (err instanceof NetworkError) {
        setMessage({ tone: "err", text: "Tidak dapat terhubung ke server. Coba lagi." });
      } else if (err instanceof ApiError) {
        if (err.status === 400) {
          setMessage({ tone: "err", text: err.detail || "Password tidak dapat diperbarui. Periksa input Anda." });
        } else if (err.status === 403) {
          setMessage({ tone: "err", text: "Permintaan ditolak. Muat ulang halaman lalu coba lagi." });
        } else if (err.status === 401) {
          setMessage({ tone: "err", text: "Sesi tidak valid. Silakan login kembali." });
        } else {
          setMessage({ tone: "err", text: "Password tidak dapat diperbarui. Coba lagi." });
        }
      } else {
        setMessage({ tone: "err", text: "Password tidak dapat diperbarui. Coba lagi." });
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <section className="page-intro panel">
        <div>
          <p className="eyebrow">Account</p>
          <h2>Keamanan Akun</h2>
          <p className="muted">Ganti password akun Owner. Password tidak ditampilkan atau disimpan di browser.</p>
        </div>
        <div className="intro-meta">
          <div className="meta-box">
            <span className="meta-label">Akun</span>
            <strong>{user?.display_name || "Owner"}</strong>
          </div>
          <div className="meta-box">
            <span className="meta-label">Akses</span>
            <strong>Owner only</strong>
          </div>
        </div>
      </section>

      <section className="panel" style={{ maxWidth: 720 }}>
        <div className="panel-head">
          <div>
            <p className="panel-label">Password</p>
            <h3>Ganti password</h3>
          </div>
        </div>

        {message && <div className={`notice ${message.tone === "ok" ? "notice-info" : "notice-error"}`}>{message.text}</div>}

        <form onSubmit={onSubmit} className="form-stack" style={{ marginTop: 12 }}>
          <label className="field">
            <span>Password saat ini</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                type={showCurrent ? "text" : "password"}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                autoComplete="current-password"
                disabled={busy}
                required
              />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowCurrent((v) => !v)} disabled={busy}>
                {showCurrent ? "Sembunyikan" : "Tampilkan"}
              </button>
            </div>
          </label>

          <label className="field">
            <span>Password baru</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                type={showNew ? "text" : "password"}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoComplete="new-password"
                minLength={8}
                maxLength={256}
                disabled={busy}
                required
              />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowNew((v) => !v)} disabled={busy}>
                {showNew ? "Sembunyikan" : "Tampilkan"}
              </button>
            </div>
            <span className="muted small">Minimal 8 karakter, maksimal 256 karakter.</span>
          </label>

          <label className="field">
            <span>Konfirmasi password baru</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                type={showConfirm ? "text" : "password"}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                autoComplete="new-password"
                minLength={8}
                maxLength={256}
                disabled={busy}
                required
              />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowConfirm((v) => !v)} disabled={busy}>
                {showConfirm ? "Sembunyikan" : "Tampilkan"}
              </button>
            </div>
          </label>

          <div className="row-actions" style={{ marginTop: 8 }}>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Menyimpan..." : "Update password"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
