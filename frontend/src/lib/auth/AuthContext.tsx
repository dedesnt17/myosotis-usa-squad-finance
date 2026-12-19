import { createContext, createElement, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { LoginRequest, MeResponse, UserPublic } from "../../types/api";
import { ApiError, NetworkError } from "../api/client";
import { clearCsrfToken } from "../api/csrf";
import * as authApi from "../api/auth";

export type AuthStatus = "loading" | "authenticated" | "anonymous";

type AuthContextValue = {
  status: AuthStatus;
  user: UserPublic | null;
  sessionExpiresAt: string | null;
  authMessage: string | null;
  refreshSession: () => Promise<void>;
  login: (payload: LoginRequest) => Promise<void>;
  logout: () => Promise<void>;
  clearAuthMessage: () => void;
  markSessionExpired: (message?: string) => void;
  prepareLogin: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function clearLocalAuthState(
  setUser: (v: UserPublic | null) => void,
  setSessionExpiresAt: (v: string | null) => void,
  setStatus: (v: AuthStatus) => void,
) {
  setUser(null);
  setSessionExpiresAt(null);
  setStatus("anonymous");
  // CSRF sengaja tidak dihapus di sini. 401 /me tidak boleh merusak token pre-auth.
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<UserPublic | null>(null);
  const [sessionExpiresAt, setSessionExpiresAt] = useState<string | null>(null);
  const [authMessage, setAuthMessage] = useState<string | null>(null);

  const bootstrapRef = useRef<Promise<void> | null>(null);
  const generationRef = useRef(0);
  const sessionExpiredRef = useRef(false);

  const applyAuthenticated = useCallback(async (me: MeResponse) => {
    // Jika session sudah dinyatakan berakhir, response /me yang masih terbang
    // tidak boleh mengembalikan status authenticated.
    if (sessionExpiredRef.current) return;
    let csrfReady = true;
    // Bootstrap CSRF authenticated via endpoint (cross-origin safe; no cookie read).
    // Jangan panggil GET /csrf pre-auth saat session aktif.
    try {
      await authApi.fetchAuthenticatedCsrf();
    } catch {
      csrfReady = false;
      // Jangan tinggalkan state CSRF authenticated yang stale.
      clearCsrfToken();
    }
    if (sessionExpiredRef.current) return;
    setUser(me.user);
    setSessionExpiresAt(me.session_expires_at);
    setStatus("authenticated");
    setAuthMessage(csrfReady ? null : "Sesi aktif, tetapi token keamanan belum siap. Muat ulang halaman.");
  }, []);

  const applyAnonymous = useCallback(async (message: string | null = null) => {
    clearLocalAuthState(setUser, setSessionExpiresAt, setStatus);
    clearCsrfToken();
    setAuthMessage(message);
    try {
      await authApi.refreshPreAuthCsrf();
    } catch {
      // Backend belum tersedia; LoginPage akan mengulang bootstrap saat submit.
    }
  }, []);

  const runBootstrap = useCallback(() => {
    if (bootstrapRef.current) return bootstrapRef.current;
    const generation = ++generationRef.current;

    const task = (async () => {
      try {
        const me = await authApi.fetchMe();
        if (generation !== generationRef.current) return;
        await applyAuthenticated(me);
      } catch (err) {
        if (generation !== generationRef.current) return;
        if (err instanceof ApiError && err.status === 401) {
          await applyAnonymous();
        } else {
          await applyAnonymous("Gagal memeriksa sesi. Silakan coba login.");
        }
      } finally {
        if (generation === generationRef.current) bootstrapRef.current = null;
      }
    })();

    bootstrapRef.current = task;
    return task;
  }, [applyAnonymous, applyAuthenticated]);

  useEffect(() => {
    void runBootstrap();
    return () => {
      // StrictMode menjalankan effect dua kali. Generasi lama dibatalkan supaya
      // response-nya tidak menimpa state/token dari bootstrap terbaru.
      generationRef.current += 1;
      bootstrapRef.current = null;
    };
  }, [runBootstrap]);

  const refreshSession = useCallback(async () => {
    try {
      const me = await authApi.fetchMe();
      await applyAuthenticated(me);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await applyAnonymous();
        return;
      }
      clearLocalAuthState(setUser, setSessionExpiresAt, setStatus);
      setAuthMessage("Sesi tidak dapat diverifikasi. Silakan login kembali.");
    }
  }, [applyAnonymous, applyAuthenticated]);

  const prepareLogin = useCallback(async () => {
    await authApi.refreshPreAuthCsrf();
  }, []);

  const login = useCallback(async (payload: LoginRequest) => {
    setAuthMessage(null);
    await authApi.ensurePreAuthCsrf();
    const result = await authApi.login(payload);
    // Login baru membersihkan penjaga expiry dari sesi sebelumnya.
    sessionExpiredRef.current = false;
    // Re-read /me untuk memastikan session valid dan mengambil expiry dari backend.
    try {
      const me = await authApi.fetchMe();
      await applyAuthenticated(me);
    } catch {
      // Fallback aman jika /me transient gagal setelah login sukses.
      setUser(result.user);
      setSessionExpiresAt(null);
      setStatus("authenticated");
    }
  }, [applyAuthenticated]);

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
      clearLocalAuthState(setUser, setSessionExpiresAt, setStatus);
      setAuthMessage(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        // Backend menyatakan session tidak ada; aman menghapus state lokal.
        clearLocalAuthState(setUser, setSessionExpiresAt, setStatus);
        clearCsrfToken();
        setAuthMessage("Sesi sudah berakhir. Silakan login kembali.");
        void authApi.refreshPreAuthCsrf().catch(() => {});
        return;
      }
      // 403/network/5xx: session bisa saja masih aktif. Jangan berpura-pura logout.
      setAuthMessage(
        err instanceof NetworkError
          ? "Logout gagal: server tidak dapat dijangkau. Sesi masih aktif."
          : "Logout gagal. Sesi masih aktif; silakan coba lagi.",
      );
      throw err;
    }
  }, []);

  const clearAuthMessage = useCallback(() => setAuthMessage(null), []);

  const markSessionExpired = useCallback((message = "Sesi Anda berakhir. Silakan login kembali.") => {
    sessionExpiredRef.current = true;
    clearLocalAuthState(setUser, setSessionExpiresAt, setStatus);
    clearCsrfToken();
    setAuthMessage(message);
    void authApi.refreshPreAuthCsrf().catch(() => {});
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      sessionExpiresAt,
      authMessage,
      refreshSession,
      login,
      logout,
      clearAuthMessage,
      markSessionExpired,
      prepareLogin,
    }),
    [
      status,
      user,
      sessionExpiresAt,
      authMessage,
      refreshSession,
      login,
      logout,
      clearAuthMessage,
      markSessionExpired,
      prepareLogin,
    ],
  );

  return createElement(AuthContext.Provider, { value }, children);
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
