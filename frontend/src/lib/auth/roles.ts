import type { KnownRole, UserPublic } from "../../types/api";

export function normalizeRole(role: string | null | undefined): string {
  return (role || "").trim().toLowerCase();
}

export function isKnownRole(role: string | null | undefined): role is KnownRole {
  const r = normalizeRole(role);
  return r === "owner" || r === "management";
}

export function isOwnerRole(role: string | null | undefined): boolean {
  return normalizeRole(role) === "owner";
}

export function isManagementRole(role: string | null | undefined): boolean {
  return normalizeRole(role) === "management";
}

export function canAccessOwnerWorkspace(user: UserPublic | null | undefined): boolean {
  return !!user && user.is_active && isOwnerRole(user.role);
}

export function canAccessManagementDashboard(user: UserPublic | null | undefined): boolean {
  return !!user && user.is_active && (isOwnerRole(user.role) || isManagementRole(user.role));
}

export function canAccessFinanceRead(user: UserPublic | null | undefined): boolean {
  return !!user && user.is_active && (isOwnerRole(user.role) || isManagementRole(user.role));
}

export function roleLabel(role: string | null | undefined): string {
  const r = normalizeRole(role);
  if (r === "owner") return "Owner";
  if (r === "management") return "Management";
  if (!r) return "Unknown";
  return "Unknown";
}

