import { Eye, EyeSlash, Lock, ShieldCheck, SignIn, User, WarningCircle } from "@phosphor-icons/react";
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
  const [showPassword, setShowPassword] = useState(false);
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
      <div className="login-shell">
        <section className="login-hero">
          <img src="/myosotis-logo.jpg" alt="Logo Myosotis" className="login-logo" />
          <div>
            <h1 className="login-title">USA Squad Finance</h1>
            <p className="login-subtitle">Workspace internal Owner dan Management, didukung Myosotis Tech Hub.</p>
          </div>
        </section>

        <section>
          <form className="login-card" onSubmit={onSubmit}>
            <h2>Masuk ke workspace</h2>
            <p className="muted">Gunakan akun yang sudah terdaftar.</p>

            {authMessage && <div className="notice notice-warn">{authMessage}</div>}
            {error && (
              <div className="notice notice-error" role="alert">
                <WarningCircle size={18} aria-hidden="true" />
                <div>{error}</div>
                {retryAfter !== null && <div className="notice-sub">Coba lagi setelah {retryAfter} detik.</div>}
              </div>
            )}

            <div className="field">
              <label htmlFor="login-username"><span>Username</span></label>
              <div className="input-icon">
                <User size={18} aria-hidden="true" />
                <input id="login-username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" placeholder="Masukkan username" required maxLength={64} />
              </div>
            </div>

            <div className="field">
              <label htmlFor="login-password"><span>Password</span></label>
              <div className="input-icon">
                <Lock size={18} aria-hidden="true" />
                <input id="login-password" type={showPassword ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" placeholder="Masukkan password" required maxLength={256} />
                <button type="button" className="icon-btn" onClick={() => setShowPassword((v) => !v)} aria-label={showPassword ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"}>
                  {showPassword ? <EyeSlash size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            <button className="btn btn-primary btn-full" type="submit" disabled={submitting}>
              <SignIn size={18} aria-hidden="true" />
              {submitting ? "Memproses..." : "Masuk"}
            </button>

            <p className="login-footnote">
              <ShieldCheck size={16} aria-hidden="true" />
              Sesi disimpan di cookie HttpOnly, bukan di browser storage.
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}
