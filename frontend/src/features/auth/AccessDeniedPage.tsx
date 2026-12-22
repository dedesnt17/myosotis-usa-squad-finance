import { ArrowLeft, LockKey, SignOut } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { useAuth } from "../../lib/auth/AuthContext";
import { isKnownRole, roleLabel } from "../../lib/auth/roles";

export function AccessDeniedPage() {
  const { user, logout } = useAuth();
  const known = isKnownRole(user?.role);

  return (
    <div className="center-screen">
      <section className="panel access-denied-card">
        <span className="empty-icon" aria-hidden="true"><LockKey size={20} /></span>
        <p className="eyebrow">Akses ditolak</p>
        <h2>Anda tidak memiliki akses ke halaman ini</h2>
        <p className="muted">
          Akses ditentukan oleh backend (RBAC deny-by-default). Navigasi frontend hanya membantu tampilan.
        </p>
        <div className="notice notice-warn mt-16">
          Role saat ini: <strong>{known ? roleLabel(user?.role) : "Unknown / tidak dikenali"}</strong>
          {!known ? ". Untuk keamanan, akses ditolak." : "."}
        </div>
        <div className="form-actions form-actions-start">
          <Link className="btn btn-primary" to="/"><ArrowLeft size={16} aria-hidden="true" />Kembali ke dashboard</Link>
          <button className="btn btn-ghost" onClick={() => void logout()}><SignOut size={16} aria-hidden="true" />Logout</button>
        </div>
      </section>
    </div>
  );
}
