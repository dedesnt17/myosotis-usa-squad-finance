export type AgentKey = "ran" | "char" | "racha";

export interface AgentProfile {
  key: AgentKey;
  name: string;
  role: string;
  description: string;
  tone: string;
}

export const AGENTS: AgentProfile[] = [
  {
    key: "ran",
    name: "RAN",
    role: "Content & Creative Assistant",
    description: "Bantu drafting konten dan ide kreatif. Tidak mengubah data finance.",
    tone: "ran",
  },
  {
    key: "char",
    name: "CHAR",
    role: "AI Accountant",
    description: "Bantu drafting finance. Tidak bisa approve/post/reverse ledger.",
    tone: "char",
  },
  {
    key: "racha",
    name: "RACHA",
    role: "Finance Analyst",
    description: "Analisis dan ringkasan finance read-only. Tidak mengubah transaksi.",
    tone: "racha",
  },
];

export function getAgent(key: AgentKey): AgentProfile {
  return AGENTS.find((a) => a.key === key) ?? AGENTS[0];
}

export function isAgentKey(value: string): value is AgentKey {
  return value === "ran" || value === "char" || value === "racha";
}

export function formatTimeLabel(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("id-ID", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "short" });
}
