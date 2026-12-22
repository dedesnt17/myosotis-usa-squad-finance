import { ChartLineUp, Megaphone, Receipt } from "@phosphor-icons/react";
import type { AgentKey } from "./types";

const ICONS = { ran: Megaphone, char: Receipt, racha: ChartLineUp };

export function AgentIcon({ agent }: { agent: AgentKey }) {
  const Icon = ICONS[agent];
  return (
    <span className={`agent-icon tone-${agent}`} aria-hidden="true">
      <Icon size={18} />
    </span>
  );
}
