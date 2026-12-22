import { apiRequest } from "./client";
import {
  getCsrfPurpose,
  getCsrfToken,
  restoreCsrfFromCookie,
  setCsrfToken,
} from "./csrf";
import type { ChangePasswordRequest, ChangePasswordResponse, CsrfTokenResponse, LoginRequest, LoginResponse, LogoutResponse, MeResponse } from "../../types/api";

export async function fetchCsrf(): Promise<CsrfTokenResponse> {
  const data = await apiRequest<CsrfTokenResponse>("/api/v1/auth/csrf", { method: "GET" });
  setCsrfToken(data.csrf_token, "pre_auth");
  return data;
}

/** Bootstrap CSRF authenticated setelah /me sukses (reload/cross-origin safe). */
export async function fetchAuthenticatedCsrf(): Promise<CsrfTokenResponse> {
  const data = await apiRequest<CsrfTokenResponse>("/api/v1/auth/csrf/session", { method: "GET" });
  setCsrfToken(data.csrf_token, "authenticated");
  return data;
}

/** Pakai ulang token pre-auth yang masih valid; jika tidak ada, bootstrap ulang. */
export async function ensurePreAuthCsrf(): Promise<void> {
  if (getCsrfToken() && getCsrfPurpose() === "pre_auth") return;
  await fetchCsrf();
}

/** Paksa token pre-auth baru, misalnya setelah CSRF ditolak atau sesi berakhir. */
export async function refreshPreAuthCsrf(): Promise<void> {
  await fetchCsrf();
}

/** Setelah reload, cookie CSRF berisi token authenticated dari response login. */
export function restoreAuthenticatedCsrf(): boolean {
  return restoreCsrfFromCookie("authenticated");
}

export async function login(payload: LoginRequest): Promise<LoginResponse> {
  await ensurePreAuthCsrf();
  const data = await apiRequest<LoginResponse>("/api/v1/auth/login", {
    method: "POST",
    body: payload,
    csrf: true,
  });
  // Backend merotasi CSRF ke konteks authenticated yang terikat session.
  setCsrfToken(data.csrf_token, "authenticated");
  return data;
}

export async function logout(): Promise<LogoutResponse> {
  const data = await apiRequest<LogoutResponse>("/api/v1/auth/logout", {
    method: "POST",
    csrf: true,
  });
  // Backend merotasi CSRF ke pre-auth untuk login berikutnya.
  setCsrfToken(data.csrf_token, "pre_auth");
  return data;
}

export async function fetchMe(): Promise<MeResponse> {
  return apiRequest<MeResponse>("/api/v1/auth/me", { method: "GET" });
}

export async function changePassword(payload: ChangePasswordRequest): Promise<ChangePasswordResponse> {
  return apiRequest<ChangePasswordResponse>("/api/v1/auth/change-password", {
    method: "POST",
    body: payload,
    csrf: true,
  });
}
