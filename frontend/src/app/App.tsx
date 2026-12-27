import { Navigate, Route, Routes } from "react-router-dom";
import { DashboardAccessRoute, FinanceReadRoute, KnownRoleRoute, OwnerOnlyRoute, ProtectedRoute, PublicOnlyRoute } from "./route-guards";
import { LoginPage } from "../features/auth/LoginPage";
import { AccessDeniedPage } from "../features/auth/AccessDeniedPage";
import { AppShell } from "../components/layout/AppShell";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { AiWorkspacePage } from "../features/ai-workspace/AiWorkspacePage";
import { FinanceCenterPage } from "../features/finance/FinanceCenterPage";
import { ContractsPage } from "../features/contracts/ContractsPage";
import { TaskCenterPage } from "../features/tasks/TaskCenterPage";
import { ReportsPage } from "../features/reports/ReportsPage";
import { ActivityLogsPage } from "../features/activity-logs/ActivityLogsPage";
import { SummaryPage } from "../features/summary/SummaryPage";

export function App() {
  return (
    <Routes>
      {/* Tanpa login: akses dijaga token link rahasia di backend. */}
      <Route path="/ringkasan" element={<SummaryPage />} />

      <Route element={<PublicOnlyRoute />}>
        <Route path="/login" element={<LoginPage />} />
      </Route>

      <Route element={<ProtectedRoute />}>
        {/* Unknown/unauthorized role can still reach a safe denied page (and logout). */}
        <Route path="/access-denied" element={<AccessDeniedPage />} />

        <Route element={<KnownRoleRoute />}>
          <Route element={<AppShell />}>
            <Route element={<DashboardAccessRoute />}>
              <Route path="/" element={<DashboardPage />} />
            </Route>

            <Route element={<FinanceReadRoute />}>
              <Route path="/finance" element={<FinanceCenterPage />} />
            </Route>

            <Route element={<OwnerOnlyRoute />}>
              <Route path="/ai-workspace" element={<AiWorkspacePage />} />
              <Route path="/contracts" element={<ContractsPage />} />
              <Route path="/tasks" element={<TaskCenterPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/activity-logs" element={<ActivityLogsPage />} />
              <Route path="/account-security" element={<AccountSecurityPage />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/access-denied" replace />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
