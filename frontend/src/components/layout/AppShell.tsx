import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useMemo, useState } from "react";
import { useAuth } from "../../lib/auth/AuthContext";
import { canAccessOwnerWorkspace, isKnownRole, roleLabel } from "../../lib/auth/roles";

type NavItem = {
  to: string;
  label: string;
  ownerOnly?: boolean;
};

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Executive dashboard" },
  { to: "/ai-workspace", label: "AI workspace", ownerOnly: true },
  { to: "/finance", label: "Finance center", ownerOnly: true },
  { to: "/contracts", label: "Contracts", ownerOnly: true },
  { to: "/tasks", label: "Task center", ownerOnly: true },
  { to: "/reports", label: "Reports", ownerOnly: true },
  { to: "/activity-logs", label: "Activity logs", ownerOnly: true },
];

export function AppShell() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);

  const role = user?.role || "";
  const known = isKnownRole(role);
  const isOwner = canAccessOwnerWorkspace(user);

  const items = useMemo(() => NAV_ITEMS.filter((i) => (i.ownerOnly ? isOwner : true)), [isOwner]);
  const active = items.find((i) => (i.to === "/" ? location.pathname === "/" : location.pathname.startsWith(i.to)));
  const today = useMemo(() => new Intl.DateTimeFormat("id-ID", { dateStyle: "long" }).format(new Date()), []);

  const handleLogout = async () => {
    setLogoutError(null);
    setLoggingOut(true);
    try {
      await logout();
    } catch (e) {
      setLogoutError("Gagal logout. Coba lagi.");
      // keep error generic; no sensitive backend detail
      void e;
    } finally {
      setLoggingOut(false);
    }
  };

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <img src="/myosotis-logo.jpg" alt="" className="brand-logo" />
          </div>
          <div>
            <div className="brand-title">MYOSOTIS</div>
            <div className="brand-subtitle">USA Squad finance workspace</div>
          </div>
        </div>

        <div className="sidebar-section-label">Workspace</div>
        <nav className="nav-list" aria-label="Navigasi utama">
          {items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              onClick={() => setMobileOpen(false)}
            >
              <span className="nav-dot" aria-hidden="true" />
              <span className="nav-label">{item.label}</span>
            </NavLink>
          ))}
        </nav>

        {!isOwner && (
          <div className="sidebar-note">
            <strong>Mode management (read-only)</strong>
            <p>Hanya Executive Dashboard agregat yang ditampilkan. Backend tetap menegakkan RBAC.</p>
          </div>
        )}

        <div className="sidebar-footer">
          <div className="user-chip">
            <div className="user-avatar" aria-hidden="true">{(user?.display_name || "U").slice(0, 1).toUpperCase()}</div>
            <div className="user-meta">
              <div className="user-name">{user?.display_name || "User"}</div>
              <div className="user-role">{known ? roleLabel(role) : "Unknown role"}</div>
            </div>
          </div>
          <button className="btn btn-ghost btn-small" onClick={handleLogout} disabled={loggingOut}>
            {loggingOut ? "Keluar..." : "Logout"}
          </button>
          {logoutError && <div className="inline-error">{logoutError}</div>}
        </div>
      </aside>

      {mobileOpen && <button className="sidebar-backdrop" aria-label="Tutup menu" onClick={() => setMobileOpen(false)} />}

      <div className="main-area">
        <header className="topbar">
          <button className="mobile-menu-btn" onClick={() => setMobileOpen((v) => !v)} aria-label="Buka menu">
            <span />
            <span />
            <span />
          </button>
          <img src="/myosotis-logo.jpg" alt="" aria-hidden="true" className="topbar-logo" />
          <div>
            <div className="topbar-kicker">Myosotis x USA Squad / {today}</div>
            <h1 className="topbar-title">{active?.label || "Workspace"}</h1>
          </div>
          <div className="topbar-right">
            <span className={`role-pill ${isOwner ? "role-owner" : known ? "role-management" : "role-unknown"}`}>
              {known ? roleLabel(role) : "Unknown"}
            </span>
          </div>
        </header>

        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
