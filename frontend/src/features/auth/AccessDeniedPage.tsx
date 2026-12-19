import { Link } from "react-router-dom";
import { useAuth } from "../../lib/auth/AuthContext";
import { isKnownRole, roleLabel } from "../../lib/auth/roles";

export function AccessDeniedPage() {
  const { user, logout } = useAuth();
  const known = isKnownRole(user?.role);

  return (
    <div className="center-screen">
      <section className="panel" style={{ maxWidth: 720, width: "100%" }}>
        <p className="eyebrow">Akses Ditolak</p>
        <h2>Anda tidak memiliki akses ke halaman ini</h2>
        <p className="muted">
          Navigasi frontend hanya membantu tampilan. Akses sebenarnya ditentukan oleh backend (RBAC deny-by-default).
        </p>
        <div className="notice notice-warn" style={{ marginTop: 16 }}>
          Role saat ini: <strong>{known ? roleLabel(user?.role) : "Unknown / tidak dikenali"}</strong>
          {!known ? ". Untuk keamanan, akses ditolak." : "."}
        </div>
        <div style={{ display: "flex", gap: 10, marginTop: 16, flexWrap: "wrap" }}>
          <Link className="btn btn-primary" to="/">Kembali ke Dashboard</Link>
          <button className="btn btn-ghost" onClick={() => void logout()}>Logout</button>
        </div>
      </section>
    </div>
  );
}
