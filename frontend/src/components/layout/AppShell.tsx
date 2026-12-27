import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useMemo, useState } from "react";
import { ChartBar, CheckSquare, ClockCounterClockwise, FileText, Key, List, Robot, SignOut, SquaresFour, Wallet, X, type Icon } from "@phosphor-icons/react";
import { useAuth } from "../../lib/auth/AuthContext";
import { canAccessFinanceRead, canAccessOwnerWorkspace, isKnownRole, roleLabel } from "../../lib/auth/roles";

type NavItem = { to: string; label: string; icon: Icon; ownerOnly?: boolean; financeRead?: boolean };

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Executive dashboard", icon: SquaresFour },
  { to: "/ai-workspace", label: "AI workspace", icon: Robot, ownerOnly: true },
  { to: "/finance", label: "Finance center", icon: Wallet, financeRead: true },
  { to: "/contracts", label: "Contracts", icon: FileText, ownerOnly: true },
  { to: "/tasks", label: "Task center", icon: CheckSquare, ownerOnly: true },
  { to: "/reports", label: "Reports", icon: ChartBar, ownerOnly: true },
  { to: "/activity-logs", label: "Activity logs", icon: ClockCounterClockwise, ownerOnly: true },
  { to: "/account-security", label: "Account security", icon: Key, ownerOnly: true },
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
  const canFinanceRead = canAccessFinanceRead(user);

  const items = useMemo(
    () => NAV_ITEMS.filter((i) => {
      if (i.ownerOnly) return isOwner;
      if (i.financeRead) return canFinanceRead;
      return true;
    }),
    [isOwner, canFinanceRead],
  );
  const active = items.find((i) => (i.to === "/" ? location.pathname === "/" : location.pathname.startsWith(i.to)));
  const today = useMemo(() => new Intl.DateTimeFormat("id-ID", { dateStyle: "full" }).format(new Date()), []);

  const handleLogout = async () => {
    setLogoutError(null);
    setLoggingOut(true);
    try {
      await logout();
    } catch {
      // keep error generic; no sensitive backend detail
      setLogoutError("Gagal logout.");
    } finally {
      setLoggingOut(false);
    }
  };

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <div className="brand">
          <img src="/myosotis-logo.jpg" alt="Myosotis" className="brand-logo" />
          <span className="brand-text">Myosotis</span>
          <button className="icon-btn sidebar-close" onClick={() => setMobileOpen(false)} aria-label="Tutup navigasi">
            <X size={20} />
          </button>
        </div>

        <nav className="nav-list" aria-label="Navigasi utama">
          {items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              onClick={() => setMobileOpen(false)}
            >
              {({ isActive }) => (
                <>
                  <item.icon size={20} weight={isActive ? "fill" : "regular"} aria-hidden="true" />
                  <span className="nav-label">{item.label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>

        {!isOwner && (
          <div className="sidebar-note">
            <strong>Mode management (read-only)</strong>
            <p>Akses terbatas ke Dashboard dan Finance Center (read-only). Backend tetap menegakkan RBAC.</p>
          </div>
        )}

        <div className="sidebar-footer">
          <button className="icon-btn" onClick={handleLogout} disabled={loggingOut} aria-label="Logout" title="Logout">
            <SignOut size={20} />
          </button>
          {logoutError && <div className="inline-error" role="alert">{logoutError}</div>}
        </div>
      </aside>

      {mobileOpen && <button className="sidebar-backdrop" aria-label="Tutup menu" onClick={() => setMobileOpen(false)} />}

      <div className="main-area">
        <header className="topbar">
          <button className="icon-btn mobile-menu-btn" onClick={() => setMobileOpen((v) => !v)} aria-label="Buka menu">
            <List size={22} />
          </button>
          <div>
            <h1 className="topbar-title">{active?.label || "Workspace"}</h1>
            <div className="topbar-kicker">{today}</div>
          </div>
          <div className="topbar-right">
            <div className="user-avatar" aria-hidden="true">{(user?.display_name || "U").slice(0, 1).toUpperCase()}</div>
            <div className="user-meta">
              <div className="user-name">{user?.display_name || "User"}</div>
              <div className="user-role">{known ? roleLabel(role) : "Unknown role"}</div>
            </div>
          </div>
        </header>

        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
