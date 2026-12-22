import { AgentIcon } from "./AgentIcon";
import { AGENTS, type AgentKey } from "./types";

type Props = {
  value: AgentKey;
  onChange: (key: AgentKey) => void;
  disabled?: boolean;
};

export function AgentSelector({ value, onChange, disabled }: Props) {
  return (
    <div className="agent-selector" role="radiogroup" aria-label="Pilih AI agent">
      {AGENTS.map((agent) => {
        const active = agent.key === value;
        return (
          <button
            key={agent.key}
            type="button"
            role="radio"
            aria-checked={active}
            className={`agent-chip agent-chip-${agent.tone} ${active ? "active" : ""}`}
            onClick={() => onChange(agent.key)}
            disabled={disabled}
            title={agent.description}
          >
            <AgentIcon agent={agent.key} />
            <span>
              <span className="agent-chip-name">{agent.name}</span>
              <span className="agent-chip-role">{agent.role}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
