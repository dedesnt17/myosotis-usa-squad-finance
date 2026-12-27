import { API_BASE_URL } from "../config/env";
import { apiRequest } from "./client";

export type PublicSummary = {
  as_of: string;
  total_cash_and_cash_equivalents: string;
  cash_on_hand: string;
  bank_balance: string;
  accounts_receivable: string;
  accounts_payable: string;
  total_income: string;
  total_expense: string;
  net_cashflow: string;
  monthly: { month: string; income: string; expense: string }[];
};

/** Tanpa cookie: akses hanya lewat token link. */
export async function fetchPublicSummary(token: string): Promise<PublicSummary> {
  const res = await fetch(`${API_BASE_URL}/api/v1/public/summary`, {
    credentials: "omit",
    headers: { "X-Share-Token": token },
  }).catch(() => null);
  if (!res?.ok) {
    throw new Error(res?.status === 404 ? "Link tidak berlaku. Minta link baru ke Owner." : "Gagal memuat ringkasan. Coba lagi.");
  }
  return (await res.json()) as PublicSummary;
}

export async function fetchShareLink(): Promise<string | null> {
  const { token } = await apiRequest<{ token: string | null }>("/api/v1/reports/share-link");
  return token ? `${window.location.origin}/ringkasan#${token}` : null;
}
