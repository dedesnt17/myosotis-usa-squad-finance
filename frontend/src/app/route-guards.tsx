import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth/AuthContext";
import { canAccessFinanceRead, canAccessManagementDashboard, canAccessOwnerWorkspace, isKnownRole } from "../lib/auth/roles";

function LoadingScreen({ label }: { label: string }) {
  return (
    <div className="center-screen">
      <div className="loading-card">
        <div className="spinner" aria-hidden="true" />
        <p>{label}</p>
      </div>
    </div>
  );
}

export function ProtectedRoute() {
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") return <LoadingScreen label="Memeriksa sesi..." />;

  if (status !== "authenticated") {
    return <Navigate to="/login" replace state={{ from: location.pathname, reason: "auth_required" }} />;
  }

  return <Outlet />;
}

export function PublicOnlyRoute() {
  const { status } = useAuth();
  if (status === "loading") return <LoadingScreen label="Memuat..." />;
  if (status === "authenticated") return <Navigate to="/" replace />;
  return <Outlet />;
}

export function KnownRoleRoute() {
  const { user } = useAuth();
  if (!user || !user.is_active || !isKnownRole(user.role)) {
    return <Navigate to="/access-denied" replace />;
  }
  return <Outlet />;
}

export function DashboardAccessRoute() {
  const { user } = useAuth();
  if (!canAccessManagementDashboard(user)) {
    return <Navigate to="/access-denied" replace />;
  }
  return <Outlet />;
}

export function OwnerOnlyRoute() {
  const { user } = useAuth();
  if (!canAccessOwnerWorkspace(user)) {
    return <Navigate to="/access-denied" replace />;
  }
  return <Outlet />;
}

export function FinanceReadRoute() {
  const { user } = useAuth();
  if (!canAccessFinanceRead(user)) {
    return <Navigate to="/access-denied" replace />;
  }
  return <Outlet />;
}
