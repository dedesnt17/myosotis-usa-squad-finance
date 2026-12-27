import { API_BASE_URL } from "../config/env";
import { clearCsrfToken, getCsrfToken, restoreCsrfFromCookie } from "./csrf";
import type { ApiErrorShape } from "../../types/api";

export type ApiErrorKind = "http" | "network";

export class ApiError extends Error {
  status: number;
  detail: string;
  code?: string;
  kind: ApiErrorKind;
  retryAfterSeconds?: number;
  body?: unknown;

  constructor(args: {
    status: number;
    detail: string;
    code?: string;
    kind?: ApiErrorKind;
    retryAfterSeconds?: number;
    body?: unknown;
  }) {
    super(args.detail);
    this.name = "ApiError";
    this.status = args.status;
    this.detail = args.detail;
    this.code = args.code;
    this.kind = args.kind ?? "http";
    this.retryAfterSeconds = args.retryAfterSeconds;
    this.body = args.body;
  }
}

export class NetworkError extends ApiError {
  constructor(detail = "Tidak dapat terhubung ke server. Periksa koneksi lalu coba lagi.") {
    super({ status: 0, detail, kind: "network" });
    this.name = "NetworkError";
  }
}

function extractErrorInfo(body: unknown, fallback: string): { detail: string; code?: string } {
  if (!body || typeof body !== "object") return { detail: fallback };
  const b = body as ApiErrorShape & { code?: unknown };
  // FastAPI validation/HTTPException: detail can be string, array, or object {detail, code}
  if (typeof b.detail === "string" && b.detail.trim()) {
    return { detail: b.detail, code: typeof b.code === "string" ? b.code : undefined };
  }
  if (b.detail && typeof b.detail === "object" && !Array.isArray(b.detail)) {
    const d = b.detail as Record<string, unknown>;
    const msg = typeof d.detail === "string" && d.detail.trim() ? d.detail : undefined;
    const code = typeof d.code === "string" && d.code.trim() ? d.code : undefined;
    if (msg) return { detail: msg, code };
  }
  if (typeof b.message === "string" && b.message.trim()) return { detail: b.message };
  if (Array.isArray(b.detail) && b.detail.length > 0) {
    const first = b.detail[0];
    if (typeof first === "string") return { detail: first };
    if (first && typeof first === "object" && "msg" in first && typeof (first as any).msg === "string") {
      return { detail: (first as any).msg };
    }
  }
  return { detail: fallback };
}

type RequestOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  file?: Blob;
  csrf?: boolean;
  headers?: Record<string, string>;
};

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const isMutation = method !== "GET";
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(options.headers || {}),
  };

  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  if (options.file) {
    headers["Content-Type"] = "application/octet-stream";
  }

  if (options.csrf ?? isMutation) {
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      method,
      credentials: "include",
      headers,
      body: options.file ?? bodyToString(options.body),
    });
  } catch {
    // Jangan sertakan error asli: dapat berisi detail koneksi/internal.
    throw new NetworkError();
  }

  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const body = isJson ? await res.json().catch(() => undefined) : await res.text().catch(() => undefined);

  if (!res.ok) {
    const retryAfterRaw = res.headers.get("Retry-After");
    const retryAfterSeconds = retryAfterRaw && /^\d+$/.test(retryAfterRaw) ? Number(retryAfterRaw) : undefined;
    const fallback =
      res.status === 401
        ? "Sesi tidak valid. Silakan login kembali."
        : res.status === 403
          ? "Akses ditolak."
          : res.status === 429
            ? "Terlalu banyak permintaan."
            : res.status >= 500
              ? "Server sedang mengalami gangguan. Coba lagi sebentar."
              : `Request gagal (${res.status}).`;
    // Untuk 5xx, jangan tampilkan detail mentah dari server.
    const info = res.status >= 500 ? { detail: fallback } : extractErrorInfo(body, fallback);
    // Defensive: if CSRF became stale (e.g. restarted server with ephemeral secret), clear local token
    // so next user-initiated action can re-bootstrap CSRF safely. Do NOT auto-retry the mutation.
    if (res.status === 403 && typeof info.detail === "string" && info.detail.toLowerCase().includes("csrf")) {
      clearCsrfToken();
      // Best-effort restore authenticated CSRF cookie if present.
      restoreCsrfFromCookie("authenticated");
    }
    throw new ApiError({ status: res.status, detail: info.detail, code: info.code, retryAfterSeconds, body });
  }

  return body as T;
}

function bodyToString(body: unknown): string | undefined {
  if (body === undefined) return undefined;
  return JSON.stringify(body);
}
