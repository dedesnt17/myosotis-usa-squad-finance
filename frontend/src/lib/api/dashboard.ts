import { apiRequest } from "./client";
import type { ExecutiveDashboardResponse } from "../../types/api";

export async function fetchExecutiveDashboard(): Promise<ExecutiveDashboardResponse> {
  return apiRequest<ExecutiveDashboardResponse>("/api/v1/dashboard/executive", { method: "GET" });
}
