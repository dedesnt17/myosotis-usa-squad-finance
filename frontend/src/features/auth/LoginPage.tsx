import { useState } from "react";
import type { FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../lib/auth/AuthContext";
import { ApiError, NetworkError } from "../../lib/api/client";

export function LoginPage() {
  const { login, authMessage, prepareLogin } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from || "/";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryAfter, setRetryAfter] = useState<number | null>(null);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setRetryAfter(null);
    setSubmitting(true);
    try {
      await login({ username: username.trim(), password });
      navigate(from, { replace: true });
    } catch (err) {
      if (err instanceof NetworkError) {
        setError("Tidak dapat terhubung ke server. Periksa koneksi lalu coba lagi.");
      } else if (err instanceof ApiError) {
        if (err.status === 401) {
          setError("Username atau password salah.");
        } else if (err.status === 429) {
          setRetryAfter(err.retryAfterSeconds ?? null);
          setError("Terlalu banyak percobaan login. Coba lagi sebentar lagi.");
        } else if (err.status === 403) {
          // CSRF mungkin sudah kedaluwarsa/timpa. Siapkan token baru tanpa auto-retry mutation.
          void prepareLogin().catch(() => {});
          setError("Permintaan ditolak (CSRF/Origin). Silakan coba lagi.");
        } else if (err.status >= 500) {
          setError("Server sedang mengalami gangguan. Coba lagi sebentar.");
        } else {
          setError(err.detail || "Login gagal.");
        }
      } else {
        setError("Login gagal. Coba lagi.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-bg-glow login-glow-a" />
      <div className="login-bg-glow login-glow-b" />
      <div className="login-shell">
        <section className="login-hero">
          <div className="login-kicker">PRIVATE MANAGEMENT WORKSPACE</div>
          <h1 className="login-title">
            <span>USA SQUAD</span>
            <span className="login-title-accent">FINANCE DASHBOARD</span>
          </h1>
          <div className="login-partner">
            <span className="login-partner-label">SUPPORTED BY</span>
            <span className="login-partner-name">MYOSOTIS TECH HUB</span>
          </div>
          <p className="login-subtitle">Authorized Management Only</p>
          <div className="login-points">
            <div className="login-point"><span className="dot" /> Executive dashboard & kontrol operasional</div>
            <div className="login-point"><span className="dot" /> Akses aman dengan session + CSRF (Phase B)</div>
            <div className="login-point"><span className="dot" /> Dark navy workspace untuk desktop & Android</div>
          </div>
        </section>

        <section className="login-card-wrap">
          <form className="login-card" onSubmit={onSubmit}>
            <div className="login-card-header">
              <p className="eyebrow">Secure Sign In</p>
              <h2>Masuk ke Workspace</h2>
              <p className="muted">Gunakan akun Owner / Management yang sudah terdaftar.</p>
            </div>

            {authMessage && <div className="notice notice-warn">{authMessage}</div>}
            {error && (
              <div className="notice notice-error" role="alert">
                <div>{error}</div>
                {retryAfter !== null && <div className="notice-sub">Retry-After: {retryAfter} detik</div>}
              </div>
            )}

            <label className="field">
              <span>Username</span>
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                placeholder="Masukkan username"
                required
                maxLength={64}
              />
            </label>

            <label className="field">
              <span>Password</span>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                placeholder="Masukkan password"
                required
                maxLength={256}
              />
            </label>

            <button className="btn btn-primary btn-full" type="submit" disabled={submitting}>
              {submitting ? "Memproses..." : "Masuk"}
            </button>

            <p className="login-footnote">
              Session menggunakan cookie HttpOnly. Frontend tidak menyimpan token sesi di browser storage.
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}
