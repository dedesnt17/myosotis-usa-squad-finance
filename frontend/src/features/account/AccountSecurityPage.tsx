import { useEffect, useState, type FormEvent } from "react";
import { ApiError, NetworkError } from "../../lib/api/client";
import { changePassword } from "../../lib/api/auth";
import { createUser, disableUser, enableUser, listUsers, resetUserPassword, updateUser } from "../../lib/api/users";
import { useAuth } from "../../lib/auth/AuthContext";
import { roleLabel } from "../../lib/auth/roles";
import type { ManagedUser } from "../../types/api";

type Notice = { tone: "ok" | "err"; text: string } | null;

const ASSIGNABLE_ROLES: Array<{ value: "management"; label: string }> = [
  { value: "management", label: "Management" },
];

function errText(err: unknown, fallback: string): string {
  if (err instanceof NetworkError) return "Tidak dapat terhubung ke server. Coba lagi.";
  if (err instanceof ApiError) return err.detail || fallback;
  return fallback;
}

export function AccountSecurityPage() {
  const { user } = useAuth();

  // Password change (existing)
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Notice>(null);

  // User management
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [usersLoading, setUsersLoading] = useState(false);
  const [usersMsg, setUsersMsg] = useState<Notice>(null);

  // Create form
  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newUserPassword, setNewUserPassword] = useState("");
  const [newUserPasswordConfirm, setNewUserPasswordConfirm] = useState("");
  const [newUserRole, setNewUserRole] = useState<"management">("management");
  const [showNewUserPassword, setShowNewUserPassword] = useState(false);
  const [createBusy, setCreateBusy] = useState(false);
  const [createMsg, setCreateMsg] = useState<Notice>(null);

  // Per-row actions
  const [rowBusyId, setRowBusyId] = useState<string | null>(null);
  const [roleDrafts, setRoleDrafts] = useState<Record<string, "management">>({});
  const [resetDrafts, setResetDrafts] = useState<Record<string, string>>({});
  const [resetOpenId, setResetOpenId] = useState<string | null>(null);

  const loadUsers = async () => {
    setUsersLoading(true);
    setUsersMsg(null);
    try {
      const res = await listUsers();
      setUsers(res.items);
      setRoleDrafts((prev) => {
        const next = { ...prev };
        for (const u of res.items) {
          if (u.role === "management") next[u.id] = "management";
        }
        return next;
      });
    } catch (err) {
      setUsersMsg({ tone: "err", text: errText(err, "Gagal memuat daftar akun.") });
    } finally {
      setUsersLoading(false);
    }
  };

  useEffect(() => { void loadUsers(); }, []);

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
        if (err.status === 400) setMessage({ tone: "err", text: err.detail || "Password tidak dapat diperbarui. Periksa input Anda." });
        else if (err.status === 403) setMessage({ tone: "err", text: "Permintaan ditolak. Muat ulang halaman lalu coba lagi." });
        else if (err.status === 401) setMessage({ tone: "err", text: "Sesi tidak valid. Silakan login kembali." });
        else setMessage({ tone: "err", text: "Password tidak dapat diperbarui. Coba lagi." });
      } else {
        setMessage({ tone: "err", text: "Password tidak dapat diperbarui. Coba lagi." });
      }
    } finally {
      setBusy(false);
    }
  };

  const onCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    setCreateMsg(null);
    const username = newUsername.trim();
    const displayName = newDisplayName.trim();
    if (!username || !displayName || !newUserPassword || !newUserPasswordConfirm) {
      setCreateMsg({ tone: "err", text: "Semua field akun baru wajib diisi." });
      return;
    }
    if (newUserPassword.length < 8 || newUserPassword.length > 256) {
      setCreateMsg({ tone: "err", text: "Password awal harus 8-256 karakter." });
      return;
    }
    if (newUserPassword !== newUserPasswordConfirm) {
      setCreateMsg({ tone: "err", text: "Konfirmasi password tidak cocok." });
      return;
    }
    setCreateBusy(true);
    try {
      const res = await createUser({ username, display_name: displayName, password: newUserPassword, role: newUserRole });
      setCreateMsg({ tone: "ok", text: `Akun '${res.user.username}' (${roleLabel(res.user.role)}) berhasil dibuat.` });
      setNewUsername("");
      setNewDisplayName("");
      setNewUserPassword("");
      setNewUserPasswordConfirm("");
      setNewUserRole("management");
      await loadUsers();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setCreateMsg({ tone: "err", text: "Username sudah digunakan." });
      } else if (err instanceof ApiError && (err.status === 400 || err.status === 422)) {
        setCreateMsg({ tone: "err", text: err.detail || "Data akun tidak valid." });
      } else {
        setCreateMsg({ tone: "err", text: errText(err, "Gagal membuat akun.") });
      }
    } finally {
      setCreateBusy(false);
    }
  };

  const onChangeRole = async (target: ManagedUser) => {
    const nextRole = roleDrafts[target.id];
    if (!nextRole || nextRole === target.role) return;
    setUsersMsg(null);
    setRowBusyId(target.id);
    try {
      await updateUser(target.id, { role: nextRole });
      setUsersMsg({ tone: "ok", text: `Role ${target.username} diperbarui.` });
      await loadUsers();
    } catch (err) {
      setUsersMsg({ tone: "err", text: errText(err, "Gagal mengubah role.") });
    } finally {
      setRowBusyId(null);
    }
  };

  const onToggleActive = async (target: ManagedUser) => {
    setUsersMsg(null);
    setRowBusyId(target.id);
    try {
      if (target.is_active) await disableUser(target.id);
      else await enableUser(target.id);
      setUsersMsg({ tone: "ok", text: `Status akun ${target.username} diperbarui.` });
      await loadUsers();
    } catch (err) {
      setUsersMsg({ tone: "err", text: errText(err, "Gagal memperbarui status akun.") });
    } finally {
      setRowBusyId(null);
    }
  };

  const onResetPassword = async (target: ManagedUser) => {
    const pw = resetDrafts[target.id] || "";
    if (pw.length < 8 || pw.length > 256) {
      setUsersMsg({ tone: "err", text: "Password baru untuk reset harus 8-256 karakter." });
      return;
    }
    setUsersMsg(null);
    setRowBusyId(target.id);
    try {
      await resetUserPassword(target.id, { password: pw });
      setResetDrafts((p) => ({ ...p, [target.id]: "" }));
      setResetOpenId(null);
      setUsersMsg({ tone: "ok", text: `Password ${target.username} direset. Semua session akun tersebut dicabut.` });
      await loadUsers();
    } catch (err) {
      setUsersMsg({ tone: "err", text: errText(err, "Gagal reset password.") });
    } finally {
      setRowBusyId(null);
    }
  };

  return (
    <div className="page-stack">
      <section className="page-intro panel">
        <div>
          <p className="eyebrow">Account</p>
          <h2>Keamanan Akun</h2>
          <p className="muted">Kelola password Owner dan akun pengguna internal. Password tidak ditampilkan atau disimpan di browser.</p>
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
              <input type={showCurrent ? "text" : "password"} value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} autoComplete="current-password" disabled={busy} required />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowCurrent((v) => !v)} disabled={busy}>{showCurrent ? "Sembunyikan" : "Tampilkan"}</button>
            </div>
          </label>
          <label className="field">
            <span>Password baru</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input type={showNew ? "text" : "password"} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} autoComplete="new-password" minLength={8} maxLength={256} disabled={busy} required />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowNew((v) => !v)} disabled={busy}>{showNew ? "Sembunyikan" : "Tampilkan"}</button>
            </div>
            <span className="muted small">Minimal 8 karakter, maksimal 256 karakter.</span>
          </label>
          <label className="field">
            <span>Konfirmasi password baru</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input type={showConfirm ? "text" : "password"} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} autoComplete="new-password" minLength={8} maxLength={256} disabled={busy} required />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowConfirm((v) => !v)} disabled={busy}>{showConfirm ? "Sembunyikan" : "Tampilkan"}</button>
            </div>
          </label>
          <div className="row-actions" style={{ marginTop: 8 }}>
            <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Menyimpan..." : "Update password"}</button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <p className="panel-label">Manajemen Akun</p>
            <h3>Buat akun pengguna</h3>
            <p className="muted small">Owner dapat membuat akun internal. Role Owner tidak dapat dibuat dari sini.</p>
          </div>
        </div>
        {createMsg && <div className={`notice ${createMsg.tone === "ok" ? "notice-info" : "notice-error"}`}>{createMsg.text}</div>}
        <form onSubmit={onCreateUser} className="form-stack" style={{ marginTop: 12, maxWidth: 720 }}>
          <div className="grid-2">
            <label className="field">
              <span>Username</span>
              <input value={newUsername} onChange={(e) => setNewUsername(e.target.value)} autoComplete="off" maxLength={64} disabled={createBusy} required />
              <span className="muted small">Huruf/angka/titik/underscore/dash.</span>
            </label>
            <label className="field">
              <span>Nama pengguna</span>
              <input value={newDisplayName} onChange={(e) => setNewDisplayName(e.target.value)} autoComplete="off" maxLength={120} disabled={createBusy} required />
            </label>
          </div>
          <label className="field" style={{ maxWidth: 360 }}>
            <span>Role</span>
            <select value={newUserRole} onChange={(e) => setNewUserRole(e.target.value as "management")} disabled={createBusy}>
              {ASSIGNABLE_ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
            <span className="muted small">Role yang dapat dibuat: Management (role Owner dilindungi).</span>
          </label>
          <label className="field">
            <span>Password awal</span>
            <div style={{ display: "flex", gap: 8 }}>
              <input type={showNewUserPassword ? "text" : "password"} value={newUserPassword} onChange={(e) => setNewUserPassword(e.target.value)} autoComplete="new-password" minLength={8} maxLength={256} disabled={createBusy} required />
              <button type="button" className="btn btn-secondary btn-small" onClick={() => setShowNewUserPassword((v) => !v)} disabled={createBusy}>{showNewUserPassword ? "Sembunyikan" : "Tampilkan"}</button>
            </div>
          </label>
          <label className="field">
            <span>Konfirmasi password awal</span>
            <input type={showNewUserPassword ? "text" : "password"} value={newUserPasswordConfirm} onChange={(e) => setNewUserPasswordConfirm(e.target.value)} autoComplete="new-password" minLength={8} maxLength={256} disabled={createBusy} required />
          </label>
          <div className="row-actions" style={{ marginTop: 8 }}>
            <button type="submit" className="btn btn-primary" disabled={createBusy}>{createBusy ? "Membuat..." : "Buat akun"}</button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <p className="panel-label">Daftar Akun</p>
            <h3>Pengguna sistem</h3>
            <p className="muted small">Role Owner tidak dapat diubah/dinonaktifkan dari sini. Owner tidak dapat mengunci dirinya sendiri.</p>
          </div>
          <div className="row-actions">
            <button className="btn btn-secondary btn-small" onClick={() => void loadUsers()} disabled={usersLoading}>{usersLoading ? "Memuat..." : "Refresh"}</button>
          </div>
        </div>
        {usersMsg && <div className={`notice ${usersMsg.tone === "ok" ? "notice-info" : "notice-error"}`}>{usersMsg.text}</div>}
        <div className="table-wrap" style={{ marginTop: 12 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Username</th>
                <th>Nama</th>
                <th>Role</th>
                <th>Status</th>
                <th>Login terakhir</th>
                <th>Aksi</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isOwner = u.role === "owner";
                const isSelf = u.id === user?.id;
                const busyRow = rowBusyId === u.id;
                return (
                  <tr key={u.id}>
                    <td className="mono">{u.username}</td>
                    <td>{u.display_name}</td>
                    <td>
                      {isOwner ? (
                        <span>{roleLabel(u.role)}</span>
                      ) : (
                        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                          <select value={roleDrafts[u.id] || "management"} onChange={(e) => setRoleDrafts((p) => ({ ...p, [u.id]: e.target.value as "management" }))} disabled={busyRow || isSelf}>
                            {ASSIGNABLE_ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                          </select>
                          <button className="btn btn-secondary btn-small" onClick={() => void onChangeRole(u)} disabled={busyRow || isSelf || (roleDrafts[u.id] || "management") === u.role}>Simpan</button>
                        </div>
                      )}
                    </td>
                    <td>{u.is_active ? "Aktif" : "Nonaktif"}</td>
                    <td>{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "-"}</td>
                    <td>
                      {isOwner || isSelf ? (
                        <span className="muted small">Dilindungi</span>
                      ) : (
                        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                          <button className="btn btn-secondary btn-small" onClick={() => void onToggleActive(u)} disabled={busyRow}>{u.is_active ? "Disable" : "Enable"}</button>
                          <button className="btn btn-secondary btn-small" onClick={() => setResetOpenId((cur) => cur === u.id ? null : u.id)} disabled={busyRow}>Reset password</button>
                        </div>
                      )}
                      {resetOpenId === u.id && !isOwner && !isSelf && (
                        <div style={{ marginTop: 8, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                          <input type="password" placeholder="Password baru (8-256)" value={resetDrafts[u.id] || ""} onChange={(e) => setResetDrafts((p) => ({ ...p, [u.id]: e.target.value }))} autoComplete="new-password" minLength={8} maxLength={256} disabled={busyRow} />
                          <button className="btn btn-primary btn-small" onClick={() => void onResetPassword(u)} disabled={busyRow}>Simpan reset</button>
                          <button className="btn btn-secondary btn-small" onClick={() => { setResetOpenId(null); setResetDrafts((p) => ({ ...p, [u.id]: "" })); }} disabled={busyRow}>Batal</button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
              {!usersLoading && users.length === 0 && (
                <tr><td colSpan={6} className="muted">Belum ada data pengguna.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
