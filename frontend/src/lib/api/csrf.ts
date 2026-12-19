export type CsrfPurpose = "pre_auth" | "authenticated";

const CSRF_COOKIE_NAME = "myosotis_csrf";

let csrfToken: string | null = null;
let csrfPurpose: CsrfPurpose | null = null;

export function getCsrfToken(): string | null {
  return csrfToken;
}

export function getCsrfPurpose(): CsrfPurpose | null {
  return csrfPurpose;
}

export function setCsrfToken(token: string | null, purpose: CsrfPurpose | null = null): void {
  const normalized = token && token.trim() ? token.trim() : null;
  csrfToken = normalized;
  csrfPurpose = normalized ? purpose : null;
}

export function clearCsrfToken(): void {
  csrfToken = null;
  csrfPurpose = null;
}

export function readCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${CSRF_COOKIE_NAME}=`;
  const entry = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(prefix));
  if (!entry) return null;
  const raw = entry.slice(prefix.length);
  if (!raw) return null;
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

/**
 * Membaca purpose dari payload token yang memang dikirim backend sebagai
 * double-submit value. Token bukan secret; hanya dibaca, tidak dibuat atau
 * diubah oleh frontend.
 */
export function inspectCsrfPurpose(token: string | null): CsrfPurpose | null {
  if (!token) return null;
  const [encodedPayload] = token.split(".");
  if (!encodedPayload) return null;
  try {
    const base64 = encodedPayload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const decoded = typeof atob === "function" ? atob(padded) : null;
    if (!decoded) return null;
    const payload = JSON.parse(decoded) as { p?: unknown };
    if (payload.p === "pre_auth") return "pre_auth";
    if (payload.p === "authenticated") return "authenticated";
    return null;
  } catch {
    return null;
  }
}

/** Pulihkan token dari cookie hanya jika purpose-nya sesuai yang diminta. */
export function restoreCsrfFromCookie(expectedPurpose: CsrfPurpose): boolean {
  const token = readCsrfCookie();
  if (!token || inspectCsrfPurpose(token) !== expectedPurpose) return false;
  setCsrfToken(token, expectedPurpose);
  return true;
}
