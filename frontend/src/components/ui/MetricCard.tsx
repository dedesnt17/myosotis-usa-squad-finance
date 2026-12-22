import type { Icon } from "@phosphor-icons/react";

type Props = {
  label: string;
  value: string;
  note: string;
  icon: Icon;
  tone?: "neutral" | "blue" | "red";
  highlight?: boolean;
};

export function MetricCard({ label, value, note, icon: IconCmp, tone = "neutral", highlight }: Props) {
  return (
    <div className={`panel kpi-card ${highlight ? "kpi-highlight" : ""}`}>
      <div className="kpi-top">
        <p className="panel-label">{label}</p>
        <span className={`kpi-icon tone-${tone}`} aria-hidden="true"><IconCmp size={16} /></span>
      </div>
      <h3 className="kpi-value">{value}</h3>
      <p className="kpi-note">{note}</p>
    </div>
  );
}
