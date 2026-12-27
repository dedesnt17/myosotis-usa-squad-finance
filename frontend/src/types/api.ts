export type KnownRole = "owner" | "management";

export interface LoginRequest {
  username: string;
  password: string;
}

export interface UserPublic {
  id: string;
  username: string;
  display_name: string;
  role: string;
  is_active: boolean;
  last_login_at: string | null;
}

export interface LoginResponse {
  status: "ok";
  user: UserPublic;
  csrf_token: string;
}

export interface LogoutResponse {
  status: "ok";
  csrf_token: string;
}

export interface MeResponse {
  status: "ok";
  user: UserPublic;
  session_expires_at: string;
}

export interface CsrfTokenResponse {
  status: "ok";
  csrf_token: string;
  header_name: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface ChangePasswordResponse {
  status: "ok";
  message: string;
}

export interface ManagedUser {
  id: string;
  username: string;
  display_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  last_login_at: string | null;
}

export interface UsersListResponse {
  status: "ok";
  items: ManagedUser[];
}

export interface UserResponse {
  status: "ok";
  user: ManagedUser;
}

export interface CreateUserRequest {
  username: string;
  display_name: string;
  password: string;
  role?: "management";
}

export interface UpdateUserRequest {
  display_name?: string;
  role?: "management";
}

export interface ResetPasswordRequest {
  password: string;
}

export interface ApiErrorShape {
  detail?: string | { msg?: string }[] | Record<string, unknown>;
  message?: string;
}

export interface DashboardWidgetValue {
  status: string;
  value: number | string | null;
  currency?: string;
}

export interface DashboardWidgetList {
  status: string;
  items: unknown[];
  count?: number | null;
}

export interface ExecutiveDashboardWidgets {
  total_saldo?: DashboardWidgetValue;
  total_cash_on_hand?: DashboardWidgetValue;
  total_bank_balance?: DashboardWidgetValue;
  total_cash_and_cash_equivalents?: DashboardWidgetValue;
  accounts_receivable?: DashboardWidgetValue;
  accounts_payable?: DashboardWidgetValue;
  pemasukan?: DashboardWidgetValue;
  pengeluaran?: DashboardWidgetValue;
  kewajiban?: DashboardWidgetValue;
  cashflow?: DashboardWidgetValue;
  budget_vs_actual?: DashboardWidgetList;
  ai_team_status?: DashboardWidgetList;
  pending_approvals?: DashboardWidgetList & { count?: number | null };
  recent_activities?: DashboardWidgetList;
}

export interface ExecutiveDashboardResponse {
  status: "ok";
  dashboard: "executive";
  access: "aggregate_read_only";
  widgets: ExecutiveDashboardWidgets;
  notes?: string[];
}
